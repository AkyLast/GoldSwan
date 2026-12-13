import ast
import io
import re
import sys
import tokenize
from pathlib import Path

from diff_pr import added_lines, base_and_head, exists, renamed_from, show

PY = {".py"}
JS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"}
CSS = {".css"}
YAML = {".yml", ".yaml"}
PRAGMA = re.compile(r"#\s*(noqa\b|type:|pragma:|-\*-|!)")


def python_comments(text):
    units = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return None
    for token in tokens:
        if token.type == tokenize.COMMENT:
            row = token.start[0]
            if row == 1 and token.string.startswith("#!"):
                continue
            if PRAGMA.match(token.string):
                continue
            units.append((row, row))
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    holders = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.walk(tree):
        if not isinstance(node, holders) or not node.body:
            continue
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            units.append((first.lineno, first.end_lineno or first.lineno))
    return units


REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^")
REGEX_WORDS = {"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw", "yield", "await"}


def c_like_comments(text, slash_slash=True):
    units = []
    i = 0
    n = len(text)
    row = 1
    last = ""
    word = ""
    template_depth = []
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "\n":
            row += 1
            i += 1
            continue
        if ch == "/" and nxt == "*":
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            span = text[i:end]
            units.append((row, row + span.count("\n")))
            row += span.count("\n")
            i = end
            continue
        if slash_slash and ch == "/" and nxt == "/":
            if i > 0 and text[i - 1] == ":":
                i += 2
                continue
            units.append((row, row))
            end = text.find("\n", i)
            i = n if end < 0 else end
            continue
        if ch in "'\"" or (ch == "`" and slash_slash):
            quote = ch
            i += 1
            while i < n:
                c = text[i]
                if c == "\\":
                    if i + 1 < n and text[i + 1] == "\n":
                        row += 1
                    i += 2
                    continue
                if c == "\n":
                    row += 1
                    if quote != "`":
                        break
                if quote == "`" and c == "$" and i + 1 < n and text[i + 1] == "{":
                    template_depth.append(1)
                    i += 2
                    break
                if c == quote:
                    i += 1
                    break
                i += 1
            last = quote
            word = ""
            continue
        if template_depth and ch in "{}":
            if ch == "{":
                template_depth[-1] += 1
            else:
                template_depth[-1] -= 1
                if template_depth[-1] == 0:
                    template_depth.pop()
                    i += 1
                    while i < n:
                        c = text[i]
                        if c == "\\":
                            i += 2
                            continue
                        if c == "\n":
                            row += 1
                        if c == "$" and i + 1 < n and text[i + 1] == "{":
                            template_depth.append(1)
                            i += 2
                            break
                        if c == "`":
                            i += 1
                            break
                        i += 1
                    last = "`"
                    word = ""
                    continue
        if slash_slash and ch == "/" and (last in REGEX_BEFORE or last == "" or word in REGEX_WORDS):
            j = i + 1
            in_class = False
            while j < n and text[j] != "\n":
                c = text[j]
                if c == "\\":
                    j += 2
                    continue
                if c == "[":
                    in_class = True
                elif c == "]":
                    in_class = False
                elif c == "/" and not in_class:
                    break
                j += 1
            if j < n and text[j] == "/":
                i = j + 1
                last = "/"
                word = ""
                continue
        if not ch.isspace():
            if ch.isalnum() or ch in "_$":
                word = word + ch if last and (last.isalnum() or last in "_$") else ch
            else:
                word = ""
            last = ch
        i += 1
    return units


def yaml_comments(text):
    units = []
    for row, line in enumerate(text.splitlines(), start=1):
        quote = ""
        for k, ch in enumerate(line):
            if quote:
                if ch == quote:
                    quote = ""
                continue
            if ch in "'\"" and (k == 0 or line[k - 1] in " \t:[{,-"):
                quote = ch
                continue
            if ch == "#" and (k == 0 or line[k - 1] in " \t"):
                units.append((row, row))
                break
    return units


def comments(path, text):
    suffix = Path(path).suffix.lower()
    if suffix in PY:
        return python_comments(text)
    if suffix in JS:
        return c_like_comments(text)
    if suffix in CSS:
        return c_like_comments(text, slash_slash=False)
    if suffix in YAML:
        return yaml_comments(text)
    return []


def main():
    base, head = base_and_head(sys.argv[1:])
    origins = renamed_from(base, head)
    problems = []
    for path, rows in sorted(added_lines(base, head).items()):
        if Path(path).suffix.lower() not in PY | JS | CSS | YAML:
            continue
        after = comments(path, show(head, path))
        if after is None:
            problems.append(f"{path}: não foi possível ler o arquivo para procurar comentários")
            continue
        old_path = origins.get(path, path)
        before = comments(old_path, show(base, old_path)) if exists(base, old_path) else []
        if before is None:
            before = []
        if len(after) <= len(before):
            continue
        source = show(head, path).splitlines()
        touched = [(start, end) for start, end in after if any(start <= row <= end for row in rows)]
        problems.append(f"{path}: {len(before)} -> {len(after)} comentários ou docstrings")
        for start, _end in touched:
            problems.append(f"  {path}:{start}: {source[start - 1].strip()[:120]}")
    if problems:
        print("O PR aumenta a quantidade de comentários ou docstrings (regra do projeto: nenhum comentário novo):")
        print("\n".join(problems))
        return 1
    print("Nenhum comentário ou docstring a mais.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
