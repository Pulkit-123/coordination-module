"""Conflict-free per-file decisions (ADRs) and git-history `why` tracing."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import git_ops

DECISIONS_DIR = Path("docs/decisions")
LEGACY_FILES = ("CONTEXT.md", "JOURNAL.md", "IDEAS.md", "PRIORITIES.md", "TASKS.md")
STOP_WORDS = {
    "the", "a", "an", "to", "for", "of", "and", "in", "on", "is", "was",
    "why", "we", "our", "did", "do", "not", "it", "that", "this", "about",
    "with", "from", "are", "were", "use", "using",
}


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60] or "decision"


def _mark_superseded(old_path: Path, new_name: str) -> None:
    text = old_path.read_text(encoding="utf-8")
    updated, count = re.subn(
        r"^(\*\*Status:\*\*\s*)(.+)$",
        rf"\1superseded by `{new_name}`",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count == 0:
        updated = f"**Status:** superseded by `{new_name}`\n\n{text}"
    old_path.write_text(updated, encoding="utf-8")


def create_decision(
    root: Path,
    title: str,
    *,
    status: str = "accepted",
    author: str | None = None,
    context: str = "",
    choice: str = "",
    rejected: str = "",
    consequences: str = "",
    supersedes: str | None = None,
    decision_date: str | None = None,
) -> Path:
    d_dir = root / DECISIONS_DIR
    d_dir.mkdir(parents=True, exist_ok=True)
    today = decision_date or date.today().isoformat()
    slug = slugify(title)
    candidate = d_dir / f"{today}-{slug}.md"
    counter = 2
    while candidate.exists():
        candidate = d_dir / f"{today}-{slug}-{counter}.md"
        counter += 1

    who = author or git_user_or_unknown(root)
    superseded_line = ""
    if supersedes:
        old = Path(supersedes)
        if not old.is_absolute():
            old = d_dir / old if (d_dir / old).exists() else root / old
        if old.is_file():
            superseded_line = f"**Supersedes:** `{old.name}`\n"
            _mark_superseded(old, candidate.name)

    body = (
        f"# {title}\n\n"
        f"**Date:** {today}\n"
        f"**Status:** {status}\n"
        f"**Author:** {who}\n"
        f"{superseded_line}\n"
        f"## Context\n\n"
        f"{context.strip() or 'TODO: What situation forced this decision?'}\n\n"
        f"## Decision\n\n"
        f"{choice.strip() or 'TODO: What we chose to do.'}\n\n"
        f"## Rejected alternatives\n\n"
        f"{rejected.strip() or '- None recorded yet.'}\n\n"
        f"## Consequences\n\n"
        f"{consequences.strip() or '- Trade-off / downside to watch.'}\n"
    )
    candidate.write_text(body, encoding="utf-8")
    return candidate


def git_user_or_unknown(root: Path) -> str:
    return git_ops.git_user_name(root)


def extract_terms(query: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", query.lower())
    terms = [w for w in words if len(w) >= 3 and w not in STOP_WORDS]
    deduped = list(dict.fromkeys(terms))[:8]
    return deduped or [query.strip().lower()]


def _decision_files(root: Path) -> list[Path]:
    files: list[Path] = []
    d_dir = root / DECISIONS_DIR
    if d_dir.is_dir():
        for p in sorted(d_dir.glob("*.md")):
            if p.name.lower() not in {"readme.md", "_template.md"}:
                files.append(p)
    for name in LEGACY_FILES:
        p = root / name
        if p.is_file():
            files.append(p)
    return files


def trace_topic(root: Path, query: str) -> dict[str, object]:
    terms = extract_terms(query)
    pattern = re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)
    files = _decision_files(root)

    current_hits: list[dict[str, object]] = []
    for path in files:
        rel = str(path.relative_to(root))
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        matched_snippets: list[str] = []
        used: set[int] = set()
        for idx, line in enumerate(lines):
            if pattern.search(line):
                start = max(0, idx - 1)
                end = min(len(lines), idx + 4)
                if idx in used:
                    continue
                for u in range(start, end):
                    used.add(u)
                snippet = "\n".join(f"  L{n + 1}: {lines[n]}" for n in range(start, end))
                matched_snippets.append(snippet)
                if len(matched_snippets) >= 5:
                    break
        if matched_snippets:
            current_hits.append({"file": rel, "snippets": matched_snippets})

    # Git history across docs/decisions/ and any legacy coordination files.
    tracked_scopes: list[str] = []
    if (root / DECISIONS_DIR).is_dir():
        tracked_scopes.append(str(DECISIONS_DIR))
    for name in LEGACY_FILES:
        if (root / name).exists():
            tracked_scopes.append(name)

    regex_str = "|".join(re.escape(t) for t in terms)
    commits: list[dict[str, str]] = []
    deleted_lines: list[str] = []

    if tracked_scopes:
        log_res = git_ops.run_cmd(
            [
                "git", "log", "--format=%h%x1f%ad%x1f%an%x1f%s", "--date=short",
                "--pickaxe-regex", "-i", f"-S{regex_str}", "--", *tracked_scopes,
            ],
            cwd=root,
        )
        if log_res.returncode == 0:
            for line in log_res.stdout.splitlines()[:20]:
                parts = line.split("\x1f", 3)
                if len(parts) == 4:
                    commits.append(
                        {"sha": parts[0], "date": parts[1], "author": parts[2], "subject": parts[3]}
                    )

        # Also inspect deleted lines in history (captures removed reasoning).
        patch_res = git_ops.run_cmd(
            ["git", "log", "-p", "--format=%h %ad %an", "--date=short", "--", *tracked_scopes],
            cwd=root,
        )
        if patch_res.returncode == 0:
            seen: set[str] = set()
            for line in patch_res.stdout.splitlines():
                if line.startswith("-") and not line.startswith("---") and pattern.search(line):
                    cleaned = line.strip()
                    if cleaned not in seen:
                        seen.add(cleaned)
                        deleted_lines.append(cleaned)
                        if len(deleted_lines) >= 15:
                            break

    return {
        "query": query,
        "terms": terms,
        "current_hits": current_hits,
        "commits": commits,
        "deleted_lines": deleted_lines,
    }


def format_trace(data: dict[str, object]) -> str:
    terms = data["terms"]
    lines = [f"Search terms: {', '.join(terms)}"]

    hits = data["current_hits"]
    lines.append("\n## Current record")
    if isinstance(hits, list) and hits:
        for h in hits:
            lines.append(f"\n[{h['file']}]")
            for snip in h["snippets"]:
                lines.append(snip)
                lines.append("")
    else:
        lines.append("(no matches in current decision files)")

    commits = data["commits"]
    lines.append("\n## History (commits that added/changed/removed these terms)")
    if isinstance(commits, list) and commits:
        for c in commits:
            lines.append(f"  {c['sha']}  {c['date']}  {c['author']}  {c['subject']}")
    else:
        lines.append("(none)")

    deleted = data["deleted_lines"]
    if isinstance(deleted, list) and deleted:
        lines.append("\n## Deleted lines mentioning this topic")
        for d in deleted:
            lines.append(f"  {d}")

    if not hits and not commits and not deleted:
        lines.append(
            "\nNo record found. Do not invent a rationale — note that it was never recorded."
        )
    return "\n".join(lines)
