"""Tests for the git hooks and the recipe that installs them.

Only TestHooksInstalled and TestDefaultRecipe look at this repository,
and they only read. Every other test runs real git in a temporary one.

Author: Marcus Grant
Created: 2026-12-28
License: AGPL-3.0-or-later
"""

import os
from pathlib import Path
import shlex
import shutil
import subprocess

import pytest

from conftest import git, head, run

ROOT = Path(__file__).resolve().parents[2]
HOOK_DIR = ROOT / "hook"

GOOD_MESSAGE = "Tst: Add a thing\n\n- One bullet\n  - Nested bullet\n"
PREFIXES = ("Pln", "Ft", "Fix", "Ref", "Doc", "Chr", "Tst")
SCISSORS = "# ------------------------ >8 ------------------------\n"

# The stub check records that it ran, and which git variables it saw.
MARKER = "check-ran"
STUB_CHECK = (
    "check:\n"
    f'    @echo "${{GIT_DIR-unset}} ${{GIT_INDEX_FILE-unset}}" > {MARKER}\n'
)


def install_hook(repo: Path, name: str) -> None:
    """Copy one real hook into repo, with its mode, and activate it."""
    (repo / "hook").mkdir()
    shutil.copy2(HOOK_DIR / name, repo / "hook" / name)
    git(repo, "config", "--local", "core.hooksPath", "hook")


class TestHooksInstalled:
    """Test that this clone runs the tracked hooks."""

    def test_active_hooks_folder_is_the_tracked_one(self):
        """Should resolve git's hooks folder to hook/ in this checkout."""
        hooks_path = git(ROOT, "rev-parse", "--git-path", "hooks")
        active = (ROOT / hooks_path).resolve()
        assert active == HOOK_DIR, "Git hooks are not installed: run `just setup`"

    def test_hook_files_exist_and_are_executable(self):
        """Should have both hooks, since git ignores a non-executable one."""
        for name in ("commit-msg", "pre-commit"):
            path = HOOK_DIR / name
            assert path.is_file(), f"{path} is missing"
            assert os.access(path, os.X_OK), f"{path} is not executable"


class TestDefaultRecipe:
    """Test what `just` does with no arguments."""

    def test_default_is_the_check_recipe(self):
        """Should plan the same commands as `just check`, running neither."""
        default = run(["just", "--dry-run"], ROOT)
        check = run(["just", "--dry-run", "check"], ROOT)

        assert default.returncode == 0, default.stderr
        assert "uv run pytest" in default.stderr
        assert default.stderr == check.stderr


class TestSetupRecipe:
    """Test the recipe that activates the hooks."""

    def test_setup_sets_only_hooks_path_and_is_repeatable(self, repo: Path):
        """Should add core.hooksPath alone, and change nothing when rerun."""
        shutil.copy2(ROOT / "Justfile", repo / "Justfile")
        before = git(repo, "config", "--local", "--list").splitlines()

        first = run(["just", "setup"], repo)
        assert first.returncode == 0, first.stderr
        after = git(repo, "config", "--local", "--list").splitlines()
        assert sorted(after) == sorted([*before, "core.hookspath=hook"])

        config_text = (repo / ".git" / "config").read_text()
        second = run(["just", "setup"], repo)
        assert second.returncode == 0, second.stderr
        assert (repo / ".git" / "config").read_text() == config_text


