"""Print files through CUPS (`lp`). Tells the truth if no printer is set up."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Callable

Runner = Callable[..., subprocess.CompletedProcess]


class Printer:
    def __init__(self, runner: Runner | None = None) -> None:
        self.runner = runner or _run

    def available(self) -> bool:
        return shutil.which("lp") is not None or self.runner is not _run

    def list_printers(self) -> str:
        if shutil.which("lpstat") is None and self.runner is _run:
            return "Printing is unavailable: the CUPS tools (lpstat, lp) are not installed on this computer."
        try:
            result = self.runner(["lpstat", "-p", "-d"], timeout=15)
        except FileNotFoundError:
            return "Printing is unavailable: lpstat was not found."
        except Exception as exc:  # noqa: BLE001
            return f"Could not list printers: {type(exc).__name__}: {exc}"
        text = ((result.stdout or "") + (result.stderr or "")).strip()
        if result.returncode != 0 and not text:
            return f"lpstat failed with code {result.returncode}."
        return text or "lpstat ran, but reported no printers."

    def print_file(self, path: Path, printer: str | None = None, copies: int = 1) -> str:
        path = path.resolve()
        if not path.is_file():
            return f"ERROR: file not found: {path}"
        if shutil.which("lp") is None and self.runner is _run:
            return "Printing is unavailable: the CUPS tool `lp` is not installed on this computer."
        command = ["lp", str(path)]
        if printer:
            command[1:1] = ["-d", printer]
        if copies and int(copies) > 1:
            command[1:1] = ["-n", str(int(copies))]
        try:
            result = self.runner(command, timeout=30)
        except FileNotFoundError:
            return "Printing is unavailable: lp was not found."
        except Exception as exc:  # noqa: BLE001
            return f"Print failed: {type(exc).__name__}: {exc}"
        text = ((result.stdout or "") + (result.stderr or "")).strip()
        if result.returncode != 0:
            return f"Print failed (lp exit {result.returncode}): {text or 'no output'}"
        return text or f"Sent to the printer: {path.name}"


def _run(command: list[str], timeout: int = 15) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
