"""FFmpeg / FFprobe discovery.

Only detection for now. Extraction, trimming and 9:16 rendering (Module E)
build on this. Commands are always run with an argument list, never a shell
string, so file names cannot inject commands.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ToolInfo:
    name: str
    path: str | None
    version: str | None

    @property
    def available(self) -> bool:
        return self.path is not None and self.version is not None


def detect_tool(name: str, timeout: float = 5.0) -> ToolInfo:
    path = shutil.which(name)
    if path is None:
        return ToolInfo(name=name, path=None, version=None)
    try:
        proc = subprocess.run(  # noqa: S603
            [path, "-hide_banner", "-version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ToolInfo(name=name, path=path, version=None)
    first_line = proc.stdout.splitlines()[0] if proc.stdout else ""
    # "ffmpeg version 7.1 Copyright ..." -> "7.1"
    parts = first_line.split()
    version = parts[2] if len(parts) >= 3 and parts[1] == "version" else None
    return ToolInfo(name=name, path=path, version=version)


def detect_media_tools() -> dict[str, ToolInfo]:
    return {name: detect_tool(name) for name in ("ffmpeg", "ffprobe")}