class TestPreCommit:
    """Test the pre-commit hook against a stub check."""

    @staticmethod
    def _commit(repo: Path) -> subprocess.CompletedProcess[str]:
        """Try an empty commit."""
        return run(["git", "commit", "--allow-empty", "-m", "Try"], repo)

    def test_refuses_on_main_without_running_check(self, repo: Path):
        """Should refuse on main, say why, and never start the check."""
        (repo / "Justfile").write_text(STUB_CHECK)
        install_hook(repo, "pre-commit")
        before = head(repo)

        result = self._commit(repo)

        assert result.returncode != 0
        assert "main" in result.stderr
        assert head(repo) == before
        assert not (repo / MARKER).exists()

    def test_refuses_on_branch_when_check_fails(self, repo: Path):
        """Should refuse, with a message, when the check ran and failed."""
        (repo / "Justfile").write_text(STUB_CHECK + "    @exit 1\n")
        install_hook(repo, "pre-commit")
        git(repo, "switch", "-c", "tst/branch")
        before = head(repo)

        result = self._commit(repo)

        assert result.returncode != 0
        assert "`just check` failed" in result.stderr
        assert head(repo) == before
        assert (repo / MARKER).exists()

    @pytest.mark.parametrize(
        "switch_args", [["-c", "tst/branch"], ["--detach"]], ids=["branch", "detached"]
    )
    def test_accepts_when_check_passes(self, repo: Path, switch_args: list[str]):
        """Should commit on a branch and on a detached HEAD."""
        (repo / "Justfile").write_text(STUB_CHECK)
        install_hook(repo, "pre-commit")
        git(repo, "switch", *switch_args)
        before = head(repo)

        result = self._commit(repo)

        assert result.returncode == 0, result.stderr
        assert git(repo, "rev-parse", "HEAD^") == before
        assert (repo / MARKER).exists()

    def test_check_does_not_see_git_variables(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """Should clear git's variables, so a test cannot write to this repo."""
        (repo / "Justfile").write_text(STUB_CHECK)
        install_hook(repo, "pre-commit")
        git(repo, "switch", "-c", "tst/branch")
        before = head(repo)
        # Git does not always set GIT_DIR for hooks, so force it on.
        monkeypatch.setenv("GIT_DIR", str(repo / ".git"))

        result = self._commit(repo)

        assert result.returncode == 0, result.stderr
        assert git(repo, "rev-parse", "HEAD^") == before
        assert (repo / MARKER).read_text().split() == ["unset", "unset"]


class TestCommitMsg:
    """Test the commit-msg hook through an editor, as git runs it."""

    @staticmethod
    def _commit(
        repo: Path, monkeypatch: pytest.MonkeyPatch, message: str | bytes
    ) -> subprocess.CompletedProcess[str]:
        """Try an empty commit whose editor leaves exactly this message."""
        install_hook(repo, "commit-msg")
        message_file = repo / "message.txt"
        raw = message.encode() if isinstance(message, str) else message
        message_file.write_bytes(raw)
        monkeypatch.setenv("GIT_EDITOR", f"cp {shlex.quote(str(message_file))}")
        # Verbose makes git itself cut the message at the scissors line.
        return run(["git", "commit", "--allow-empty", "--verbose"], repo)

    def test_refuses_badly_formed_message(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """Should refuse a title with no prefix."""
        before = head(repo)

        result = self._commit(repo, monkeypatch, "no prefix here\n")

        assert result.returncode != 0
        assert "Invalid commit message format" in result.stderr
        assert head(repo) == before

    @pytest.mark.parametrize(
        "ignored",
        [
            "",
            "\n# Please enter the commit message for your changes.\n#\n# On branch x\n",
            "\n" + SCISSORS + "# Do not modify the line above.\n"
            "diff --git a/x b/x\n+not a bullet\n+" + "x" * 80 + "\n",
        ],
        ids=["plain", "comments", "scissors"],
    )
    def test_accepts_good_message(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch, ignored: str
    ):
        """Should accept a good message, whatever git will strip after it."""
        before = head(repo)

        result = self._commit(repo, monkeypatch, GOOD_MESSAGE + ignored)

        assert result.returncode == 0, result.stderr
        assert git(repo, "rev-parse", "HEAD^") == before
        assert git(repo, "log", "-1", "--format=%B") == GOOD_MESSAGE.strip()

    def test_refuses_message_with_only_comments(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """Should refuse as empty when only "#" lines are left."""
        before = head(repo)

        result = self._commit(repo, monkeypatch, "# One\n# Two\n")

        assert result.returncode != 0
        assert "Empty commit message" in result.stderr
        assert head(repo) == before

    @pytest.mark.parametrize(
        "message",
        [
            *(f"{prefix}: Add a thing\n" for prefix in PREFIXES),
            "Tst: " + "A" * 45 + "\n",
            "Tst: Add a thing\n\n- " + "x" * 70 + "\n",
        ],
        ids=[*PREFIXES, "title-50", "body-72"],
    )
    def test_accepts_message_within_the_rules(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch, message: str
    ):
        """Should accept each listed prefix and lines at the exact limits."""
        before = head(repo)

        result = self._commit(repo, monkeypatch, message)

        assert result.returncode == 0, result.stderr
        assert git(repo, "rev-parse", "HEAD^") == before

    @pytest.mark.parametrize(
        "diff",
        ["+caf\u00e9\n".encode(), b"+caf\xe9\n"],
        ids=["non-ascii", "invalid-utf8"],
    )
    def test_accepts_any_bytes_below_the_scissors(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch, diff: bytes
    ):
        """Should not refuse a message for the code that is being committed."""
        before = head(repo)
        message = (GOOD_MESSAGE + "\n" + SCISSORS).encode() + diff

        result = self._commit(repo, monkeypatch, message)

        assert result.returncode == 0, result.stderr
        assert git(repo, "rev-parse", "HEAD^") == before
        assert git(repo, "log", "-1", "--format=%B") == GOOD_MESSAGE.strip()

    @pytest.mark.parametrize(
        ("message", "complaint"),
        [
            ("Foo: Add a thing\n", "Invalid commit message format"),
            ("ft: Add a thing\n", "Invalid commit message format"),
            ("Tst: " + "A" * 46 + "\n", "title too long (51 chars"),
            ("Tst: Add a thing\n- One bullet\n", "Missing blank line"),
            ("Tst: Add a thing\n\n- " + "x" * 71 + "\n", "too long (73 chars"),
            ("Tst: Add a thing\n\n* One bullet\n", "line 3 invalid format"),
            ("Tst: Add a thing\n\n- One\n  wrapped\n", "line 4 invalid format"),
            ("Tst: Add a thing\n\n- One\n - Odd\n", "line 4 invalid format"),
            ("Tst: Add a caf\u00e9\n", "Non-ASCII"),
            ("Tst: Add a thing\n\n- A caf\u00e9\n", "Non-ASCII"),
            (b"Tst: Add a caf\xe9\n", "not valid UTF-8"),
            ("Tst: Add a thing\n\n- See http://example.com\n", "Links not"),
            ("Tst: Add a thing\n\n- See https://example.com\n", "Links not"),
            ("Tst: Add a thing\n\n- Co-Authored-By: A B\n", "Signature blocks"),
            ("Tst: Add a thing\n\n- Signed-off-by: A B\n", "Signature blocks"),
        ],
        ids=[
            "unlisted-prefix",
            "lowercase-prefix",
            "title-51",
            "no-blank-line",
            "body-73",
            "star-bullet",
            "wrapped-line",
            "odd-indent",
            "non-ascii-title",
            "non-ascii-body",
            "invalid-utf8",
            "http-link",
            "https-link",
            "co-author",
            "sign-off",
        ],
    )
    def test_refuses_message_that_breaks_a_rule(
        self,
        repo: Path,
        monkeypatch: pytest.MonkeyPatch,
        message: str | bytes,
        complaint: str,
    ):
        """Should refuse with the matching complaint and never a traceback."""
        before = head(repo)

        result = self._commit(repo, monkeypatch, message)

        assert result.returncode != 0
        assert complaint in result.stderr
        assert "Traceback" not in result.stderr
        assert head(repo) == before

    def test_reports_non_ascii_title_in_an_ascii_locale(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """Should escape the title it prints, not crash on it."""
        monkeypatch.setenv("LC_ALL", "C")
        # Without these, Python turns the C locale into a UTF-8 one.
        monkeypatch.setenv("PYTHONCOERCECLOCALE", "0")
        monkeypatch.setenv("PYTHONUTF8", "0")
        before = head(repo)

        result = self._commit(repo, monkeypatch, "Tst: caf\u00e9\n")

        assert result.returncode != 0
        assert "Non-ASCII" in result.stderr
        assert "Got: Tst: caf\\xe9" in result.stderr
        assert "Traceback" not in result.stderr
        assert head(repo) == before

    def test_reports_every_error_at_once(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """Should list each broken rule in a single refusal."""
        message = "Foo: Add a caf\u00e9\n\n* See https://example.com\n"

        result = self._commit(repo, monkeypatch, message)

        assert result.returncode != 0
        for complaint in (
            "Invalid commit message format",
            "Non-ASCII",
            "Links not",
            "line 3 invalid format",
        ):
            assert complaint in result.stderr
