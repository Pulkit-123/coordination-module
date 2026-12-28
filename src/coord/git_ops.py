"""Git and optional GitHub CLI helpers. All operations are read-only unless noted."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class BranchInfo:
    name: str
    is_remote: bool
    last_commit_date: str
    age_days: int | None
    last_author: str
    last_subject: str
    changed_files: tuple[str, ...]
    pr_number: int | None = None
    pr_title: str | None = None
    pr_author: str | None = None


@dataclass(frozen=True)
class WorktreeInfo:
    path: str
    branch: str
    head: str
    is_bare: bool = False


def run_cmd(
    args: list[str],
    cwd: Path | None = None,
    timeout: int = 20,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(args, returncode=127, stdout="", stderr=str(exc))


def repo_root(start: Path | None = None) -> Path | None:
    res = run_cmd(["git", "rev-parse", "--show-toplevel"], cwd=start)
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return Path(res.stdout.strip())


def current_branch(cwd: Path) -> str:
    res = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd)
    return res.stdout.strip() if res.returncode == 0 else "HEAD"


def default_base_branch(cwd: Path) -> str:
    """Detect origin/HEAD, then fall back to main/master if present."""
    res = run_cmd(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd=cwd)
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip()
    for candidate in ("origin/main", "origin/master", "main", "master"):
        chk = run_cmd(["git", "rev-parse", "--verify", "--quiet", candidate], cwd=cwd)
        if chk.returncode == 0:
            return candidate
    return "HEAD"


def git_user_name(cwd: Path) -> str:
    res = run_cmd(["git", "config", "user.name"], cwd=cwd)
    return res.stdout.strip() if res.returncode == 0 and res.stdout.strip() else "unknown"


def uncommitted_files(cwd: Path) -> list[str]:
    """Return tracked modified/staged and untracked non-ignored files (NUL-safe)."""
    res = run_cmd(["git", "status", "--porcelain=v1", "-z"], cwd=cwd)
    if res.returncode != 0 or not res.stdout:
        return []
    files: list[str] = []
    tokens = res.stdout.split("\0")
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if len(entry) < 4:
            continue
        status = entry[:2]
        path = entry[3:]
        # In `-z` mode, rename/copy entries carry the old path in the next NUL token.
        if "R" in status or "C" in status:
            i += 1
        if path:
            files.append(path)
    return sorted(set(files))


def diff_files_against(cwd: Path, base: str, ref: str) -> list[str]:
    """Files changed on `ref` since diverging from `base` (NUL-safe)."""
    res = run_cmd(["git", "diff", "--name-only", "-z", f"{base}...{ref}"], cwd=cwd)
    if res.returncode != 0 or not res.stdout:
        return []
    return sorted(set(part for part in res.stdout.split("\0") if part))


def merge_tree_conflicts(cwd: Path, ref_a: str, ref_b: str) -> tuple[str, ...]:
    """Probe real 3-way merge conflicts in memory without touching the working tree.

    Requires git >= 2.38 (`git merge-tree --write-tree --name-only`).
    Returns an empty tuple on clean merge or if unsupported.
    """
    res = run_cmd(
        ["git", "merge-tree", "--write-tree", "--name-only", ref_a, ref_b],
        cwd=cwd,
    )
    # Exit 0 = clean merge; exit 1 = conflicts detected; >1 = unsupported/error.
    if res.returncode != 1:
        return ()
    conflicts: list[str] = []
    for line in res.stdout.splitlines()[1:]:
        stripped = line.strip()
        if not stripped:
            break
        conflicts.append(stripped)
    return tuple(sorted(set(conflicts)))


def branch_commit_meta(cwd: Path, ref: str) -> tuple[str, int | None, str, str]:
    res = run_cmd(
        ["git", "log", "-1", "--format=%cI%x1f%an%x1f%s", ref],
        cwd=cwd,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return ("", None, "", "")
    parts = res.stdout.strip().split("\x1f", 2)
    iso = parts[0] if len(parts) > 0 else ""
    author = parts[1] if len(parts) > 1 else ""
    subject = parts[2] if len(parts) > 2 else ""
    date_only = iso[:10] if len(iso) >= 10 else ""
    age_days: int | None = None
    if iso:
        try:
            dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
            age_days = max(0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).days)
        except ValueError:
            age_days = None
    return (date_only, age_days, author, subject)


def list_worktrees(cwd: Path) -> list[WorktreeInfo]:
    res = run_cmd(["git", "worktree", "list", "--porcelain"], cwd=cwd)
    if res.returncode != 0:
        return []
    trees: list[WorktreeInfo] = []
    cur: dict[str, str] = {}
    for line in res.stdout.splitlines() + [""]:
        if not line.strip():
            if "worktree" in cur:
                branch = cur.get("branch", "")
                if branch.startswith("refs/heads/"):
                    branch = branch[len("refs/heads/"):]
                trees.append(
                    WorktreeInfo(
                        path=cur["worktree"],
                        branch=branch or "(detached)",
                        head=cur.get("HEAD", "")[:8],
                        is_bare="bare" in cur,
                    )
                )
            cur = {}
            continue
        if " " in line:
            k, v = line.split(" ", 1)
            cur[k] = v
        else:
            cur[line] = "true"
    return trees


def list_open_prs(cwd: Path) -> dict[str, dict[str, object]]:
    """Return open PRs keyed by headRefName when `gh` is available and authenticated."""
    if not shutil.which("gh"):
        return {}
    res = run_cmd(
        [
            "gh", "pr", "list", "--state", "open", "--limit", "50",
            "--json", "number,title,headRefName,author,files",
        ],
        cwd=cwd,
        timeout=15,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return {}
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return {}
    prs: dict[str, dict[str, object]] = {}
    for pr in data if isinstance(data, list) else []:
        head = pr.get("headRefName")
        if isinstance(head, str) and head:
            prs[head] = pr
    return prs


def _short_branch(ref: str) -> str:
    return ref.split("/", 1)[1] if ref.startswith("origin/") else ref


def list_peer_branches(
    cwd: Path,
    base: str,
    active_branch: str,
    include_prs: bool = True,
) -> list[BranchInfo]:
    """List local and origin/* branches other than `base` and `active_branch`."""
    base_short = _short_branch(base)
    prs = list_open_prs(cwd) if include_prs else {}
    seen_short: set[str] = {base_short, active_branch, "HEAD"}

    fmt = "%(refname:short)"
    res = run_cmd(
        ["git", "for-each-ref", f"--format={fmt}", "refs/heads", "refs/remotes/origin"],
        cwd=cwd,
    )
    if res.returncode != 0:
        return []

    refs: list[tuple[str, str, bool]] = []
    # Prefer local refs first only for worktrees; deduplicate by short name.
    raw_refs = [r.strip() for r in res.stdout.splitlines() if r.strip()]
    raw_refs.sort(key=lambda r: (0 if r.startswith("origin/") else 1, r))

    for ref in raw_refs:
        if ref == "origin/HEAD" or ref == "origin":
            continue
        is_remote = ref.startswith("origin/")
        short = _short_branch(ref)
        if short in seen_short:
            continue
        seen_short.add(short)
        refs.append((ref, short, is_remote))

    branches: list[BranchInfo] = []
    for ref, short, is_remote in refs:
        date_only, age_days, author, subject = branch_commit_meta(cwd, ref)
        files = set(diff_files_against(cwd, base, ref))
        pr = prs.get(short)
        pr_number: int | None = None
        pr_title: str | None = None
        pr_author: str | None = None
        if pr:
            num = pr.get("number")
            pr_number = int(num) if isinstance(num, int) else None
            title = pr.get("title")
            pr_title = str(title) if isinstance(title, str) else None
            auth = pr.get("author")
            if isinstance(auth, dict) and auth.get("login"):
                pr_author = str(auth["login"])
            pr_files = pr.get("files")
            if isinstance(pr_files, list):
                for item in pr_files:
                    if isinstance(item, dict) and item.get("path"):
                        files.add(str(item["path"]))
        branches.append(
            BranchInfo(
                name=short,
                is_remote=is_remote,
                last_commit_date=date_only,
                age_days=age_days,
                last_author=author,
                last_subject=subject,
                changed_files=tuple(sorted(files)),
                pr_number=pr_number,
                pr_title=pr_title,
                pr_author=pr_author,
            )
        )
    return branches
