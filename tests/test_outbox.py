from pathlib import Path

import pytest

from universal_mcp_agent.outbox import Outbox


def test_deliver_and_list(tmp_path: Path):
    box = Outbox(tmp_path / "outbox")
    box.deliver_text("summary.md", "all done")
    items = box.list_items()
    assert len(items) == 1
    assert items[0]["name"] == "summary.md"
    assert box.get("summary.md").read_text(encoding="utf-8") == "all done"


def test_copy_from_workspace(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = workspace / "draft.txt"
    source.write_text("hello", encoding="utf-8")
    box = Outbox(tmp_path / "outbox")
    box.deliver_file(source, "final.txt")
    assert box.get("final.txt").read_text(encoding="utf-8") == "hello"


def test_rejects_path_escape(tmp_path: Path):
    box = Outbox(tmp_path / "outbox")
    # Parent-folder pieces are dropped; the file stays inside the outbox.
    box.deliver_text("../secret.txt", "nope")
    assert box.get("secret.txt").read_text(encoding="utf-8") == "nope"
    assert not (tmp_path / "secret.txt").exists()
    with pytest.raises(ValueError):
        box.deliver_text("..", "nope")
