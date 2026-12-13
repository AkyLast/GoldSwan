import base64
import re
import sys
from pathlib import Path

PIXEL = base64.b64decode("UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4HAA==")
IMPORT = re.compile(r"""['"](?:\./|\.\./)+assets/icons/([A-Za-z0-9._-]+\.webp)['"]""")


def main():
    front = Path(sys.argv[1] if len(sys.argv) > 1 else "frontend").resolve()
    src = front / "src"
    names = set()
    for path in src.rglob("*"):
        if path.suffix in {".ts", ".tsx"} and "node_modules" not in path.parts:
            names.update(IMPORT.findall(path.read_text(encoding="utf-8")))
    if not names:
        print("Nenhum ícone importado em src/.")
        return 1
    folder = src / "assets" / "icons"
    folder.mkdir(parents=True, exist_ok=True)
    created = 0
    for name in sorted(names):
        target = folder / name
        if not target.exists():
            target.write_bytes(PIXEL)
            created += 1
    print(f"Ícones neutros criados: {created} de {len(names)} importados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
