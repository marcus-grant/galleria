"""Shared test fixtures."""

from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess

import pytest

from galleria.models.normpic import Pic


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run a command in cwd and capture its output, whatever it returns."""
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


def git(repo: Path, *args: str) -> str:
    """Run git in repo, require success, and return its output."""
    result = run(["git", *args], repo)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def head(repo: Path) -> str:
    """Return the commit that HEAD points at."""
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a temporary repository on main with one commit and no hooks."""
    names = run(["git", "rev-parse", "--local-env-vars"], tmp_path).stdout
    for name in names.split():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "--initial-branch=main")
    git(path, "config", "--local", "user.name", "Test Author")
    git(path, "config", "--local", "user.email", "test@example.invalid")
    git(path, "commit", "--allow-empty", "-m", "Base")
    return path


def make_asset_context(**overrides) -> dict:
    """The stylesheet keys build_gallery adds to every page context.

    Defaults describe a grid page: names for both emitted stylesheets,
    no stylesheet URL, and no directory prefix. Overridden per keyword.
    """
    defaults = {
        "asset": {"pico": "pico-TEST0000.css", "gallery": "gallery-TEST0000.css"},
        "stylesheet_url": None,
        "asset_base": "",
    }
    return {**defaults, **overrides}


def make_pic(**overrides) -> Pic:
    """Creates a default test Pic, overridden per keyword given."""
    defaults = {
        "hash": "b3c32:NW9MKEFNZ6GTD8209QN3DQ69",
        "relative_path": Path("2026/a.jpg"),
        "size_bytes": 1024,
        "mtime": datetime(2026, 8, 17, 8, 0, tzinfo=timezone.utc),
    }
    return Pic(**{**defaults, **overrides})
