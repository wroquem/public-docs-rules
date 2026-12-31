"""Comprobar estáticamente los caminos documentados y la configuración del EE."""

import ast
import html
import re
import sys
from pathlib import Path

from verify_ee_signature import ROOT, validate

REPO = ROOT.parent
DIRECT = re.compile(
    r"(?:^|[;&|]\s*)(?:\$\s*)?(?:ansible-navigator\s+(?:run|exec)|ansible-playbook)\b",
    re.MULTILINE,
)


def validate_policy(root: Path = ROOT, repo: Path = REPO) -> list[str]:
    errors: list[str] = []
    try:
        validate(root, allow_placeholder=True)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        errors.append(f"Imagen de EE inválida: {exc}")
    try:
        tree = ast.parse((root / "tools/verify_ee_signature.py").read_text())
        required_key = any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
            and any(
                isinstance(arg, ast.Constant) and arg.value == "--key"
                for arg in node.args
            )
            and any(
                kw.arg == "required"
                and isinstance(kw.value, ast.Constant)
                and kw.value.value is True
                for kw in node.keywords
            )
            for node in ast.walk(tree)
        )
        if not required_key:
            errors.append("El verificador debe exigir --key")
    except (OSError, SyntaxError) as exc:
        errors.append(f"Verificador ilegible: {exc}")
    paths = [
        *root.rglob("*.md"),
        *root.rglob("*.html"),
        *root.rglob("*.j2"),
        *(
            path
            for path in root.rglob("*")
            if path.is_file() and "templates" in path.parts
        ),
        *(repo / "docs/ansible/golden-path-v2").rglob("*.md"),
        *(repo / "docs/ansible/golden-path-v2").rglob("*.html"),
    ]
    for path in paths:
        for line in path.read_text().splitlines():
            visible = html.unescape(re.sub(r"<[^>]+>", "", line)).strip()
            if DIRECT.search(visible):
                errors.append(f"{path}: ejecución directa: {line.strip()}")
    return errors


def main() -> int:
    errors = validate_policy()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Política de firma del EE: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
