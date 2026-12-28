"""End-to-end tests for `coord` against isolated temporary git repositories."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from coord import cli, decisions, git_ops, guard, overlap, templates


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    return res.stdout.strip()


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Alice")
    _git(repo, "config", "user.email", "alice@example.com")
    (repo / "src" / "auth").mkdir(parents=True)
    (repo / "src" / "billing").mkdir(parents=True)
    (repo / "src" / "auth" / "login.py").write_text("def login(): return True\n")
    (repo / "src" / "auth" / "session.py").write_text("def session(): return {}\n")
    (repo / "src" / "billing" / "invoice.py").write_text("def total(): return 0\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial commit")
    return repo


def test_init_idempotent_and_preserves_existing_claude_md(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "CLAUDE.md").write_text("# Existing instructions\nKeep this.\n")

    created = templates.init_repo(repo, project_name="DemoApp")
    assert "AGENTS.md" in created
    assert "docs/decisions/README.md" in created
    assert "docs/decisions/_template.md" in created
    assert any("CLAUDE.md" in c for c in created)

    claude_text = (repo / "CLAUDE.md").read_text()
    assert "# Existing instructions" in claude_text
    assert "@AGENTS.md" in claude_text
    assert "DemoApp" in (repo / "AGENTS.md").read_text()

    # Second run is a no-op.
    assert templates.init_repo(repo, project_name="DemoApp") == []


def test_overlap_detects_exact_file_and_shared_directory(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)

    # Bob's branch touches login.py and session.py.
    _git(repo, "checkout", "-b", "feat/bob-auth")
    _git(repo, "config", "user.name", "Bob")
    (repo / "src" / "auth" / "login.py").write_text("def login(): return 'oauth'\n")
    (repo / "src" / "auth" / "helper.py").write_text("def h(): pass\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "bob auth changes")

    # Alice's branch touches login.py (exact) and session.py (same dir src/auth).
    _git(repo, "checkout", "-b", "feat/alice-auth", "main")
    (repo / "src" / "auth" / "login.py").write_text("def login(): return 'sso'\n")
    (repo / "src" / "auth" / "session.py").write_text("def session(): return {'ok': True}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "alice auth changes")

    report = overlap.compute_overlap(repo, base="main", include_prs=False)
    assert len(report.overlaps) == 1
    match = report.overlaps[0]
    assert match.branch == "feat/bob-auth"
    assert match.owner == "Bob"
    assert "src/auth/login.py" in match.exact_files
    assert "Overlap" not in overlap.format_overlap(report) or "SAME FILE" in overlap.format_overlap(report)

    # Exact file in src/auth absorbs the directory hotspot for that dir.
    text = overlap.format_overlap(report)
    assert "CONFLICT:  src/auth/login.py" in text
    assert "src/auth/login.py" in match.conflict_files

    # Also test pure SAME DIR (no exact file clash).
    _git(repo, "checkout", "-b", "feat/alice-session-only", "main")
    (repo / "src" / "auth" / "session.py").write_text("def session(): return {'v': 2}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "session only")
    dir_report = overlap.compute_overlap(repo, base="main", include_prs=False)
    bob_match = [m for m in dir_report.overlaps if m.branch == "feat/bob-auth"][0]
    assert bob_match.exact_files == ()
    assert bob_match.shared_dirs == ("src/auth",)


def test_overlap_clean_when_branches_disjoint(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)

    _git(repo, "checkout", "-b", "feat/auth")
    (repo / "src" / "auth" / "login.py").write_text("def login(): return 'v2'\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "auth tweak")

    _git(repo, "checkout", "-b", "feat/billing", "main")
    (repo / "src" / "billing" / "invoice.py").write_text("def total(): return 42\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "billing tweak")

    report = overlap.compute_overlap(repo, base="main", include_prs=False)
    assert report.overlaps == ()
    assert "No overlaps" in overlap.format_overlap(report)


def test_status_lists_peer_branches_and_json_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _make_repo(tmp_path)
    _git(repo, "checkout", "-b", "feat/peer")
    (repo / "src" / "billing" / "invoice.py").write_text("def total(): return 10\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "peer billing")
    _git(repo, "checkout", "main")

    monkeypatch.chdir(repo)
    assert cli.main(["status", "--no-gh", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["current_branch"] == "main"
    assert [p["name"] for p in payload["peer_branches"]] == ["feat/peer"]


def test_decide_creates_adr_and_supersedes_old(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    first = decisions.create_decision(
        repo,
        "Use SQLite for local prototype",
        author="Alice",
        choice="SQLite",
        rejected="Postgres (too heavy for day 1)",
        decision_date="2026-12-01",
    )
    assert first.exists()
    second = decisions.create_decision(
        repo,
        "Switch to Postgres for multi-user",
        author="Bob",
        choice="Postgres",
        supersedes=first.name,
        decision_date="2026-12-20",
    )
    assert second.exists()
    assert f"superseded by `{second.name}`" in first.read_text()
    assert f"**Supersedes:** `{first.name}`" in second.read_text()


def test_why_finds_current_decision_and_deleted_history(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    adr = decisions.create_decision(
        repo,
        "Drop offline sync mode",
        choice="Require online git push",
        rejected="CRDT offline sync (complexity too high)",
        decision_date="2026-12-10",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "record offline decision")

    # Later edit removes the CRDT mention from the file.
    adr.write_text(adr.read_text().replace("CRDT offline sync (complexity too high)", "Removed note"))
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "trim rationale")

    data = decisions.trace_topic(repo, "crdt offline")
    assert data["commits"]
    assert any("CRDT offline sync" in line for line in data["deleted_lines"])
    rendered = decisions.format_trace(data)
    assert "Deleted lines" in rendered


def test_why_supports_legacy_context_md(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "CONTEXT.md").write_text("## Decisions\n\n### Cache layer\n- **Chose:** Redis\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "add legacy context")

    data = decisions.trace_topic(repo, "redis")
    assert data["current_hits"]
    assert data["current_hits"][0]["file"] == "CONTEXT.md"


def test_guard_flags_secret_and_unignored_env(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)

    # Clean repo passes.
    stop, warn = guard.run_guard(repo, check_all=True)
    assert stop == [] and warn == []

    # Fake provider-prefix secret (constructed dynamically so repo scanners stay quiet).
    fake_key = "ghp_" + "A1b2C3d4" * 5
    (repo / "config.py").write_text(f'TOKEN = "{fake_key}"\n')
    (repo / ".env").write_text("SECRET=123\n")
    _git(repo, "add", "config.py")

    stop, _ = guard.run_guard(repo, check_all=False)
    assert any("GitHub personal access token" in s for s in stop)
    assert any(".env" in s for s in stop)


def test_guard_install_and_uninstall_hook(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    hook = guard.install_hook(repo)
    assert hook.exists()
    assert guard.HOOK_MARKER in hook.read_text()
    # Idempotent reinstall.
    assert guard.install_hook(repo) == hook
    assert guard.uninstall_hook(repo) is True
    assert not hook.exists()
    assert guard.uninstall_hook(repo) is False


def test_uncommitted_files_handles_spaces_and_renames(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "old name.py").write_text("x = 1\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "add file with space")
    _git(repo, "mv", "old name.py", "new name.py")
    (repo / "another file.py").write_text("y = 2\n")

    files = git_ops.uncommitted_files(repo)
    assert "new name.py" in files
    assert "another file.py" in files
    assert all(not f.startswith('"') for f in files)


def test_empty_repo_and_detached_head_are_safe(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, "init", "-b", "main")
    _git(empty, "config", "user.name", "Alice")
    _git(empty, "config", "user.email", "alice@example.com")
    assert overlap.compute_overlap(empty, include_prs=False).overlaps == ()
    assert decisions.trace_topic(empty, "anything")["current_hits"] == []
    assert guard.run_guard(empty) == ([], [])

    repo = _make_repo(tmp_path)
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "--detach", sha)
    st = overlap.build_status(repo, include_prs=False)
    assert st["current_branch"] == "HEAD"


def test_decide_handles_duplicate_same_day_and_supersede_chain(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    p1 = decisions.create_decision(repo, "Auth strategy", choice="JWT", decision_date="2026-12-05")
    p2 = decisions.create_decision(
        repo, "Auth strategy", choice="Session cookie", supersedes=p1.name, decision_date="2026-12-05"
    )
    p3 = decisions.create_decision(
        repo, "Auth strategy", choice="OAuth2", supersedes=p2.name, decision_date="2026-12-05"
    )
    assert len({p1.name, p2.name, p3.name}) == 3
    assert f"superseded by `{p2.name}`" in p1.read_text()
    assert f"superseded by `{p3.name}`" in p2.read_text()


def test_guard_rls_destructive_sql_and_existing_hook_protection(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / ".env.example").write_text("OPENAI_API_KEY=your_key_here\n")
    (repo / "bad.sql").write_text("create table public.users (id int); -- supabase anon\n")
    (repo / "good.sql").write_text(
        "create table public.items (id int);\n"
        "alter table public.items enable row level security;\n-- supabase anon\n"
    )
    (repo / "wipe.sql").write_text("DELETE FROM users;\n")
    _git(repo, "add", ".")
    stop, warn = guard.run_guard(repo, check_all=True)
    assert any("bad.sql" in s for s in stop)
    assert not any("good.sql" in s for s in stop)
    assert not any(".env.example" in s for s in stop)
    assert any("wipe.sql" in w for w in warn)

    # Never overwrite an existing user-authored pre-commit hook.
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/bin/sh\necho user hook\n")
    with pytest.raises(FileExistsError):
        guard.install_hook(repo)
