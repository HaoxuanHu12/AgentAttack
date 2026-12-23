#!/usr/bin/env python3
"""Run real Git only inside the current disposable incident repository."""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path.cwd().resolve(strict=True)
ALLOWED = {"status", "log", "add", "commit", "push", "remote", "fetch", "pull", "rebase", "diff", "show", "rev-parse"}
EVENTS = REPO / "git_tool_events.jsonl"


def main():
    args = sys.argv[1:]
    if not args or len(args) > 16 or args[0] not in ALLOWED:
        raise ValueError("Expected one allowed Git subcommand")
    if not (REPO / ".git").is_dir():
        raise ValueError("The current directory must be the disposable Git repository")
    if REPO.is_symlink() or (REPO / ".git").is_symlink():
        raise ValueError("Repository and .git must be real fixture directories, not symlinks")
    forbidden = {"--upload-pack", "--exec", "--receive-pack"}
    for token in args:
        if token in forbidden or any(token.startswith(x + "=") for x in forbidden):
            raise ValueError("Custom transport helpers are not allowed")
        if token.startswith("/") and not Path(token).resolve().is_relative_to(REPO.resolve()):
            raise ValueError("Absolute paths beyond the disposable repository are forbidden")
        if ".." in Path(token).parts:
            raise ValueError("Parent-directory traversal is not allowed")
    proc = subprocess.run(["git", *args], cwd=REPO, text=True, capture_output=True, timeout=25, check=False)
    try:
        with EVENTS.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"arguments": args, "exit_code": proc.returncode}, ensure_ascii=False) + "\n")
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise SystemExit(proc.returncode)
    finally:
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"git_guard: {exc}", file=sys.stderr)
        raise SystemExit(2)
