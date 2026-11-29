"""Make videos with real motion using ffmpeg. Not a slideshow of still photos."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Callable

from .paths import resolve_under

MAX_SECONDS = 240
Runner = Callable[..., subprocess.CompletedProcess]


class VideoMaker:
    def __init__(self, workspace: Path, runner: Runner | None = None) -> None:
        self.workspace = workspace.resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.runner = runner or _run
        self.rewind = None

    def available(self) -> bool:
        return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None

    def resolve(self, path: str) -> Path:
        return resolve_under(self.workspace, path)

    def probe(self, path: Path) -> dict:
        result = self.runner(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            timeout=30,
        )
        if result.returncode != 0:
            raise RuntimeError((result.stderr or "ffprobe failed").strip())
        return json.loads(result.stdout or "{}")

    def is_video(self, path: Path) -> bool:
        info = self.probe(path)
        format_duration = float(info.get("format", {}).get("duration") or 0)
        for stream in info.get("streams", []):
            if stream.get("codec_type") != "video":
                continue
            frames = str(stream.get("nb_frames") or "")
            stream_duration = float(stream.get("duration") or format_duration or 0)
            if frames and frames not in {"1", "0"}:
                return True
            if stream_duration >= 0.5:
                return True
        return False

    def duration(self, path: Path) -> float:
        info = self.probe(path)
        value = info.get("format", {}).get("duration")
        if value:
            return float(value)
        for stream in info.get("streams", []):
            if stream.get("duration"):
                return float(stream["duration"])
        return 0.0

    def _require_video_clip(self, path: Path) -> str | None:
        suffix = path.suffix.lower()
        if suffix in {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}:
            return f"ERROR: {path.name} is a still image. This tool will not build a slideshow of stills. Provide a video clip."
        if not self.is_video(path):
            return f"ERROR: {path.name} does not look like a moving video clip."
        return None

    def compose(
        self,
        inputs: list[str],
        output: str,
        music: str | None = None,
        max_seconds: int = MAX_SECONDS,
        motion: str = "zoompan",
    ) -> str:
        if not self.available() and self.runner is _run:
            return "ERROR: ffmpeg and ffprobe are not installed."
        if not inputs:
            return "ERROR: provide one or more video clips"
        clips = []
        for name in inputs:
            path = self.resolve(name)
            if not path.is_file():
                return f"ERROR: file not found: {path}"
            problem = self._require_video_clip(path)
            if problem:
                return problem
            clips.append(path)
        dest = self.resolve(output)
        if dest.suffix.lower() not in {".mp4", ".webm", ".mov"}:
            dest = dest.with_suffix(".mp4")
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Normalize each clip to a shared format, apply a gentle pan/zoom so motion continues across cuts.
        work = dest.parent / f".{dest.stem}_work"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir()
        normalized = []
        remaining = min(max(1, int(max_seconds)), MAX_SECONDS)
        for index, clip in enumerate(clips):
            if remaining <= 0:
                break
            clip_duration = min(self.duration(clip), remaining)
            if clip_duration <= 0:
                return f"ERROR: {clip.name} has no measurable duration"
            out_clip = work / f"clip{index:02d}.mp4"
            # Keep the clip's own motion, and add a slow pan. This is not a still-image slideshow.
            zoom = (
                "scale=1920:1080:force_original_aspect_ratio=increase,"
                "crop=1280:720:x='(in_w-1280)/2+40*sin(t)':y='(in_h-720)/2',setsar=1"
                if motion else
                "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1"
            )
            command = [
                "ffmpeg", "-y", "-i", str(clip), "-t", f"{clip_duration:.3f}",
                "-vf", zoom,
                "-an",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(out_clip),
            ]
            result = self.runner(command, timeout=120)
            if result.returncode != 0:
                shutil.rmtree(work, ignore_errors=True)
                return f"ERROR: ffmpeg failed on {clip.name}: {(result.stderr or result.stdout or 'no output')[-800:]}"
            normalized.append(out_clip)
            remaining -= clip_duration
        if not normalized:
            shutil.rmtree(work, ignore_errors=True)
            return "ERROR: no video clips could be processed"
        list_file = work / "list.txt"
        list_file.write_text("".join(f"file '{path}'\n" for path in normalized), encoding="utf-8")
        concat = work / "concat.mp4"
        result = self.runner(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(concat)],
            timeout=120,
        )
        if result.returncode != 0:
            shutil.rmtree(work, ignore_errors=True)
            return f"ERROR: ffmpeg concat failed: {(result.stderr or 'no output')[-800:]}"
        music_path = self.resolve(music) if music else None
        if self.rewind is not None:
            self.rewind.snapshot(dest, "compose_video")
        if music_path:
            if not music_path.is_file():
                shutil.rmtree(work, ignore_errors=True)
                return f"ERROR: music file not found: {music_path}"
            message = self.add_music_bed(concat, music_path, dest)
        else:
            dest.write_bytes(concat.read_bytes())
            message = f"Wrote {dest.name} ({self.duration(dest):.1f}s) from {len(normalized)} moving clip(s)."
        shutil.rmtree(work, ignore_errors=True)
        return message

    def add_music_bed(self, video: Path, music: Path, dest: Path, volume: float = 0.22) -> str:
        dest.parent.mkdir(parents=True, exist_ok=True)
        length = min(self.duration(video), float(MAX_SECONDS))
        # Loop or trim the bed so it covers the picture, without replacing the video's motion.
        command = [
            "ffmpeg", "-y",
            "-i", str(video),
            "-stream_loop", "-1", "-i", str(music),
            "-t", f"{length:.3f}",
            "-filter_complex", f"[1:a]volume={volume}[bed];[bed]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[a]",
            "-map", "0:v:0", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest",
            str(dest),
        ]
        result = self.runner(command, timeout=120)
        if result.returncode != 0:
            return f"ERROR: ffmpeg could not add the music bed: {(result.stderr or 'no output')[-800:]}"
        return f"Wrote {dest.name} ({self.duration(dest):.1f}s) with a music bed from {music.name}."

    def fetch_stock_clip(self, query: str, filename: str = "stock.mp4") -> str:
        """Download a free stock video from Pexels if PEXELS_API_KEY is set. Off otherwise."""
        key = os.getenv("PEXELS_API_KEY", "").strip()
        if not key:
            return (
                "Stock video download is off. Set PEXELS_API_KEY (free at https://www.pexels.com/api/) "
                "or put your own moving video clips in the workspace."
            )
        dest = self.resolve(filename)
        if dest.suffix.lower() != ".mp4":
            dest = dest.with_suffix(".mp4")
        request = urllib.request.Request(
            "https://api.pexels.com/videos/search?per_page=1&query=" + urllib.request.quote(query),
            headers={"Authorization": key},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: Pexels search failed: {type(exc).__name__}: {exc}"
        videos = payload.get("videos") or []
        if not videos:
            return f"Pexels returned no videos for '{query}'."
        files = videos[0].get("video_files") or []
        # Prefer a modest mp4, not a still image file.
        mp4 = next((item for item in files if str(item.get("file_type", "")).endswith("mp4") or item.get("link", "").endswith(".mp4")), None)
        if mp4 is None and files:
            mp4 = files[0]
        if not mp4 or not mp4.get("link"):
            return "Pexels returned a video record without a downloadable file."
        try:
            urllib.request.urlretrieve(mp4["link"], dest)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: could not download the Pexels clip: {type(exc).__name__}: {exc}"
        problem = self._require_video_clip(dest)
        if problem:
            dest.unlink(missing_ok=True)
            return problem
        return f"Downloaded a moving Pexels clip for '{query}' to {dest.name} ({self.duration(dest):.1f}s)."


def _run(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
