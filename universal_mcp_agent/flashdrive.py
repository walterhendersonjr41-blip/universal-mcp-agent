"""Detect mounted USB / removable drives and read or write files on them."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .paths import resolve_under

MEDIA_HINTS = ("/media/", "/run/media/", "/mnt/")


class FlashDrives:
    def __init__(
        self,
        sys_block: Path | None = None,
        mounts_file: Path | None = None,
    ) -> None:
        self.sys_block = sys_block or Path("/sys/block")
        self.mounts_file = mounts_file or Path("/proc/mounts")

    def removable_device_names(self) -> set[str]:
        names: set[str] = set()
        if not self.sys_block.is_dir():
            return names
        for dev in self.sys_block.iterdir():
            flag = dev / "removable"
            try:
                if not flag.is_file() or flag.read_text(encoding="utf-8").strip() != "1":
                    continue
            except OSError:
                continue
            names.add(dev.name)
            for child in dev.iterdir():
                if child.is_dir() and child.name.startswith(dev.name):
                    names.add(child.name)
        return names

    def list_drives(self) -> list[dict[str, Any]]:
        removable = self.removable_device_names()
        if not self.mounts_file.is_file():
            return []
        drives = []
        seen: set[str] = set()
        for line in self.mounts_file.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            source, dest = parts[0], parts[1].replace("\\040", " ")
            if not dest.startswith("/"):
                continue
            dev_name = Path(source).name
            is_removable = any(dev_name == name or dev_name.startswith(name) for name in removable)
            looks_like_media = dest.startswith(MEDIA_HINTS)
            if not is_removable and not (looks_like_media and source.startswith("/dev/")):
                continue
            if dest in seen:
                continue
            seen.add(dest)
            if not Path(dest).is_dir():
                continue
            drives.append(
                {
                    "device": source,
                    "mount": dest,
                    "label": Path(dest).name,
                    "removable": is_removable,
                    "source": "sysfs" if is_removable else "media-path",
                }
            )
        return drives

    def describe(self) -> str:
        drives = self.list_drives()
        if not drives:
            if not self.sys_block.is_dir():
                return "No removable drives found, and this computer has no /sys/block to inspect."
            return "No mounted USB or removable drives were found."
        lines = []
        for drive in drives:
            tag = "removable" if drive["removable"] else "media folder"
            lines.append(f"{drive['label']}: {drive['mount']} ({drive['device']}, {tag})")
        return "\n".join(lines)

    def _mount(self, mount: str) -> Path:
        drives = self.list_drives()
        for drive in drives:
            if drive["mount"] == mount or drive["label"] == mount:
                return Path(drive["mount"]).resolve()
        raise FileNotFoundError(f"no recognized flash drive matches '{mount}'")

    def list_files(self, mount: str, folder: str = ".") -> str:
        root = self._mount(mount)
        path = resolve_under(root, folder)
        if not path.is_dir():
            return f"ERROR: not a folder: {path}"
        names = []
        for child in sorted(path.iterdir()):
            if child.name.startswith("."):
                continue
            kind = "dir" if child.is_dir() else "file"
            size = child.stat().st_size if child.is_file() else 0
            names.append(f"{kind}\t{child.name}\t{size}")
        return "\n".join(names) if names else f"Folder is empty: {path}"

    def read_file(self, mount: str, path: str, max_bytes: int = 200_000) -> str:
        root = self._mount(mount)
        file_path = resolve_under(root, path)
        if not file_path.is_file():
            return f"ERROR: file not found: {file_path}"
        data = file_path.read_bytes()
        if len(data) > max_bytes:
            return f"ERROR: file is {len(data)} bytes; too large to show (limit {max_bytes})."
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return f"ERROR: {file_path.name} is not valid text (binary file)."

    def write_file(self, mount: str, path: str, content: str) -> str:
        root = self._mount(mount)
        file_path = resolve_under(root, path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
        return f"Wrote {len(content.encode('utf-8'))} bytes to {file_path}"
