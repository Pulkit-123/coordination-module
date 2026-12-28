"""Command-line entrypoint for `coord`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, decisions, git_ops, guard, overlap, templates


def _require_repo() -> Path:
    root = git_ops.repo_root()
    if root is None:
        print("coord: not inside a git repository.", file=sys.stderr)
        sys.exit(1)
    return root


def cmd_init(args: argparse.Namespace) -> int:
    root = _require_repo()
    created = templates.init_repo(root, project_name=args.name)
    if not created:
        print("Already initialized — no files changed.")
        return 0
    print("Initialized coordination files:")
    for item in created:
        print(f"  + {item}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    root = _require_repo()
    data = overlap.build_status(
        root,
        base=args.base,
        fetch=args.fetch,
        stale_days=args.stale_days,
        include_prs=not args.no_gh,
    )
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(overlap.format_status(data))
    return 0


def cmd_overlap(args: argparse.Namespace) -> int:
    root = _require_repo()
    report = overlap.compute_overlap(
        root,
        base=args.base,
        fetch=args.fetch,
        include_prs=not args.no_gh,
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(overlap.format_overlap(report))
    if args.strict and report.overlaps:
        return 1
    return 0


def cmd_decide(args: argparse.Namespace) -> int:
    root = _require_repo()
    path = decisions.create_decision(
        root,
        args.title,
        status=args.status,
        author=args.author,
        context=args.context,
        choice=args.choice,
        rejected=args.rejected,
        consequences=args.consequences,
        supersedes=args.supersedes,
    )
    print(f"Created {path.relative_to(root)}")
    return 0


def cmd_why(args: argparse.Namespace) -> int:
    root = _require_repo()
    data = decisions.trace_topic(root, args.topic)
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(decisions.format_trace(data))
    return 0


def cmd_guard(args: argparse.Namespace) -> int:
    root = _require_repo()
    if args.install_hook:
        try:
            hook = guard.install_hook(root)
            print(f"Installed pre-commit hook at {hook.relative_to(root)}")
            return 0
        except FileExistsError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    if args.uninstall_hook:
        removed = guard.uninstall_hook(root)
        print("Removed coord pre-commit hook." if removed else "No coord hook installed.")
        return 0

    stop, warn = guard.run_guard(root, check_all=args.all)
    print(guard.format_guard(stop, warn))
    return 2 if stop else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coord",
        description="Zero-infra, git-native coordination for small human + AI-agent teams.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Scaffold AGENTS.md, CLAUDE.md bridge, and docs/decisions/.")
    p_init.add_argument("--name", help="Project name override for AGENTS.md.")
    p_init.set_defaults(func=cmd_init)

    p_status = sub.add_parser("status", help="Show worktrees, peer branches, PRs, and stalled work.")
    p_status.add_argument("--base", help="Base branch to compare against (auto-detected if omitted).")
    p_status.add_argument("--fetch", action="store_true", help="Run `git fetch --prune origin` first.")
    p_status.add_argument("--stale-days", type=int, default=overlap.STALE_DAYS)
    p_status.add_argument("--no-gh", action="store_true", help="Skip querying GitHub PRs via `gh`.")
    p_status.add_argument("--json", action="store_true", help="Emit JSON output for agents/CI.")
    p_status.set_defaults(func=cmd_status)

    p_ov = sub.add_parser("overlap", help="Detect file/dir overlaps with teammates' branches and PRs.")
    p_ov.add_argument("--base", help="Base branch to compare against (auto-detected if omitted).")
    p_ov.add_argument("--fetch", action="store_true", help="Run `git fetch --prune origin` first.")
    p_ov.add_argument("--no-gh", action="store_true", help="Skip querying GitHub PRs via `gh`.")
    p_ov.add_argument("--strict", action="store_true", help="Exit 1 when overlaps are found.")
    p_ov.add_argument("--json", action="store_true", help="Emit JSON output for agents/CI.")
    p_ov.set_defaults(func=cmd_overlap)

    p_dec = sub.add_parser("decide", help="Create a conflict-free decision file in docs/decisions/.")
    p_dec.add_argument("title", help="Short decision title.")
    p_dec.add_argument("--status", choices=("proposed", "accepted", "rejected"), default="accepted")
    p_dec.add_argument("--author", help="Author name (defaults to git config user.name).")
    p_dec.add_argument("--context", default="", help="Why this decision was needed.")
    p_dec.add_argument("--choice", default="", help="What was chosen.")
    p_dec.add_argument("--rejected", default="", help="Alternatives considered and rejected.")
    p_dec.add_argument("--consequences", default="", help="Trade-offs or downsides.")
    p_dec.add_argument("--supersedes", help="Existing decision file to mark superseded.")
    p_dec.set_defaults(func=cmd_decide)

    p_why = sub.add_parser("why", help="Trace why something was decided across docs and git history.")
    p_why.add_argument("topic", help="Topic or keyword to trace.")
    p_why.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_why.set_defaults(func=cmd_why)

    p_guard = sub.add_parser("guard", help="Check for secrets, tracked .env files, and risky SQL.")
    p_guard.add_argument("--all", action="store_true", help="Scan all tracked files, not just diff.")
    p_guard.add_argument("--install-hook", action="store_true", help="Install repo-local pre-commit hook.")
    p_guard.add_argument("--uninstall-hook", action="store_true", help="Remove coord pre-commit hook.")
    p_guard.set_defaults(func=cmd_guard)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
