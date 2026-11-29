"""Camera record and go-live. Going live always waits for approval."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Callable

from .paths import resolve_under

Runner = Callable[..., subprocess.CompletedProcess]


class Camera:
    def __init__(self, workspace: Path, runner: Runner | None = None, device: str | None = None) -> None:
        self.workspace = workspace.resolve()
        self.runner = runner or _run
        self.device = device

    def find_device(self) -> str | None:
        if self.device:
            return self.device
        for path in (Path("/dev/video0"), Path("/dev/video1")):
            if path.exists():
                return str(path)
        return None

    def record(self, filename: str = "camera.mp4", seconds: int = 5) -> str:
        if shutil.which("ffmpeg") is None and self.runner is _run:
            return "ERROR: ffmpeg is not installed, so the camera cannot record."
        device = self.find_device()
        if device is None and self.runner is _run:
            return "ERROR: no camera device was found (looked for /dev/video0)."
        dest = resolve_under(self.workspace, filename)
        if dest.suffix.lower() not in {".mp4", ".mkv", ".webm"}:
            dest = dest.with_suffix(".mp4")
        dest.parent.mkdir(parents=True, exist_ok=True)
        seconds = max(1, min(int(seconds), 120))
        command = [
            "ffmpeg", "-y",
            "-f", "v4l2", "-i", device or "/dev/video0",
            "-t", str(seconds),
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(dest),
        ]
        result = self.runner(command, timeout=seconds + 30)
        if result.returncode != 0:
            return f"ERROR: camera record failed: {(result.stderr or result.stdout or 'no output')[-500:]}"
        return f"Recorded {seconds}s to {dest.name}."

    def go_live(self, stream_url: str | None = None) -> str:
        """Start a livestream. Call only after the approval gate has passed."""
        if shutil.which("ffmpeg") is None and self.runner is _run:
            return "ERROR: ffmpeg is not installed, so the camera cannot go live."
        device = self.find_device()
        if device is None and self.runner is _run:
            return "ERROR: no camera device was found (looked for /dev/video0)."
        target = stream_url or _env_stream()
        if not target:
            return (
                "ERROR: no stream URL. After approval, set CAMERA_STREAM_URL to an RTMP URL "
                "you own, or pass one to camera_go_live. Nothing was broadcast."
            )
        command = [
            "ffmpeg", "-re",
            "-f", "v4l2", "-i", device or "/dev/video0",
            "-c:v", "libx264", "-preset", "veryfast", "-f", "flv",
            target,
        ]
        result = self.runner(command, timeout=20)
        if result.returncode != 0:
            return f"ERROR: go-live failed: {(result.stderr or result.stdout or 'no output')[-500:]}"
        return f"Started a live stream to the configured URL (not printed, in case it contains a key)."


def _env_stream() -> str:
    import os

    return os.getenv("CAMERA_STREAM_URL", "").strip()


def _run(command: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
