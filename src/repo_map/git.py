"""Thin Git access for impact reports: revisions, snapshots, diffs."""

import io
import re
import subprocess
import tarfile
from dataclasses import dataclass, field
from pathlib import Path


class GitError(Exception):
    pass


class NotAGitRepo(Exception):
    pass


def _run(args: list[str], cwd: Path, binary: bool = False):
    command = ["git", *args]
    if binary:
        result = subprocess.run(command, cwd=cwd, capture_output=True)
    else:
        result = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", "replace") if binary else result.stderr
        raise GitError(stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def find_repo_root(root: Path) -> tuple[Path, str]:
    """Repository top level and the package path relative to it (POSIX).

    `root` may not exist on disk; walk up to the nearest existing directory.
    """
    absolute = root.resolve()
    probe = absolute
    while not probe.is_dir():
        if probe.parent == probe:
            raise NotAGitRepo(f"not inside a Git repository: {root}")
        probe = probe.parent
    try:
        top = _run(["rev-parse", "--show-toplevel"], probe).strip()
    except GitError as error:
        raise NotAGitRepo(f"not inside a Git repository: {root}") from error
    repo_root = Path(top).resolve()
    try:
        relative = absolute.relative_to(repo_root).as_posix()
    except ValueError as error:
        raise NotAGitRepo(f"--root is outside the Git repository: {root}") from error
    return repo_root, relative or "."


def resolve_commit(repo_root: Path, revision: str) -> str:
    try:
        return _run(["rev-parse", "--verify", f"{revision}^{{commit}}"], repo_root).strip()
    except GitError as error:
        raise GitError(f"unknown revision: {revision}") from error


def tree_kind(repo_root: Path, commit: str, rel_path: str) -> str | None:
    """Git object type of `rel_path` at `commit` ("tree", "blob", ...), or None."""
    if rel_path in ("", "."):
        return "tree"
    try:
        return _run(["cat-file", "-t", f"{commit}:{rel_path}"], repo_root).strip()
    except GitError:
        return None


def export_snapshot(repo_root: Path, commit: str, rel_path: str, dest: Path) -> None:
    """Extract the committed package tree into `dest`; absent path extracts nothing."""
    if tree_kind(repo_root, commit, rel_path) != "tree":
        return
    archive = rel_path if rel_path not in ("", ".") else "."
    data = _run(["archive", "--format=tar", commit, "--", archive], repo_root, binary=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")


def show_file(repo_root: Path, commit: str, file: str) -> str:
    try:
        return _run(["show", f"{commit}:{file}"], repo_root)
    except GitError:
        return ""


def commit_subject(repo_root: Path, commit: str) -> str:
    try:
        return _run(["log", "-1", "--format=%s", commit], repo_root).strip()
    except GitError:
        return ""


@dataclass
class PackageDiff:
    old: dict[str, set[int]] = field(default_factory=dict)
    new: dict[str, set[int]] = field(default_factory=dict)
    added_files: set[str] = field(default_factory=set)
    removed_files: set[str] = field(default_factory=set)


_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_DIFF_PATH = re.compile(r"^[ab]/(.*)$")


def _is_report_file(root_rel: str, path: str) -> bool:
    if not path.endswith(".py"):
        return False
    prefix = "" if root_rel in ("", ".") else root_rel.rstrip("/") + "/"
    if not path.startswith(prefix):
        return False
    parts = path[len(prefix) :].split("/")
    return all(not part.startswith(".") and part != "__pycache__" for part in parts)


def diff_changes(repo_root: Path, base: str, head: str, root_rel: str) -> PackageDiff:
    """Changed line numbers on the old and new sides for `.py` files under the package."""
    output = _run(
        [
            "diff",
            "--no-color",
            "--no-ext-diff",
            "--no-renames",
            "-U0",
            base,
            head,
            "--",
            root_rel,
        ],
        repo_root,
    )
    changes = PackageDiff()
    old_path: str | None = None
    new_path: str | None = None
    in_header = False
    for line in output.splitlines():
        if line.startswith("diff --git "):
            in_header = True
            old_path = new_path = None
        elif in_header and line.startswith("--- "):
            match = _DIFF_PATH.match(line[4:])
            old_path = match.group(1) if match else None
        elif in_header and line.startswith("+++ "):
            match = _DIFF_PATH.match(line[4:])
            new_path = match.group(1) if match else None
        elif line.startswith("@@ "):
            in_header = False
            match = _HUNK.match(line)
            if match is None:
                continue
            old_start, old_count, new_start, new_count = match.groups()
            old_start, new_start = int(old_start), int(new_start)
            old_count = int(old_count) if old_count is not None else 1
            new_count = int(new_count) if new_count is not None else 1
            if old_path and old_count and _is_report_file(root_rel, old_path):
                changes.old.setdefault(old_path, set()).update(
                    range(old_start, old_start + old_count)
                )
            if new_path and new_count and _is_report_file(root_rel, new_path):
                changes.new.setdefault(new_path, set()).update(
                    range(new_start, new_start + new_count)
                )
    raw_statuses = _run(
        ["diff", "--name-status", "-z", "--no-renames", base, head, "--", root_rel],
        repo_root,
    )
    records = raw_statuses.rstrip("\0").split("\0") if raw_statuses else []
    for status, path in zip(records[0::2], records[1::2], strict=True):
        if not _is_report_file(root_rel, path):
            continue
        if status == "A":
            changes.added_files.add(path)
        elif status == "D":
            changes.removed_files.add(path)
    return changes
