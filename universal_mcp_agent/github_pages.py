"""Publish a workspace folder to GitHub Pages. Off until a GitHub token is available."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from .paths import resolve_under

Runner = Callable[..., subprocess.CompletedProcess]


class GitHubPages:
    def __init__(self, workspace: Path, runner: Runner | None = None) -> None:
        self.workspace = workspace.resolve()
        self.runner = runner or _run

    def status(self) -> str:
        if os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN") or shutil.which("gh"):
            return "GitHub Pages publishing is available (gh or a GITHUB_TOKEN is present)."
        return "GitHub Pages publishing is off until you sign in with gh or set GITHUB_TOKEN."

    def publish(self, folder: str, repo: str, branch: str = "gh-pages") -> str:
        source = resolve_under(self.workspace, folder)
        if not source.is_dir():
            return f"ERROR: folder not found: {source}"
        if not any(source.iterdir()):
            return f"ERROR: {source.name} is empty; nothing to publish."
        token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
        if not token and self.runner is _run and shutil.which("gh") is None:
            return "ERROR: " + self.status()
        # Use a temporary clone worktree of the pages branch and copy the folder in.
        dest_repo = repo if repo.endswith(".git") else f"https://github.com/{repo}.git"
        work = self.workspace / ".pages-publish"
        if work.exists() and self.runner is _run:
            shutil.rmtree(work, ignore_errors=True)
        env = os.environ.copy()
        if token:
            env["GITHUB_TOKEN"] = token
            env["GH_TOKEN"] = token
        # Prefer the official gh pages command when gh is present.
        if shutil.which("gh") or self.runner is not _run:
            cmd = ["gh", "pages", "deploy", str(source), "--repo", repo, "--branch", branch]
            result = self.runner(cmd, timeout=120, env=env)
            text = ((result.stdout or "") + (result.stderr or "")).strip()
            if result.returncode != 0:
                # Older gh may not have `pages deploy`. Tell the truth and try a branch push hint.
                return (
                    f"GitHub Pages deploy failed (exit {result.returncode}): {text or 'no output'}. "
                    "You can also set the repo's Pages source to the published branch."
                )
            return text or f"Published {source.name} to GitHub Pages on {repo} ({branch})."
        return f"ERROR: gh is not installed and no usable fallback ran for {dest_repo}."


def _run(command: list[str], timeout: int = 60, env=None) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False, env=env)
