"""Keep file tools inside an allowed folder."""

from __future__ import annotations

from pathlib import Path


def resolve_under(root: Path, path: str | Path) -> Path:
    root = root.resolve()
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    if root not in resolved.parents and resolved != root:
        raise ValueError(f"path is outside {root}")
    return resolved
