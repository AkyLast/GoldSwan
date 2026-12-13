import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def groups(tests_dir, count):
    times = json.loads((HERE / "tempos_pytest.json").read_text(encoding="utf-8"))
    files = sorted(p.name for p in Path(tests_dir).glob("test_*.py"))
    default = statistics.median(times.values()) if times else 1.0
    weights = {name: times.get(name, default) for name in files}
    buckets = [[0.0, i, []] for i in range(count)]
    for name in sorted(files, key=lambda n: (-weights[n], n)):
        bucket = min(buckets, key=lambda b: (b[0], b[1]))
        bucket[0] += weights[name]
        bucket[2].append(name)
    return buckets


def main():
    index, count = int(sys.argv[1]), int(sys.argv[2])
    tests_dir = sys.argv[3] if len(sys.argv) > 3 else "backend/tests"
    buckets = groups(tests_dir, count)
    if len(sys.argv) > 4 and sys.argv[4] == "--resumo":
        for total, i, names in buckets:
            print(f"grupo {i + 1}: {len(names)} arquivos, {total:.0f} s estimados")
        return 0
    print("\n".join(f"tests/{name}" for name in sorted(buckets[index - 1][2])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
