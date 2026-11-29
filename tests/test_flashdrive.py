from pathlib import Path

from universal_mcp_agent.flashdrive import FlashDrives


def _fake_usb(tmp_path: Path) -> FlashDrives:
    sys_block = tmp_path / "sys" / "block" / "sdb"
    sys_block.mkdir(parents=True)
    (sys_block / "removable").write_text("1\n")
    part = sys_block / "sdb1"
    part.mkdir()
    mount = tmp_path / "media" / "USBKEY"
    mount.mkdir(parents=True)
    (mount / "hello.txt").write_text("from the stick", encoding="utf-8")
    mounts = tmp_path / "proc_mounts"
    mounts.write_text(f"/dev/sdb1 {mount} vfat rw 0 0\n")
    return FlashDrives(sys_block=tmp_path / "sys" / "block", mounts_file=mounts)


def test_detect_read_and_write_flash_drive(tmp_path):
    drives = _fake_usb(tmp_path)
    listed = drives.list_drives()
    assert listed[0]["removable"] is True
    assert listed[0]["label"] == "USBKEY"
    assert "from the stick" in drives.read_file("USBKEY", "hello.txt")
    written = drives.write_file("USBKEY", "note.txt", "saved on the drive")
    assert "Wrote" in written
    assert (tmp_path / "media" / "USBKEY" / "note.txt").read_text(encoding="utf-8") == "saved on the drive"
    listing = drives.list_files("USBKEY")
    assert "hello.txt" in listing and "note.txt" in listing


def test_flash_write_stays_on_the_drive(tmp_path):
    drives = _fake_usb(tmp_path)
    try:
        drives.write_file("USBKEY", "../escape.txt", "nope")
        # basename-style resolve_under should reject leaving the mount
        escaped = (tmp_path / "escape.txt").exists()
    except ValueError:
        escaped = False
    assert escaped is False
    assert not (tmp_path / "escape.txt").exists()
