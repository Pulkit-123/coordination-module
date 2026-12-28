# Rebuild as zero-dependency git-native Python CLI (v2)

**Date:** 2026-12-28
**Status:** accepted
**Author:** Pulkit

## Context

v1 combined team memory, a full beginner-coaching system, `merge=union` mutable markdown
tables (`TASKS.md`), lexical fuzzy matching, and Claude-Code-only skill scripts. Small
teams using mixed coding agents (Claude Code, Codex, Antigravity) could not drop it in
cleanly without noise, merge corruption, or setup friction.

## Decision

Replace v1 with a single zero-dependency Python 3.10+ CLI (`coord`) packaged via
`pyproject.toml`, plus thin agent skills (`skills/team-coord`, `skills/why`) and
`AGENTS.md` as the cross-agent protocol. Use git branches/worktrees/PRs for live
collision detection (`coord overlap`) and one file per decision under `docs/decisions/`.

## Rejected alternatives

- **MCP server or vector DB backend:** requires hosting/setup that temporary 2–5 person
  teams will not maintain.
- **Keeping `merge=union` on `TASKS.md`:** silently duplicates rows when two people
  edit a table in place.
- **Keeping beginner-coaching rules inside the coordination skill:** bloats context
  for experienced teammates and confuses the repo's purpose.

## Consequences

- Visibility into teammates' work depends on pushed branches/PRs (no real-time daemon).
- Full v1 history stays accessible in git prior to the v2 commit, while HEAD stays lean.
