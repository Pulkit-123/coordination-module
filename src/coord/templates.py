"""Idempotent repository templates for `coord init`."""

from __future__ import annotations

from pathlib import Path

AGENTS_MD_TEMPLATE = """# {project_name} — Team & Agent Protocol

This repo uses `coord` for lightweight, git-native coordination across teammates
using different coding agents (Claude Code, Codex, Antigravity, Cursor).

## Before starting work
- Run `coord overlap` (and `coord status` if joining a session after a break).
- If another teammate's branch or PR touches the same file or directory, flag it
  to the user before editing.

## Recording decisions (one file per decision)
- When a real architectural or scope choice is settled — or an approach is rejected
  after investigation — record it with:
  `coord decide "<short title>" --status accepted|rejected --choice "..." --rejected "..."`
- Never rewrite old decisions to erase history; use `--supersedes <old-file>`.
- Before proposing or re-arguing a past choice, run `coord why "<topic>"`.

## Git & worktree hygiene
- One task = one branch = one worktree (do not share a working directory across agents).
- Never run tree-wide destructive commands (`git reset --hard`, `git stash`,
  `git checkout .`) on shared or dirty state.
- Keep `AGENTS.md` concise; durable reasoning belongs in `docs/decisions/`.

## Before committing or pushing
- Run `coord guard` (exit code 2 means stop — do not commit/push exposed secrets).
"""

CLAUDE_BRIDGE_BLOCK = """## Team coordination

Read and follow [AGENTS.md](AGENTS.md) — it is the single source of truth shared
across Claude Code, Codex, and other agents on this repo.

@AGENTS.md
"""

DECISIONS_README = """# Decisions

One markdown file per decision (`YYYY-MM-DD-slug.md`), created with `coord decide`.

Why one file per decision instead of one shared `CONTEXT.md`?
- Parallel branches never collide or silently duplicate rows under `merge=union`.
- Decisions are reviewed in the same pull request as the code they explain.
- `coord why <topic>` searches both current files and deleted git history.
"""

DECISION_TEMPLATE = """# <Short decision title>

**Date:** YYYY-MM-DD
**Status:** proposed | accepted | rejected | superseded
**Author:** <name>

## Context

What forced this decision?

## Decision

What did we choose?

## Rejected alternatives

- What else we considered, and why not.

## Consequences

- What trade-off or downside comes with this choice?
"""


def init_repo(root: Path, project_name: str | None = None) -> list[str]:
    """Create coordination files idempotently. Never overwrites existing user files."""
    name = project_name or root.name
    created: list[str] = []

    agents_path = root / "AGENTS.md"
    if not agents_path.exists():
        agents_path.write_text(AGENTS_MD_TEMPLATE.format(project_name=name), encoding="utf-8")
        created.append("AGENTS.md")

    claude_path = root / "CLAUDE.md"
    if not claude_path.exists():
        claude_path.write_text(CLAUDE_BRIDGE_BLOCK, encoding="utf-8")
        created.append("CLAUDE.md")
    else:
        existing = claude_path.read_text(encoding="utf-8", errors="ignore")
        if "@AGENTS.md" not in existing and "AGENTS.md" not in existing:
            claude_path.write_text(
                existing.rstrip() + "\n\n" + CLAUDE_BRIDGE_BLOCK, encoding="utf-8"
            )
            created.append("CLAUDE.md (appended @AGENTS.md bridge)")

    d_dir = root / "docs" / "decisions"
    d_dir.mkdir(parents=True, exist_ok=True)

    readme = d_dir / "README.md"
    if not readme.exists():
        readme.write_text(DECISIONS_README, encoding="utf-8")
        created.append("docs/decisions/README.md")

    tpl = d_dir / "_template.md"
    if not tpl.exists():
        tpl.write_text(DECISION_TEMPLATE, encoding="utf-8")
        created.append("docs/decisions/_template.md")

    return created
