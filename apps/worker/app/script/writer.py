"""AI voiceover script for a short: a draft the creator reviews and edits.

Providers (SCRIPT_PROVIDER):
  anthropic  Claude through the official Anthropic SDK. Paid per use; key in ANTHROPIC_API_KEY.
  ollama     A local open-source model through Ollama's HTTP API. Free, slower, runs on your machine.
  none       Default: the feature is off and the editor says so.

Only text is sent: the video and clip titles, the creator's tone and hint, and any speech already
transcribed from the clip. Never the video or audio.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.jobs.errors import PermanentJobError, RetryableJobError

TONES = ("hype", "funny", "dramatic", "informative", "chill")
WORDS_PER_SECOND = 2.4  # comfortable narration pace for the Piper voices at speed 1.0
LEAD_IN = 0.3  # seconds before the first line
LINE_GAP = 0.15
MAX_LINE_WORDS = 14

# Requests these models accept the server-side refusal fallback ("default" routing).
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SCRIPT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "lines": {
            "type": "array",
            "items": {"type": "string"},
            "description": "The voiceover, one short spoken line per item, in order.",
        }
    },
    "required": ["lines"],
    "additionalProperties": False,
}


@dataclass(frozen=True, slots=True)
class ScriptRequest:
    duration: float
    tone: str
    video_title: str | None = None
    clip_title: str | None = None
    hint: str | None = None
    transcript: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ScriptResult:
    lines: tuple[str, ...]
    provider: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)


class ScriptWriter(Protocol):
    provider: str
    model: str

    def write(self, request: ScriptRequest) -> ScriptResult: ...


def word_budget(duration: float) -> int:
    """How many words fit in the short when read at a natural pace, leaving a little air."""
    return max(4, int((duration - LEAD_IN) * WORDS_PER_SECOND * 0.9))


SYSTEM_PROMPT = (
    "You write voiceover scripts for short vertical gaming videos (YouTube Shorts). "
    "A text-to-speech voice reads each line while it appears as a caption, so write for the ear: "
    "short, punchy spoken lines, plain words, no hashtags, emojis, stage directions or quotation marks. "
    "Open with a hook in the first line. Describe only what the provided context supports; when the "
    "context does not say what happens on screen, react to the moment in general terms instead of "
    "inventing specific events, names or numbers. Respect the word budget: it is what fits in the time."
)


def build_prompt(request: ScriptRequest) -> str:
    """The user message: everything the model knows about the short, plus the constraints."""
    parts = [
        f"Length of the short: {request.duration:.0f} seconds.",
        f"Word budget: at most {word_budget(request.duration)} words in total, "
        f"at most {MAX_LINE_WORDS} words per line.",
        f"Tone: {request.tone}.",
    ]
    if request.video_title:
        parts.append(f"Source video title: {request.video_title}")
    if request.clip_title:
        parts.append(f"This moment is titled: {request.clip_title}")
    if request.hint:
        parts.append(f"The creator says about this moment: {request.hint}")
    if request.transcript:
        parts.append(
            "Speech already in the clip (do not repeat it word for word):\n" + "\n".join(request.transcript)
        )
    else:
        parts.append("There is no speech in the clip; the voiceover is the only voice.")
    parts.append('Reply with JSON: {"lines": ["...", "..."]}.')
    return "\n".join(parts)


def clean_lines(raw: Any, duration: float) -> tuple[str, ...]:
    """Validated, trimmed lines that fit the word budget (later lines are dropped, never cut mid-line)."""
    if not isinstance(raw, list):
        raise PermanentJobError("The script came back in an unexpected shape.", code="bad_script")
    budget = word_budget(duration)
    lines: list[str] = []
    used = 0
    for item in raw:
        if not isinstance(item, str):
            continue
        text = " ".join(item.replace('"', "").split())[:200]
        words = len(text.split())
        if words == 0:
            continue
        if used + words > budget and lines:
            break
        lines.append(text)
        used += words
    if not lines:
        raise PermanentJobError("The script came back empty. Try again or add a hint.", code="bad_script")
    return tuple(lines)


def time_lines(lines: tuple[str, ...], duration: float) -> list[dict[str, Any]]:
    """Caption segments for the lines: time in proportion to their words, in order, inside the short."""
    words = [max(1, len(line.split())) for line in lines]
    natural = [w / WORDS_PER_SECOND + 0.25 for w in words]
    available = max(0.5, duration - LEAD_IN - LINE_GAP * (len(lines) - 1))
    scale = min(1.0, available / sum(natural))
    out: list[dict[str, Any]] = []
    t = LEAD_IN
    for line, length in zip(lines, natural, strict=True):
        end = min(duration, t + length * scale)
        out.append({"start": round(t, 2), "end": round(max(end, t + 0.3), 2), "text": line})
        t = end + LINE_GAP
    return out


# -- providers ---------------------------------------------------------------------
class AnthropicWriter:
    """Claude via the official SDK, with structured JSON output and the server-side refusal fallback."""

    provider = "anthropic"

    def __init__(self, api_key: str, model: str, effort: str = "low", client: Any | None = None) -> None:
        import anthropic

        self.model = model
        self._effort = effort
        self._client = client or anthropic.Anthropic(api_key=api_key, max_retries=3, timeout=90.0)

    def write(self, request: ScriptRequest) -> ScriptResult:
        import anthropic

        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 4000,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": build_prompt(request)}],
            "output_config": {
                "effort": self._effort,
                "format": {"type": "json_schema", "schema": SCRIPT_SCHEMA},
            },
        }
        if self.model in FALLBACK_MODELS:
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"
        try:
            response = self._client.beta.messages.create(**params)
        except anthropic.AuthenticationError as exc:
            raise PermanentJobError(
                "The Anthropic API key was rejected (ANTHROPIC_API_KEY).", code="not_configured"
            ) from exc
        except anthropic.PermissionDeniedError as exc:
            raise PermanentJobError(
                "The Anthropic API key can't use this model.", code="not_configured"
            ) from exc
        except anthropic.NotFoundError as exc:
            raise PermanentJobError(
                f"Unknown model {self.model!r} (SCRIPT_MODEL).", code="not_configured"
            ) from exc
        except anthropic.BadRequestError as exc:
            raise PermanentJobError(
                f"The script request was rejected: {exc.message}"[:300], code="bad_request"
            ) from exc
        except anthropic.RateLimitError as exc:
            raise RetryableJobError("The AI service is busy. Retrying shortly.", code="rate_limited") from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                raise RetryableJobError(
                    "The AI service had an error. Retrying shortly.", code="ai_unavailable"
                ) from exc
            raise PermanentJobError(
                f"AI error {exc.status_code}: {exc.message}"[:300], code="ai_error"
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise RetryableJobError("Could not reach the AI service.", code="ai_unavailable") from exc

        if response.stop_reason == "refusal":
            raise PermanentJobError(
                "The AI declined to write this script. Change the hint and try again.", code="refused"
            )
        if response.stop_reason == "max_tokens":
            raise RetryableJobError("The script was cut off. Retrying.", code="truncated")
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PermanentJobError(
                "The script came back in an unexpected format.", code="bad_script"
            ) from exc
        usage = response.usage
        return ScriptResult(
            lines=clean_lines(data.get("lines"), request.duration),
            provider=self.provider,
            model=getattr(response, "model", self.model),
            usage={
                "inputTokens": int(usage.input_tokens or 0),
                "outputTokens": int(usage.output_tokens or 0),
            },
        )


class OllamaWriter:
    """A local model served by Ollama (https://ollama.com). Free; quality depends on the model."""

    provider = "ollama"

    def __init__(self, base_url: str, model: str, client: httpx.Client | None = None) -> None:
        self.model = model
        self._url = base_url.rstrip("/") + "/api/chat"
        self._client = client or httpx.Client(timeout=180.0)

    def write(self, request: ScriptRequest) -> ScriptResult:
        body = {
            "model": self.model,
            "stream": False,
            "format": SCRIPT_SCHEMA,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_prompt(request)},
            ],
        }
        try:
            res = self._client.post(self._url, json=body)
        except httpx.HTTPError as exc:
            raise RetryableJobError(
                "Could not reach Ollama. Is it running (ollama serve)?", code="ai_unavailable"
            ) from exc
        if res.status_code == 404:
            raise PermanentJobError(
                f"Ollama has no model {self.model!r}. Run: ollama pull {self.model}", code="not_configured"
            )
        if res.status_code >= 400:
            raise RetryableJobError(f"Ollama error {res.status_code}.", code="ai_unavailable")
        try:
            data = json.loads(res.json()["message"]["content"])
        except (KeyError, TypeError, ValueError) as exc:
            raise PermanentJobError(
                "The local model returned an unexpected format.", code="bad_script"
            ) from exc
        payload = res.json()
        return ScriptResult(
            lines=clean_lines(data.get("lines") if isinstance(data, dict) else None, request.duration),
            provider=self.provider,
            model=self.model,
            usage={
                "inputTokens": int(payload.get("prompt_eval_count") or 0),
                "outputTokens": int(payload.get("eval_count") or 0),
            },
        )
