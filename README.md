# coord — Git-Native Team & Agent Coordination

[![CI](https://github.com/Pulkit-123/coordination-module/actions/workflows/ci.yml/badge.svg)](https://github.com/Pulkit-123/coordination-module/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Zero-infra coordination for small teams (2–5 people) where everyone brings their own AI coding agent.**

Most AI tools focus on either *one developer running multiple agents locally* (worktree dashboards) or *heavyweight enterprise memory* (MCP servers, vector DBs, Jira/Linear sync). Small and temporary teams — hackathons, side projects, coursework teams, early startups — don't want to host a server or maintain a process just so two teammates' Claude Code, Codex, or Antigravity sessions stop stepping on each other.

`coord` solves that with plain **git** and **one file per decision**. No server, no database, no API keys, zero runtime dependencies.

## How it works

```mermaid
flowchart LR
    A["Teammate A\n(Claude Code)"] -->|"coord overlap"| G["Git branches,\nworktrees & PRs"]
    B["Teammate B\n(Codex)"] -->|"coord overlap"| G
    C["Teammate C\n(Antigravity)"] -->|"coord status"| G
    A -->|"coord decide"| D["docs/decisions/\nYYYY-MM-DD-slug.md"]
    B -->|"coord why"| D
    D -->|"reviewed in PR"| G
```

## Quickstart (one-shot install)

```bash
pipx install "git+https://github.com/Pulkit-123/coordination-module.git"
# or: uv tool install "git+https://github.com/Pulkit-123/coordination-module.git"
```

Initialize any repo (idempotent — never overwrites existing files):

```bash
cd your-repo
coord init
```

That creates:
- `AGENTS.md` — concise cross-agent protocol read by Codex, Cursor, Copilot, Gemini CLI, and others
- `CLAUDE.md` — thin `@AGENTS.md` bridge for Claude Code (appends cleanly if one already exists)
- `docs/decisions/` — one-file-per-decision directory + template

Optionally copy the thin skills from `skills/` into your agent's skills directory (`skills/team-coord`, `skills/why`).

## Commands

| Command | What it does |
|---|---|
| `coord init [--name NAME]` | Idempotently scaffold `AGENTS.md`, `CLAUDE.md` bridge, and `docs/decisions/`. |
| `coord status [--fetch] [--json]` | Show current branch, uncommitted files, worktrees, active peer branches/PRs, and stalled branches (>10d). |
| `coord overlap [--fetch] [--strict] [--json]` | Detect **real 3-way merge conflicts** (`git merge-tree --write-tree`), same-file edits, and same-directory hotspots against peer worktrees, remote branches, and open PRs (via `gh`, graceful git-only fallback). |
| `coord decide "<title>" [options]` | Create `docs/decisions/YYYY-MM-DD-slug.md` (with `--status`, `--choice`, `--rejected`, `--consequences`, `--supersedes`). |
| `coord why "<topic>" [--json]` | Trace decisions across `docs/decisions/` (plus legacy v1 markdown files) and `git log -S` history, including deleted lines. |
| `coord guard [--all] [--install-hook]` | Narrow pre-commit safety check (exposed secret prefixes, tracked/unignored `.env`, Supabase tables without RLS, destructive SQL). Exit `2` on blockers. |

### Example: catching a teammate collision early

```text
$ coord overlap
Found 1 overlapping branch(es) (current: 'feat/oauth', base: 'origin/main'):

  - feat/session-refresh [PR #14] (remote, priya, 2026-12-27)
      CONFLICT:  src/auth/session.py
      SAME DIR:  src/auth/
```

`CONFLICT` comes from `git merge-tree --write-tree --name-only` (requires Git ≥2.38, gracefully skipped on older Git) — it probes a real 3-way merge **in memory without touching your working tree or `.git/index`**.

Pass `--json` to any read command (`status`, `overlap`, `why`) for clean machine-readable output inside agent hooks or CI.

## Quantified trade-offs & measured benchmarks

### Measured locally (macOS, Python 3.14, Git 2.54, local temp repos, `--no-gh`)

| Active peer branches | `coord overlap` | `coord status` | `coord why` (1 topic, N ADR files) |
|---:|---:|---:|---:|
| 5 | 227 ms | 226 ms | 34 ms |
| 20 | 699 ms | 688 ms | 39 ms |
| 50 | 1,726 ms | 1,624 ms | 39 ms |

*Scaling note:* `overlap` and `status` spawn 2 `git` subprocesses per peer branch (~34 ms/branch on this machine), plus 1 `git merge-tree` call **only** for branches with an exact file overlap. At 2–50 active branches, it runs in 0.2–1.7 s with zero daemon overhead.

### Always-loaded context footprint (v1 vs v2)

| File loaded by agents | v1 | v2 (`coord`) | Reduction |
|---|---:|---:|---:|
| Primary protocol (`AGENTS.md` / `CLAUDE.md`) | 7,246 B (~1,810 tok, 157 lines) | 1,263 B (~315 tok, 25 lines) | **−83%** |
| Coordination skill (`SKILL.md`) | 31,566 B (~7,890 tok, 649 lines) | 1,898 B (~475 tok, 34 lines) | **−94%** |

*(Token estimates use the standard ~4 bytes/token heuristic on UTF-8 English markdown.)*

### Why git-only instead of an MCP server or vector DB?

| Trade-off | `coord` (git-only + per-file ADRs) | Shared MCP / vector DB server |
|---|---|---|
| **Runtime dependencies** | 0 (Python stdlib + `git`; optional `gh`) | Server process, DB, auth, backups |
| **Setup steps for a new teammate** | 1 install + clone repo (`AGENTS.md` is already there) | Client MCP config, endpoint URL, tokens |
| **Works across Claude Code, Codex, Cursor** | Yes (`AGENTS.md` + CLI) | Only MCP-configured clients |
| **Concurrent decision writes** | One file per decision = 0 `merge=union` row dupes | Needs locks, CRDTs, or write governance |
| **Decision reviewability** | Reviewed in the same PR as the code | Out-of-band state |
| **Where this loses (explicit limits)** | **1.** Linear ~34 ms/branch scan (noticeable past ~100+ active branches). **2.** No visibility into unpushed local edits on a teammate's laptop. **3.** Keyword/pickaxe `why` search, not semantic embeddings. | Better once a team passes ~10 active devs or needs live cross-repo semantic search |

## What changed from v1

v1 was a Claude-Code-only skill bundle that mixed team memory with beginner coaching, `merge=union` shared markdown tables (`TASKS.md`), lexical fuzzy matching, and direct pushes to `main`. v2 strips it down to:
- **Zero-dependency Python CLI** (`pyproject.toml`, `coord` entrypoint) + thin agent skills
- **Git/PR truth** (`coord overlap`) instead of stale manual claim tables
- **Conflict-free per-file ADRs** (`docs/decisions/`) instead of `merge=union` tables
- **Cross-agent `AGENTS.md`** instead of Claude-only config

The full v1 history remains in git history prior to the v2 release.

## Development & tests

```bash
pip install -e ".[dev]"
pytest
```

All tests run against isolated temporary git repositories covering `init` idempotency, filenames with spaces and renames, real 3-way `git merge-tree` conflict detection, empty/detached HEAD repos, stale branch reporting, decision creation/superseding chains, `why` history tracing (including deleted lines and legacy `CONTEXT.md`), and `guard` secret/RLS/hook checks.

## License

[MIT](LICENSE) © 2026 Pulkit
