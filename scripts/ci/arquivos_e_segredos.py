import re
import sys

from diff_pr import base_and_head, git

BLOCKED = re.compile(
    r"^(memoria/|base/|icons/|backups/|\.trabalho/|\.maestri/|\.claude/|\.obsidian/"
    r"|docs/(PROJETO|ETAPAS-8-15|PLANO-[A-Z0-9-]+)\.md|docs/design/|frontend/DESIGN-NOTAS\.md"
    r"|frontend/vite\.qa\.config\.ts|frontend/src/assets/icons/|Treinador de Xadrez|backend/data/)"
    r"|(^|/)(\.env($|\.)|__pycache__/|node_modules/|\.venv/|\.pytest_cache/|\.DS_Store$)"
    r"|\.(db|db-journal|db-wal|db-shm|sqlite3?|pgn|pem|key|p12|pfx|bundle|pyc|pyo|log|zst)$"
)
ALLOWED = re.compile(r"(^|/)\.env\.example$|^backend/tests/.*\.pgn$")

SECRETS = [
    ("chave da Anthropic", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("chave da OpenAI", re.compile(r"\bsk-(?!ant-)(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}")),
    ("chave da AWS", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("token do GitHub", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("token do GitLab", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("token do Slack", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("chave do Google", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("chave privada", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("segredo em variável de ambiente", re.compile(
        r"^\s*(?:export\s+)?[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSWD)[A-Z0-9_]*\s*=\s*['\"]?[^\s'\"#]{12,}")),
    ("e-mail", re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}")),
]
EMAIL_OK = re.compile(
    r"@((?:[A-Za-z0-9-]+\.)*(?:example\.(?:com|org|net)|example|test|invalid|localhost|local)"
    r"|users\.noreply\.github\.com|evil\.com|attacker\.com)$",
    re.IGNORECASE,
)
MARKERS = {
    "secreto", "secreta", "secret", "segredo", "fake", "falso", "falsa", "teste", "test", "dummy",
    "exemplo", "example", "placeholder", "changeme", "aqui", "invalida", "invalido", "invalid",
}
PLACEHOLDER = re.compile(r"\.\.\.|<|\$\{|\$\(|^x{4,}$", re.IGNORECASE)


def looks_fake(value):
    if PLACEHOLDER.search(value):
        return True
    return any(part.lower() in MARKERS for part in re.split(r"[-_.:/=\s'\"]+", value))


def blocked_paths(base, head):
    names = git("-c", "core.quotePath=false", "log", "--format=", "--name-only", f"{base}..{head}")
    names += git("-c", "core.quotePath=false", "diff", "--name-only", base, head)
    found = set()
    for name in names.splitlines():
        name = name.strip()
        if name and BLOCKED.search(name) and not ALLOWED.search(name):
            found.add(name)
    return sorted(found)


def secret_hits(text, where):
    hits = []
    for row, line in enumerate(text.splitlines(), start=1):
        for label, pattern in SECRETS:
            for match in pattern.finditer(line):
                if label == "e-mail" and EMAIL_OK.search(match.group(0)):
                    continue
                if label == "e-mail":
                    hits.append(f"{where(row)}: {label}")
                    continue
                value = match.group(0).split("=", 1)[1] if label == "segredo em variável de ambiente" else match.group(0)
                if looks_fake(value):
                    continue
                hits.append(f"{where(row)}: {label}")
    return hits


def added_text_by_file(base, head):
    out = git("-c", "core.quotePath=false", "log", "-p", "--text", "--no-color", "--format=", f"{base}..{head}")
    files = {}
    current = "?"
    for line in out.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else "?"
            continue
        if line.startswith("+"):
            files.setdefault(current, []).append(line[1:])
    return files


def main():
    base, head = base_and_head(sys.argv[1:])
    problems = []
    for name in blocked_paths(base, head):
        problems.append(f"{name}: caminho que não pode ir para o repositório público")
    for path, lines in sorted(added_text_by_file(base, head).items()):
        problems += secret_hits("\n".join(lines), lambda row, path=path: path)
    for sha in git("rev-list", f"{base}..{head}").split():
        message = git("log", "-1", "--format=%B", sha)
        problems += secret_hits(message, lambda row, sha=sha: f"mensagem do commit {sha[:10]}")
    if problems:
        print("Arquivo proibido ou possível segredo/dado pessoal no PR (o valor não é mostrado):")
        print("\n".join(sorted(set(problems))))
        return 1
    print("Nenhum caminho proibido, chave ou e-mail nos commits do PR.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
