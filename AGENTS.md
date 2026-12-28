# coord-kit — Team & Agent Protocol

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
