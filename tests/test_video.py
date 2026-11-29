import subprocess
from pathlib import Path

from PIL import Image

from universal_mcp_agent.video import VideoMaker


def _clip(path: Path, duration: float = 1.0, freq: int = 440) -> None:
    result = subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"testsrc=duration={duration}:size=320x240:rate=25",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={duration}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-500:]


def _music(path: Path, duration: float = 3.0) -> None:
    result = subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=220:duration={duration}", "-c:a", "aac", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-500:]


def test_compose_moving_clips_with_music_bed(tmp_path):
    maker = VideoMaker(tmp_path)
    _clip(tmp_path / "one.mp4", 1.0, 440)
    _clip(tmp_path / "two.mp4", 1.0, 660)
    _music(tmp_path / "bed.aac", 3.0)
    message = maker.compose(["one.mp4", "two.mp4"], "final.mp4", music="bed.aac")
    assert message.startswith("Wrote final.mp4"), message
    dest = tmp_path / "final.mp4"
    assert dest.is_file() and dest.stat().st_size > 1000
    length = maker.duration(dest)
    assert 1.5 <= length <= 4.5
    info = maker.probe(dest)
    types = {stream["codec_type"] for stream in info["streams"]}
    assert "video" in types and "audio" in types
    assert maker.is_video(dest)


def test_rejects_still_images(tmp_path):
    maker = VideoMaker(tmp_path)
    Image.new("RGB", (64, 64), "red").save(tmp_path / "still.png")
    message = maker.compose(["still.png"], "out.mp4")
    assert "still" in message.lower()
    assert "slideshow" in message.lower()
    assert not (tmp_path / "out.mp4").exists()


def test_stock_clip_is_off_without_a_key(tmp_path, monkeypatch):
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    maker = VideoMaker(tmp_path)
    message = maker.fetch_stock_clip("ocean")
    assert "off" in message.lower()
    assert "PEXELS_API_KEY" in message
