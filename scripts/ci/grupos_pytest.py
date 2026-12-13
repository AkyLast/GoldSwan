import fnmatch
import json
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKIP_DIRS = {"__pycache__", "node_modules", "venv", "build", "dist", "CVS", "_darcs", "{arch}"}
PATTERNS = ("test_*.py", "*_test.py")


def test_files(tests_dir):
    root = Path(tests_dir)
    found = []
    for path in root.rglob("*.py"):
        relative = path.relative_to(root)
        if any(part.startswith(".") or part in SKIP_DIRS or part.endswith(".egg") for part in relative.parts[:-1]):
            continue
        if any(fnmatch.fnmatch(path.name, pattern) for pattern in PATTERNS):
            found.append(relative.as_posix())
    return sorted(found)


def groups(tests_dir, count):
    times = json.loads((HERE / "tempos_pytest.json").read_text(encoding="utf-8"))
    files = test_files(tests_dir)
    default = statistics.median(times.values()) if times else 1.0
    weights = {name: times.get(name, default) for name in files}
    buckets = [[0.0, i, []] for i in range(count)]
    for name in sorted(files, key=lambda n: (-weights[n], n)):
        bucket = min(buckets, key=lambda b: (b[0], b[1]))
        bucket[0] += weights[name]
        bucket[2].append(name)
    return buckets


def collected_files(tests_dir):
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", tests_dir],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"pytest não conseguiu coletar:\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    prefix = tests_dir.rstrip("/") + "/"
    files = set()
    for line in proc.stdout.splitlines():
        if "::" in line:
            node = line.split("::", 1)[0]
            files.add(node.removeprefix(prefix))
    return files


def main():
    index, count = int(sys.argv[1]), int(sys.argv[2])
    tests_dir = sys.argv[3] if len(sys.argv) > 3 else "tests"
    mode = sys.argv[4] if len(sys.argv) > 4 else ""
    buckets = groups(tests_dir, count)
    if mode == "--resumo":
        total, _, names = buckets[index - 1]
        print(f"grupo {index} de {count}: {len(names)} arquivos, {total:.0f} s estimados")
        return 0
    if mode == "--conferir":
        planned = {name for _, _, names in buckets for name in names}
        collected = collected_files(tests_dir)
        missing = sorted(collected - planned)
        extra = sorted(planned - collected)
        for name in extra:
            print(f"nos grupos sem teste coletado: {name}")
        if missing:
            print("Arquivos que o pytest coleta e nenhum grupo roda:")
            for name in missing:
                print(f"fora dos grupos: {name}")
            return 1
        print(f"Os {count} grupos cobrem os {len(collected)} arquivos que o pytest coleta.")
        return 0
    print("\n".join(f"{tests_dir.rstrip('/')}/{name}" for name in sorted(buckets[index - 1][2])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
