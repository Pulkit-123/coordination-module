---
name: team-coord
description: Lightweight multi-people and multi-agent coordination using the `coord` CLI. Use at session start to check active teammate branches/PRs and file overlaps, when settling or rejecting architectural decisions, when asking why something was decided, or before committing/pushing.
---

# team-coord

Thin wrapper around the `coord` CLI. All state lives in git and `docs/decisions/` — no
servers, no databases, and no shared mutable markdown tables.

## When to run what

| Moment | Command |
|---|---|
| Starting a session / returning after a break | `coord status` |
| Before editing files on a shared repo | `coord overlap` (add `--fetch` if remote may have moved) |
| A decision is settled or an option is rejected | `coord decide "<title>" --status accepted\|rejected --choice "..." --rejected "..." --consequences "..."` |
| Replacing an earlier decision | `coord decide "<title>" --supersedes <old-file.md> ...` |
| Someone asks "why did we do/drop X?" | `coord why "<topic>"` |
| Before committing or pushing | `coord guard` (exit code 2 = stop) |
| Setting up a repo for the first time | `coord init` |

## Rules

- **Surface real overlaps before editing.** If `coord overlap` flags `SAME FILE` or
  `SAME DIR` with a teammate's branch or PR, mention the branch, owner, and file in one
  short line before changing it.
- **Keep decisions concise and reversible-aware.** One file per decision prevents merge
  conflicts when two people record decisions at the same time.
- **Never invent rationale.** If `coord why` finds nothing in current decisions or git
  history, say plainly that it was never recorded.
- **Respect worktree isolation.** One task = one branch = one worktree. Never run
  `git reset --hard`, `git stash`, or `git checkout .` on shared or dirty state.
- **Stay quiet when clean.** No status walls when nothing overlaps and nothing stalled.
