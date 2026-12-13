import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from diff_pr import base_and_head, changed_files, git, show

HERE = Path(__file__).resolve().parent
RUFF = os.environ.get("RUFF", "ruff")
BANDIT = os.environ.get("BANDIT", "bandit")


def materialize(rev, paths, target):
    present = []
    tracked = set(git("ls-tree", "-r", "--name-only", rev).splitlines())
    for path in paths:
        if path not in tracked:
            continue
        dest = target / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(show(rev, path), encoding="utf-8")
        present.append(path)
    return present


def ruff_findings(root, paths):
    if not paths:
        return []
    proc = subprocess.run(
        [RUFF, "check", "--config", str(HERE / "ruff.toml"), "--no-cache", "--output-format", "json", "--exit-zero", *paths],
        cwd=root, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"ruff falhou: {proc.stderr.strip()}")
    return [
        (Path(item["filename"]).resolve().relative_to(root.resolve()).as_posix(), item["code"] or "E999",
         item["location"]["row"], item["message"])
        for item in json.loads(proc.stdout or "[]")
    ]


def bandit_findings(root, paths):
    targets = [p for p in paths if "/tests/" not in f"/{p}" and not Path(p).name.startswith("test_")]
    if not targets:
        return []
    proc = subprocess.run(
        [BANDIT, "-q", "-f", "json", "--severity-level", "medium", "--confidence-level", "medium", *targets],
        cwd=root, capture_output=True, text=True,
    )
    if proc.returncode not in (0, 1):
        raise SystemExit(f"bandit falhou: {proc.stderr.strip()}")
    data = json.loads(proc.stdout or "{}")
    unread = [
        (Path(item["filename"]).as_posix().removeprefix("./"), "ERRO", 0, f"bandit não leu: {item['reason']}")
        for item in data.get("errors", [])
    ]
    return unread + [
        (Path(item["filename"]).as_posix().removeprefix("./"), item["test_id"], item["line_number"],
         f"{item['issue_text']} ({item['issue_severity']}/{item['issue_confidence']})")
        for item in data.get("results", [])
    ]


def new_findings(before, after):
    remaining = Counter((path, code) for path, code, _, _ in before)
    fresh = []
    for finding in sorted(after):
        key = finding[:2]
        if remaining[key] > 0:
            remaining[key] -= 1
        else:
            fresh.append(finding)
    return fresh


def main():
    base, head = base_and_head(sys.argv[1:])
    paths = [p for p in changed_files(base, head) if p.endswith(".py")]
    if not paths:
        print("Nenhum arquivo Python mudou.")
        return 0
    work = Path(tempfile.mkdtemp(prefix="estatica-", dir=os.environ.get("RUNNER_TEMP") or os.environ.get("TMPDIR")))
    try:
        head_root = work / "head"
        base_root = work / "base"
        head_paths = materialize(head, paths, head_root)
        base_paths = materialize(base, paths, base_root)
        problems = []
        for tool, run in (("ruff", ruff_findings), ("bandit", bandit_findings)):
            fresh = new_findings(run(base_root, base_paths), run(head_root, head_paths))
            for path, code, row, message in fresh:
                problems.append(f"{tool} {path}:{row} {code} {message}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"Arquivos Python analisados: {len(paths)}")
    if problems:
        print("Achados novos trazidos pelo PR:")
        print("\n".join(problems))
        return 1
    print("Nenhum achado novo de ruff ou bandit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
