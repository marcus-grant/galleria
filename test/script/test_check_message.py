"""Tests for script/check_message.py in temporary repositories.

Every case asserts the text as well as the exit code. Python itself
exits 2 when a script is missing, so a code alone could prove nothing.

Author: Marcus Grant
Created: 2026-12-28
License: AGPL-3.0-or-later
"""

from pathlib import Path
import subprocess
import sys

import pytest

from conftest import git, run

SCRIPT = Path(__file__).resolve().parents[2] / "script" / "check_message.py"

NOTHING = "No commits to check"


def check(repo: Path, base: str = "main") -> subprocess.CompletedProcess[str]:
    """Run the real script in repo against base."""
    return run([sys.executable, str(SCRIPT), base], repo)


def commit(repo: Path, message: str) -> str:
    """Add an empty commit and return the start of its hash."""
    git(repo, "commit", "--allow-empty", "-m", message)
    return git(repo, "rev-parse", "--short", "HEAD")


@pytest.fixture
def branch(repo: Path) -> Path:
    """Return the temporary repository on a new branch from main."""
    git(repo, "switch", "-c", "tst/branch")
    return repo


class TestMessages:
    """Test which commits are checked, and what is said about them."""

    def test_good_messages_pass_and_are_counted(self, branch: Path):
        """Should pass and count every commit."""
        commit(branch, "Tst: Add one\n\n- A bullet")
        commit(branch, "Tst: Add two")

        result = check(branch)

        assert result.returncode == 0, result.stderr
        assert "2 commit messages checked" in result.stdout

    def test_one_bad_message_fails_and_names_its_commit(self, branch: Path):
        """Should show the hash, the title and the hook's marked complaint."""
        good = commit(branch, "Tst: Add one")
        bad = commit(branch, "bad title")

        result = check(branch)

        assert result.returncode == 1
        lines = result.stdout.splitlines()
        start = lines.index(f"{bad} bad title")
        assert lines[start + 1] == "  | Error: Invalid commit message format"
        assert good not in result.stdout

    def test_two_bad_messages_are_both_reported_oldest_first(self, branch: Path):
        """Should check every commit before failing."""
        first = commit(branch, "first bad")
        second = commit(branch, "second bad")

        result = check(branch)

        assert result.returncode == 1
        lines = result.stdout.splitlines()
        assert lines.index(f"{first} first bad") < lines.index(f"{second} second bad")

    def test_bad_commit_followed_by_good_one_still_fails(self, branch: Path):
        """Should not let the newest commit hide an older one."""
        bad = commit(branch, "bad title")
        commit(branch, "Tst: Add one")

        result = check(branch)

        assert result.returncode == 1
        assert f"{bad} bad title" in result.stdout

    def test_merge_is_skipped_but_what_it_brings_in_is_not(self, branch: Path):
        """Should report the bad commit and not the merge's own message."""
        git(branch, "switch", "-c", "tst/side")
        bad = commit(branch, "bad title")
        git(branch, "switch", "tst/branch")
        git(branch, "merge", "--no-ff", "-m", "merge message", "tst/side")

        result = check(branch)

        assert result.returncode == 1
        assert f"{bad} bad title" in result.stdout
        assert "merge message" not in result.stdout

    def test_bad_message_already_on_base_is_not_reported(self, repo: Path):
        """Should check only what HEAD adds."""
        commit(repo, "bad on base")
        git(repo, "switch", "-c", "tst/branch")
        commit(repo, "Tst: Add one")

        result = check(repo)

        assert result.returncode == 0, result.stdout
        assert "1 commit message checked" in result.stdout


class TestNothingToCheck:
    """Test that an empty range passes and says so."""

    def test_no_new_commits(self, branch: Path):
        """Should pass when HEAD is the base."""
        result = check(branch)

        assert result.returncode == 0, result.stderr
        assert NOTHING in result.stdout

    def test_only_a_merge_commit(self, branch: Path):
        """Should pass when the only new commit is a merge."""
        git(branch, "switch", "main")
        commit(branch, "bad on base")
        git(branch, "switch", "tst/branch")
        git(branch, "merge", "--no-ff", "-m", "merge message", "main")

        result = check(branch)

        assert result.returncode == 0, result.stdout
        assert NOTHING in result.stdout


class TestCannotCheck:
    """Test that a check that could not be done never looks like a pass."""

    def test_missing_base(self, branch: Path):
        """Should name the base it could not find."""
        result = check(branch, "no-such-base")

        assert result.returncode == 2
        assert "no-such-base" in result.stderr

    def test_shallow_clone(self, branch: Path, tmp_path: Path):
        """Should refuse a clone whose history is cut short."""
        commit(branch, "Tst: Add one")
        clone = tmp_path / "clone"
        git(tmp_path, "clone", "--depth=1", branch.as_uri(), str(clone))

        result = check(clone, "HEAD")

        assert result.returncode == 2
        assert "shallow clone" in result.stderr
