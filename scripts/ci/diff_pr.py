import os
import re
import subprocess
from pathlib import Path

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def repo_root():
    return Path(git("rev-parse", "--show-toplevel").strip())


def base_and_head(argv):
    head = argv[1] if len(argv) > 1 else os.environ.get("PR_HEAD") or "HEAD"
    base = argv[0] if argv else os.environ.get("PR_BASE") or ""
    if not base:
        base = git("merge-base", "origin/main", head).strip()
    return base, head


def changed_files(base, head):
    out = git("-c", "core.quotePath=false", "diff", "--name-only", "--diff-filter=ACMR", "-z", base, head)
    return [name for name in out.split("\0") if name]


def added_lines(base, head):
    out = git("-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", "-U0", "--diff-filter=ACMR", base, head)
    result = {}
    current = None
    in_header = False
    row = 0
    for line in out.splitlines():
        if line.startswith("diff --git "):
            in_header = True
            current = None
            continue
        if in_header:
            if line.startswith("+++ "):
                current = line[6:] if line.startswith("+++ b/") else None
                if current is not None:
                    result.setdefault(current, set())
            match = HUNK.match(line)
            if not match:
                continue
            in_header = False
        match = HUNK.match(line)
        if match:
            row = int(match.group(1))
            continue
        if current is None:
            continue
        if line.startswith("+"):
            result[current].add(row)
            row += 1
        elif line.startswith(" "):
            row += 1
    return result


def show(rev, path):
    return subprocess.run(["git", "show", f"{rev}:{path}"], check=True, capture_output=True).stdout.decode("utf-8", errors="replace")


def exists(rev, path):
    return subprocess.run(["git", "cat-file", "-e", f"{rev}:{path}"], capture_output=True).returncode == 0


def renamed_from(base, head):
    out = git("-c", "core.quotePath=false", "diff", "--name-status", "-M", "-z", "--diff-filter=R", base, head)
    parts = [part for part in out.split("\0") if part]
    origins = {}
    for k in range(0, len(parts) - 2, 3):
        origins[parts[k + 2]] = parts[k + 1]
    return origins
