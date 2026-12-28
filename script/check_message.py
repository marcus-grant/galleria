#!/usr/bin/env python3
"""
Run hook/commit-msg on every commit that HEAD adds to a base.

Usage: python3 script/check_message.py BASE

Merge commits are skipped. Exits 0 when every message passes or there is
nothing to check, 1 when a message is bad, and 2 when the check could not
be done. Standard library only, so CI can run it without dependencies.

Author: Marcus Grant
Created: 2026-12-28
License: AGPL-3.0-or-later
"""

from pathlib import Path
import subprocess
import sys
import tempfile

HOOK = Path(__file__).resolve().parent.parent / "hook" / "commit-msg"

# GitHub Actions reads a line that starts with "::" as a command. The bar
# keeps a complaint from starting with one even if indentation is ignored.
MARK = "  | "


class CheckError(Exception):
    """The check could not be done, so nothing is known about the messages."""


def git(*args: str) -> bytes:
    """Run git in the current folder and return its raw output."""
    try:
        result = subprocess.run(["git", *args], capture_output=True)
    except OSError as error:
        raise CheckError(f"cannot run git: {error}") from error
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        raise CheckError(f"git {args[0]} failed: {detail}")
    return result.stdout


def new_commits(base: str) -> list[str]:
    """Return the non-merge commits in base..HEAD, oldest first."""
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise CheckError("this is a shallow clone, so commits may be missing")
    try:
        ref = f"{base}^{{commit}}"
        found = git("rev-parse", "--verify", "--end-of-options", ref)
    except CheckError as error:
        raise CheckError(f"base not found: {base} ({error})") from error
    span = f"{found.decode().strip()}..HEAD"
    listed = git("rev-list", "--topo-order", "--reverse", "--no-merges", span)
    return listed.decode().split()


def stored_message(commit: str) -> bytes:
    """Return a commit's message exactly as git stores it."""
    # The first blank line ends the headers. git log could re-encode this.
    return git("cat-file", "commit", commit).partition(b"\n\n")[2]


def complaint(message: bytes) -> str | None:
    """Return what the hook says against a message, or None if it passes."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "message"
        path.write_bytes(message)
        try:
            result = subprocess.run(
                [str(HOOK), str(path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
        except OSError as error:
            raise CheckError(f"cannot run {HOOK}: {error}") from error
    output = result.stdout.decode(errors="replace")
    if result.returncode == 0:
        return None
    if result.returncode == 1:
        return output
    raise CheckError(f"{HOOK} exited {result.returncode}: {output.strip()}")


def report(commit: str, message: bytes, output: str) -> None:
    """Print a bad commit's short hash and title, then the complaint."""
    short = git("rev-parse", "--short", commit).decode().strip()
    lines = message.decode(errors="replace").strip().splitlines()
    print(f"{short} {lines[0] if lines else '(no title)'}")
    for line in output.splitlines():
        print(f"{MARK}{line}")


def check(base: str) -> int:
    """Check every new commit, report the bad ones, and return the exit code."""
    commits = new_commits(base)
    if not commits:
        print(f"No commits to check: HEAD adds none to {base}")
        return 0
    bad = 0
    for commit in commits:
        message = stored_message(commit)
        output = complaint(message)
        if output is not None:
            bad += 1
            report(commit, message, output)
    noun = "message" if len(commits) == 1 else "messages"
    print(f"{len(commits)} commit {noun} checked, {bad} bad")
    return 1 if bad else 0


def main(args: list[str]) -> int:
    """Run the check and turn a failure to check into exit code 2."""
    if len(args) != 1:
        print("Usage: python3 script/check_message.py BASE", file=sys.stderr)
        return 2
    try:
        return check(args[0])
    except CheckError as error:
        print(f"Cannot check commit messages: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
