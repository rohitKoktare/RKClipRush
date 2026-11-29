"""AI voiceover scripts: prompt, budget and timing; both providers on the wire; the job."""

from __future__ import annotations

import json
from itertools import pairwise
from pathlib import Path
from typing import Any

import anthropic
import httpx
import httpx2
import pytest

from app.config import Settings
from app.domain.enums import JobStatus, JobType
from app.jobs.context import JobContext
from app.jobs.deps import Deps, build_script_writer
from app.jobs.errors import PermanentJobError, RetryableJobError
from app.jobs.script_job import script_generate
from app.queue.redis_queue import JobRecord
from app.script.writer import (
    AnthropicWriter,
    OllamaWriter,
    ScriptRequest,
    ScriptResult,
    build_prompt,
    clean_lines,
    time_lines,
    word_budget,
)

from .test_media import CLIP, ORG, PROJECT, make_repo


# -- prompt, budget, timing ---------------------------------------------------------
def test_word_budget_fits_a_natural_reading_pace() -> None:
    assert word_budget(30) == 64
    assert word_budget(15) == 31
    assert word_budget(1) == 4  # never zero


def test_prompt_carries_context_and_limits() -> None:
    prompt = build_prompt(
        ScriptRequest(
            duration=30,
            tone="funny",
            video_title="GTA 6 WTF moments",
            clip_title="Tiger attack",
            hint="a tiger jumps a guy in a mansion garden",
            transcript=("oh no", "run"),
        )
    )
    assert "at most 64 words" in prompt and "Tone: funny." in prompt
    assert "GTA 6 WTF moments" in prompt and "Tiger attack" in prompt and "tiger jumps" in prompt
    assert "oh no\nrun" in prompt
    silent = build_prompt(ScriptRequest(duration=20, tone="hype"))
    assert "no speech in the clip" in silent


def test_clean_lines_keeps_whole_lines_within_budget() -> None:
    raw = ['  "Watch   this!"  ', "", 42, "word " * 40, "never reached"]
    lines = clean_lines(raw, 15)  # budget 31 words
    assert lines == ("Watch this!",)  # the 40-word line would overflow, so it and later lines are dropped
    assert clean_lines(["one two three"], 30) == ("one two three",)
    with pytest.raises(PermanentJobError):
        clean_lines([], 30)
    with pytest.raises(PermanentJobError):
        clean_lines("not a list", 30)


def test_time_lines_are_ordered_and_inside_the_short() -> None:
    segments = time_lines(("Watch this escape", "No way he made it", "Subscribe for more"), 10.0)
    assert segments[0]["start"] == 0.3
    assert all(a["end"] <= b["start"] for a, b in pairwise(segments))
    assert all(0 <= s["start"] < s["end"] <= 10.0 for s in segments)
    squeezed = time_lines(("word " * 30,), 3.0)
    assert squeezed[0]["end"] <= 3.0


# -- Claude through the real SDK, mocked at the HTTP layer --------------------------
def claude_client(handler: Any) -> anthropic.Anthropic:
    return anthropic.Anthropic(
        api_key="test-key",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )


def claude_message(text: str, stop_reason: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 420, "output_tokens": 61},
    }


def test_anthropic_writer_sends_structured_output_and_fallback() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=claude_message(json.dumps({"lines": ["Watch this.", "Unreal!"]})))

    writer = AnthropicWriter("test-key", "claude-opus-5-5", "low", client=claude_client(handler))
    result = writer.write(ScriptRequest(duration=20, tone="hype", hint="big jump"))

    assert result.lines == ("Watch this.", "Unreal!") and result.provider == "anthropic"
    assert result.usage == {"inputTokens": 420, "outputTokens": 61}
    request = seen[0]
    body = json.loads(request.content)
    assert request.url.path == "/v1/messages"
    assert request.headers["x-api-key"] == "test-key"
    assert "server-side-fallback-2026-07-01" in request.headers["anthropic-beta"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "big jump" in body["messages"][0]["content"]


def test_anthropic_writer_skips_fallback_on_models_without_it() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=claude_message('{"lines": ["Hi"]}'))

    AnthropicWriter("k", "claude-haiku-5-5", client=claude_client(handler)).write(ScriptRequest(10, "chill"))
    body = json.loads(seen[0].content)
    assert "fallbacks" not in body and "anthropic-beta" not in seen[0].headers


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, PermanentJobError), (404, PermanentJobError), (429, RetryableJobError), (529, RetryableJobError)],
)
def test_anthropic_errors_map_to_retry_or_fail(status: int, error: type[Exception]) -> None:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": "nope"}})

    writer = AnthropicWriter("k", "claude-opus-5-5", client=claude_client(handler))
    with pytest.raises(error):
        writer.write(ScriptRequest(10, "hype"))


def test_anthropic_refusal_and_truncation() -> None:
    refusal = claude_message("", stop_reason="refusal")
    writer = AnthropicWriter(
        "k", "claude-opus-5-5", client=claude_client(lambda _r: httpx2.Response(200, json=refusal))
    )
    with pytest.raises(PermanentJobError, match="declined"):
        writer.write(ScriptRequest(10, "hype"))
    cut = claude_message('{"lines": ["a', stop_reason="max_tokens")
    writer = AnthropicWriter(
        "k", "claude-opus-5-5", client=claude_client(lambda _r: httpx2.Response(200, json=cut))
    )
    with pytest.raises(RetryableJobError):
        writer.write(ScriptRequest(10, "hype"))


