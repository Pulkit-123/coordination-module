"""Narrow, high-signal safety check for unrecoverable mistakes + repo-local git hook."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from . import git_ops

SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", "target", ".next",
    "venv", ".venv", "__pycache__", "vendor", ".terraform",
}
TEXT_EXT = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".rs", ".go", ".rb", ".java",
    ".kt", ".swift", ".php", ".vue", ".svelte", ".sql", ".env", ".yml",
    ".yaml", ".json", ".toml", ".sh", ".tf", ".md", "",
}

SECRETS = [
    (r"sk-[A-Za-z0-9]{20,}", "an OpenAI-style secret key"),
    (r"sk-ant-[A-Za-z0-9_-]{20,}", "an Anthropic API key"),
    (r"ghp_[A-Za-z0-9]{30,}", "a GitHub personal access token"),
    (r"gho_[A-Za-z0-9]{30,}", "a GitHub OAuth token"),
    (r"AKIA[0-9A-Z]{16}", "an AWS access key id"),
    (r"AIza[0-9A-Za-z_-]{30,}", "a Google API key"),
    (r"xox[baprs]-[0-9A-Za-z-]{10,}", "a Slack token"),
    (r"sk_live_[0-9A-Za-z]{20,}", "a live Stripe secret key"),
    (r"rk_live_[0-9A-Za-z]{20,}", "a live Stripe restricted key"),
    (r"sb_secret_[A-Za-z0-9_-]{16,}", "a Supabase secret key"),
    (r"gsk_[A-Za-z0-9]{30,}", "a Groq API key"),
    (r"hf_[A-Za-z0-9]{30,}", "a Hugging Face token"),
    (r"xai-[A-Za-z0-9]{30,}", "an xAI API key"),
    (r"pplx-[A-Za-z0-9]{30,}", "a Perplexity API key"),
    (r"glpat-[A-Za-z0-9_-]{15,}", "a GitLab personal access token"),
    (r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", "a private key"),
    (
        r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
        "a JWT (verify it is not a live service token)",
    ),
]

PLACEHOLDER = re.compile(
    r"your[_-]?key|example|placeholder|xxx+|<[^>]+>|change[_-]?me|dummy|sample|"
    r"todo|fake|test[_-]?key|\.\.\.",
    re.I,
)

HOOK_MARKER = "# installed by coord guard"
HOOK_SCRIPT = f"""#!/usr/bin/env bash
{HOOK_MARKER}
set -e
if command -v coord >/dev/null 2>&1; then
  exec coord guard
