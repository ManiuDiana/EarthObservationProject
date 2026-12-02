"""Check that no secrets are tracked by git or present anywhere in git history.

Usage:   python scripts/check_secrets.py          (exit code 0 = clean, 1 = problem found)
Also runs automatically before each commit if you enable the hook:
         git config core.hooksPath .githooks

Checks:
 1. .env is ignored by git and not tracked.
 2. No file in ANY commit of the history contains something that looks like an API key,
    or a non-empty value for one of our secret variables.
 3. The same for files staged for the next commit.
"""
from __future__ import annotations

import re
import subprocess
import sys

# Patterns are written so this file itself never matches them.
PATTERNS = {
    "OpenAI-style key": re.compile(r"sk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}"),
    "Secret assignment": re.compile(
        r"(?m)^[+\-\s]*(?:OPENAI_API_KEY|CDSE_CLIENT_SECRET|CDSE_CLIENT_ID)\s*=\s*['\"]?[A-Za-z0-9_\-]{8,}"),
    "Bearer token": re.compile(r"Bearer\s+eyJ[A-Za-z0-9_\-]{20,}"),
}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False).stdout


def scan(text: str, where: str) -> list[str]:
    hits = []
    for name, pat in PATTERNS.items():
        for m in pat.finditer(text):
            # Never print the secret itself - only where it is and a masked prefix.
            hits.append(f"{name} in {where}: '{m.group(0)[:6]}...'")
    return hits


def main() -> int:
    problems: list[str] = []

    # 1. .env handling
    if git("ls-files", ".env").strip():
        problems.append(".env is TRACKED by git. Run: git rm --cached .env")
    if subprocess.run(["git", "check-ignore", "-q", ".env"]).returncode != 0:
        problems.append(".env is NOT ignored. Add '.env' to .gitignore.")
    if git("log", "--all", "--oneline", "--", ".env").strip():
        problems.append(".env appears in git history. The key must be rotated (revoked) and history rewritten.")

    # 2. Full history: every added line in every commit, on all branches.
    problems += scan(git("log", "--all", "-p", "--no-color"), "git history")

    # 3. Staged changes (what the next commit would contain).
    problems += scan(git("diff", "--cached", "--no-color"), "staged changes")

    if problems:
        print("SECRET CHECK FAILED:")
        for p in problems:
            print("  -", p)
        return 1
    n = git("rev-list", "--all", "--count").strip() or "0"
    print(f"Secret check passed: .env ignored and untracked; {n} commit(s) + staged changes scanned, nothing found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