# -- Ollama ------------------------------------------------------------------------
def test_ollama_writer_requests_json_and_reads_lines() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        content = json.dumps({"lines": ["Local and free.", "Still works."]})
        return httpx.Response(
            200, json={"message": {"content": content}, "prompt_eval_count": 300, "eval_count": 20}
        )

    writer = OllamaWriter(
        "http://127.0.0.1:11434/", "llama3.2", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    result = writer.write(ScriptRequest(10, "chill"))
    assert result.lines == ("Local and free.", "Still works.") and result.provider == "ollama"
    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/api/chat" and body["format"]["type"] == "object" and body["stream"] is False


def test_ollama_missing_model_or_server() -> None:
    missing = OllamaWriter(
        "http://x", "nope", client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(404)))
    )
    with pytest.raises(PermanentJobError, match="ollama pull nope"):
        missing.write(ScriptRequest(10, "chill"))

    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(RetryableJobError, match="ollama serve"):
        OllamaWriter("http://x", "m", client=httpx.Client(transport=httpx.MockTransport(down))).write(
            ScriptRequest(10, "chill")
        )


def test_provider_selection_from_settings() -> None:
    assert build_script_writer(Settings()) is None  # off by default
    assert build_script_writer(Settings(SCRIPT_PROVIDER="anthropic")) is None  # no key: still off
    keyed = build_script_writer(
        Settings(SCRIPT_PROVIDER="anthropic", ANTHROPIC_API_KEY="k", SCRIPT_MODEL="claude-haiku-5-5")
    )
    assert keyed is not None and keyed.provider == "anthropic" and keyed.model == "claude-haiku-5-5"
    local = build_script_writer(Settings(SCRIPT_PROVIDER="ollama"))
    assert local is not None and local.provider == "ollama"


# -- the job -----------------------------------------------------------------------
class FakeWriter:
    provider = "anthropic"
    model = "claude-opus-5-5"

    def __init__(self) -> None:
        self.requests: list[ScriptRequest] = []

    def write(self, request: ScriptRequest) -> ScriptResult:
        self.requests.append(request)
        return ScriptResult(
            ("Watch this.", "He did not see that coming."), self.provider, self.model, {"inputTokens": 1}
        )


def script_ctx(repo: Any, writer: Any, tmp_path: Path, payload: dict[str, Any]) -> JobContext:
    deps = Deps(settings=Settings(SCRIPT_DAILY_LIMIT=3), repo=repo, script_writer=writer)
    job = JobRecord(
        "job-s", JobType.SCRIPT_GENERATE, payload, "k", 1, 3, JobStatus.RUNNING, 0, None, None, None
    )
    return JobContext(job=job, work_dir=tmp_path, report=lambda _p, _s: None, deps=deps)


def test_script_job_returns_timed_lines_without_touching_captions(tmp_path: Path) -> None:
    repo = make_repo(title="Tiger attack")
    repo.projects[PROJECT] = {
        "id": PROJECT,
        "organization_id": ORG,
        "youtube_metadata": {"title": "GTA 6 WTF"},
    }
    repo.captions[CLIP] = [
        {
            "segment_index": 0,
            "text": "oh no",
            "source": "transcription",
            "start_seconds": 0,
            "end_seconds": 1,
            "words": [],
        },
        {
            "segment_index": 1,
            "text": "my own line",
            "source": "manual",
            "start_seconds": 1,
            "end_seconds": 2,
            "words": [],
        },
    ]
    writer = FakeWriter()
    result = script_generate(
        script_ctx(repo, writer, tmp_path, {"clipId": CLIP, "tone": "funny", "hint": " tiger "})
    )

    request = writer.requests[0]
    assert request.duration == 4.0 and request.tone == "funny" and request.hint == "tiger"
    assert request.video_title == "GTA 6 WTF" and request.clip_title == "Tiger attack"
    assert request.transcript == ("oh no",)  # only speech from the clip, not the creator's own captions
    assert [line["text"] for line in result["lines"]] == ["Watch this.", "He did not see that coming."]
    assert result["provider"] == "anthropic" and len(repo.captions[CLIP]) == 2  # captions untouched


def test_script_job_daily_limit_and_validation(tmp_path: Path) -> None:
    repo = make_repo()
    repo.jobs_today = 4  # limit is 3; this job is the 4th
    with pytest.raises(PermanentJobError, match="today's 3 AI scripts"):
        script_generate(script_ctx(repo, FakeWriter(), tmp_path, {"clipId": CLIP, "tone": "hype"}))
    with pytest.raises(PermanentJobError, match="Unknown tone"):
        script_generate(script_ctx(make_repo(), FakeWriter(), tmp_path, {"clipId": CLIP, "tone": "angry"}))
    with pytest.raises(PermanentJobError, match="AI scripts"):
        script_generate(script_ctx(make_repo(), None, tmp_path, {"clipId": CLIP, "tone": "hype"}))


def test_tones_match_the_web_contract() -> None:
    import re

    from app.script.writer import TONES

    from .conftest import REPO_ROOT

    ts = (REPO_ROOT / "packages/api-contracts/src/jobs.ts").read_text(encoding="utf-8")
    match = re.search(r"export const SCRIPT_TONES = \[(.*?)\] as const;", ts)
    assert match and tuple(re.findall(r'"([^"]+)"', match.group(1))) == TONES