fi
"""


def _is_env_file(path: str) -> bool:
    b = os.path.basename(path)
    return b.startswith(".env") or b in (
        "credentials", "secrets", ".npmrc", ".netrc", ".pypirc",
    )


def _is_example_env(path: str) -> bool:
    b = os.path.basename(path).lower()
    return any(tok in b for tok in ("example", "sample", "template"))


def _files_to_check(root: Path, check_all: bool) -> list[str]:
    if check_all:
        res = git_ops.run_cmd(["git", "ls-files"], cwd=root)
        return [line for line in res.stdout.splitlines() if line]
    for args in (
        ["git", "diff", "--cached", "--name-only"],
        ["git", "diff", "--name-only"],
        ["git", "ls-files"],
    ):
        res = git_ops.run_cmd(args, cwd=root)
        names = [line for line in res.stdout.splitlines() if line]
        if names:
            return names
    return []


def run_guard(root: Path, check_all: bool = False) -> tuple[list[str], list[str]]:
    stop: list[str] = []
    warn: list[str] = []

    tracked = git_ops.run_cmd(["git", "ls-files"], cwd=root).stdout.splitlines()
    for f in tracked:
        if _is_env_file(f) and not _is_example_env(f):
            stop.append(
                f"{f} is tracked by git. Add it to .gitignore and run: git rm --cached {f}"
            )

    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith(".")]
        for f in fn:
            if not _is_env_file(f) or _is_example_env(f):
                continue
            rel = str(Path(dp, f).relative_to(root))
            if git_ops.run_cmd(["git", "check-ignore", rel], cwd=root).stdout.strip():
                continue
            if git_ops.run_cmd(["git", "ls-files", "--error-unmatch", rel], cwd=root).stdout.strip():
                continue
            stop.append(f"{rel} is not in .gitignore (risk of committing secrets).")

    for rel in _files_to_check(root, check_all):
        full = root / rel
        if not full.is_file() or _is_env_file(rel):
            continue
        if full.suffix not in TEXT_EXT or full.stat().st_size > 400_000:
            continue
        text = full.read_text(encoding="utf-8", errors="ignore")
        lines = text.splitlines()

        for pattern, what in SECRETS:
            m = re.search(pattern, text)
            if not m:
                continue
            line_no = text[:m.start()].count("\n") + 1
            line = lines[line_no - 1] if line_no <= len(lines) else ""
            if PLACEHOLDER.search(line):
                continue
            stop.append(f"{rel}:{line_no} looks like {what} ({m.group(0)[:12]}…).")
            break

        if full.suffix == ".sql":
            creates = re.findall(
                r"create\s+table\s+(?:if\s+not\s+exists\s+)?"
                r"[\"']?(?:public\.)?([A-Za-z_][\w]*)",
                text, re.I,
            )
            enabled = {
                t.lower()
                for t in re.findall(
                    r"alter\s+table\s+[\"']?(?:public\.)?([A-Za-z_][\w]*)[\"']?\s+"
                    r"enable\s+row\s+level\s+security",
                    text, re.I,
                )
            }
            missing = [t for t in creates if t.lower() not in enabled]
            if missing and re.search(r"supabase|auth\.uid\(\)|anon|service_role", text, re.I):
                stop.append(
                    f"{rel} creates {', '.join(missing[:4])} without enabling row-level security."
                )

        if full.suffix in {".sql", ".py", ".js", ".ts", ".rb", ".go"}:
            for pattern, what in (
                (r"\bdrop\s+table\b(?!\s+if\s+exists\s+\w*temp)", "drops a table"),
                (r"\btruncate\s+table\b", "empties a table completely"),
                (r"\bdelete\s+from\s+[\w.\"']+\s*;", "deletes every row (no WHERE clause)"),
            ):
                m = re.search(pattern, text, re.I)
                if m:
                    line_no = text[:m.start()].count("\n") + 1
                    warn.append(f"{rel}:{line_no} {what}.")
                    break

    return stop, warn


def format_guard(stop: list[str], warn: list[str]) -> str:
    if not stop and not warn:
        return "Guard clean: no secrets, tracked .env files, or risky migrations found."
    lines: list[str] = []
    if stop:
        lines.append("STOP (unrecoverable once pushed):")
        for s in stop:
            lines.append(f"  !! {s}")
    if warn:
        if lines:
            lines.append("")
        lines.append("Warnings:")
        for w in warn:
            lines.append(f"  ?  {w}")
    return "\n".join(lines)


def install_hook(root: Path) -> Path:
    hook_path = root / ".git" / "hooks" / "pre-commit"
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    if hook_path.exists():
        existing = hook_path.read_text(encoding="utf-8", errors="ignore")
        if HOOK_MARKER in existing:
            return hook_path
        raise FileExistsError(
            f"{hook_path} already exists and was not created by coord. "
            "Add `coord guard` to it manually."
        )
    hook_path.write_text(HOOK_SCRIPT, encoding="utf-8")
    hook_path.chmod(hook_path.stat().st_mode | stat.S_IEXEC)
    return hook_path


def uninstall_hook(root: Path) -> bool:
    hook_path = root / ".git" / "hooks" / "pre-commit"
    if not hook_path.exists():
        return False
    existing = hook_path.read_text(encoding="utf-8", errors="ignore")
    if HOOK_MARKER not in existing:
        return False
    hook_path.unlink()
    return True
