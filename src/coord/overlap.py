"""Detect live file and directory overlaps across teammates' branches, worktrees, and PRs."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from . import git_ops

STALE_DAYS = 10


@dataclass(frozen=True)
class OverlapMatch:
    branch: str
    owner: str
    is_remote: bool
    last_commit_date: str
    pr_number: int | None
    exact_files: tuple[str, ...]
    conflict_files: tuple[str, ...]
    shared_dirs: tuple[str, ...]


@dataclass(frozen=True)
class OverlapReport:
    base: str
    current_branch: str
    my_files: tuple[str, ...]
    overlaps: tuple[OverlapMatch, ...]
    checked_branches: int

    def to_dict(self) -> dict[str, object]:
        return {
            "base": self.base,
            "current_branch": self.current_branch,
            "my_files": list(self.my_files),
            "checked_branches": self.checked_branches,
            "overlaps": [asdict(o) for o in self.overlaps],
        }


def _parent_dir(path: str) -> str:
    parent = str(PurePosixPath(path).parent)
    return "" if parent == "." else parent


def compute_overlap(
    cwd: Path,
    base: str | None = None,
    fetch: bool = False,
    include_prs: bool = True,
) -> OverlapReport:
    if fetch:
        git_ops.run_cmd(["git", "fetch", "--prune", "--quiet", "origin"], cwd=cwd)

    resolved_base = base or git_ops.default_base_branch(cwd)
    branch = git_ops.current_branch(cwd)

    my_files = set(git_ops.uncommitted_files(cwd))
    if branch != resolved_base and branch != "HEAD":
        my_files.update(git_ops.diff_files_against(cwd, resolved_base, "HEAD"))
    my_dirs = {d for f in my_files if (d := _parent_dir(f))}

    peers = git_ops.list_peer_branches(cwd, resolved_base, branch, include_prs=include_prs)
    matches: list[OverlapMatch] = []

    for peer in peers:
        peer_files = set(peer.changed_files)
        if not peer_files or not my_files:
            continue
        exact = sorted(my_files & peer_files)
        exact_dirs = {_parent_dir(f) for f in exact}
        peer_dirs = {d for f in peer_files if (d := _parent_dir(f))}
        shared_dirs = sorted((my_dirs & peer_dirs) - exact_dirs)
        if exact or shared_dirs:
            peer_ref = f"origin/{peer.name}" if peer.is_remote else peer.name
            conflicts = (
                git_ops.merge_tree_conflicts(cwd, "HEAD", peer_ref)
                if exact
                else ()
            )
            owner = peer.pr_author or peer.last_author or "unknown"
            matches.append(
                OverlapMatch(
                    branch=peer.name,
                    owner=owner,
                    is_remote=peer.is_remote,
                    last_commit_date=peer.last_commit_date,
                    pr_number=peer.pr_number,
                    exact_files=tuple(exact),
                    conflict_files=conflicts,
                    shared_dirs=tuple(shared_dirs),
                )
            )

    return OverlapReport(
        base=resolved_base,
        current_branch=branch,
        my_files=tuple(sorted(my_files)),
        overlaps=tuple(matches),
        checked_branches=len(peers),
    )


def format_overlap(report: OverlapReport) -> str:
    if not report.my_files:
        return (
            f"No local changes on '{report.current_branch}' vs '{report.base}'. "
            f"Checked {report.checked_branches} peer branch(es)."
        )
    if not report.overlaps:
        return (
            f"No overlaps on '{report.current_branch}' ({len(report.my_files)} file(s)) "
            f"across {report.checked_branches} peer branch(es)."
        )
    lines = [
        f"Found {len(report.overlaps)} overlapping branch(es) "
        f"(current: '{report.current_branch}', base: '{report.base}'):"
    ]
    for m in report.overlaps:
        pr_tag = f" [PR #{m.pr_number}]" if m.pr_number else ""
        loc = "remote" if m.is_remote else "local"
        when = m.last_commit_date or "unknown date"
        lines.append(f"\n  - {m.branch}{pr_tag} ({loc}, {m.owner}, {when})")
        if m.conflict_files:
            lines.append(f"      CONFLICT:  {', '.join(m.conflict_files)}")
        clean_exact = [f for f in m.exact_files if f not in set(m.conflict_files)]
        if clean_exact:
            label = "SAME FILE (clean merge):" if m.conflict_files else "SAME FILE:"
            lines.append(f"      {label} {', '.join(clean_exact)}")
        if m.shared_dirs:
            lines.append(f"      SAME DIR:  {', '.join(d + '/' for d in m.shared_dirs)}")
    return "\n".join(lines)


def build_status(
    cwd: Path,
    base: str | None = None,
    fetch: bool = False,
    stale_days: int = STALE_DAYS,
    include_prs: bool = True,
) -> dict[str, object]:
    if fetch:
        git_ops.run_cmd(["git", "fetch", "--prune", "--quiet", "origin"], cwd=cwd)

    resolved_base = base or git_ops.default_base_branch(cwd)
    branch = git_ops.current_branch(cwd)
    dirty = git_ops.uncommitted_files(cwd)
    worktrees = git_ops.list_worktrees(cwd)
    peers = git_ops.list_peer_branches(cwd, resolved_base, branch, include_prs=include_prs)
    stale = [
        {
            "branch": p.name,
            "owner": p.pr_author or p.last_author or "unknown",
            "age_days": p.age_days,
            "last_commit_date": p.last_commit_date,
        }
        for p in peers
        if p.age_days is not None and p.age_days >= stale_days
    ]
    return {
        "base": resolved_base,
        "current_branch": branch,
        "uncommitted_files": dirty,
        "worktrees": [asdict(w) for w in worktrees],
        "peer_branches": [asdict(p) for p in peers],
        "stale_branches": stale,
    }


def format_status(data: dict[str, object]) -> str:
    lines = [
        f"Branch: {data['current_branch']} (base: {data['base']})",
    ]
    dirty = data["uncommitted_files"]
    if dirty:
        lines.append(f"Uncommitted: {len(dirty)} file(s)")
    else:
        lines.append("Uncommitted: clean")

    worktrees = data["worktrees"]
    if isinstance(worktrees, list) and len(worktrees) > 1:
        lines.append(f"\nWorktrees ({len(worktrees)}):")
        for wt in worktrees:
            lines.append(f"  - {wt['branch']} ({wt['head']}) -> {wt['path']}")

    peers = data["peer_branches"]
    if isinstance(peers, list) and peers:
        lines.append(f"\nActive peer branches ({len(peers)}):")
        for p in peers:
            pr_tag = f" [PR #{p['pr_number']}]" if p.get("pr_number") else ""
            owner = p.get("pr_author") or p.get("last_author") or "unknown"
            n_files = len(p.get("changed_files", ()))
            age = f"{p['age_days']}d ago" if p.get("age_days") is not None else "unknown"
            lines.append(
                f"  - {p['name']}{pr_tag} — {owner}, {age}, {n_files} file(s)"
            )
    else:
        lines.append("\nActive peer branches: none")

    stale = data["stale_branches"]
    if isinstance(stale, list) and stale:
        lines.append("\nStalled branches (worth checking if still active):")
        for s in stale:
            lines.append(f"  - {s['branch']} ({s['owner']}, {s['age_days']}d since last commit)")

    return "\n".join(lines)
