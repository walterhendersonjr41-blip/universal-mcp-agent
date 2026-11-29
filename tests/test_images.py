import base64

import pytest

from universal_mcp_agent.feature_tools import FeatureTools
from universal_mcp_agent.images import Images
from universal_mcp_agent.outbox import Outbox

# A 1x1 transparent PNG.
TINY_PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
TINY_PNG = base64.b64decode(TINY_PNG_B64)


def fake_image_fn(model: str, prompt: str) -> bytes:
    assert model == "openrouter/google/gemini-2.5-flash-image"
    assert prompt.strip()
    return TINY_PNG


def test_generate_image_saves_png_to_outbox(tmp_path):
    outbox = Outbox(tmp_path / "outbox")
    images = Images(tmp_path / "workspace", outbox, image_fn=fake_image_fn)
    result = images.generate("a red barn at dusk", "barn.png")
    assert "barn.png" in result
    assert "outbox" in result
    saved = tmp_path / "outbox" / "barn.png"
    assert saved.is_file()
    assert saved.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_generate_image_defaults_to_timestamp_name(tmp_path):
    outbox = Outbox(tmp_path / "outbox")
    images = Images(tmp_path / "workspace", outbox, image_fn=fake_image_fn)
    result = images.generate("a lighthouse")
    assert "picture-" in result
    assert ".png" in result
    assert len(list((tmp_path / "outbox").iterdir())) == 1


def test_generate_image_rejects_empty_prompt(tmp_path):
    images = Images(tmp_path / "workspace", None, image_fn=fake_image_fn)
    assert images.generate("   ").startswith("ERROR:")


def test_generate_image_strips_directories_from_filename(tmp_path):
    # Like the outbox, a path in the name is stripped to its file name.
    outbox = Outbox(tmp_path / "outbox")
    images = Images(tmp_path / "workspace", outbox, image_fn=fake_image_fn)
    result = images.generate("a barn", "../escape.png")
    assert "escape.png" in result
    assert (tmp_path / "outbox" / "escape.png").is_file()


def test_generate_image_fixes_jpeg_extension(tmp_path):
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 10

    def _jpeg_fn(model: str, prompt: str) -> bytes:
        return jpeg

    images = Images(tmp_path / "workspace", None, image_fn=_jpeg_fn)
    result = images.generate("a barn", "barn.png")
    assert result == f"Saved picture: {tmp_path / 'workspace' / 'barn.jpg'}"
    assert (tmp_path / "workspace" / "barn.jpg").is_file()


async def test_generate_image_tool_is_registered(tmp_path):
    outbox = Outbox(tmp_path / "outbox")
    features = FeatureTools(images=Images(tmp_path / "workspace", outbox, image_fn=fake_image_fn))
    assert "generate_image" in features.tool_names()
    result = await features.call("generate_image", {"prompt": "a lighthouse"})
    assert "lighthouse" not in result  # the result names the file, not the prompt
    assert "picture-" in result
    assert (tmp_path / "outbox").exists()
    assert len(list((tmp_path / "outbox").iterdir())) == 1


async def test_generate_image_tool_reports_when_unavailable():
    features = FeatureTools()
    result = await features.call("generate_image", {"prompt": "a lighthouse"})
    assert result.startswith("ERROR:")
