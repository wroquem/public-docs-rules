"""Comprueba la estructura de los playbooks distribuidos."""

import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = frozenset(
    {
        "tasks",
        "pre_tasks",
        "post_tasks",
        "handlers",
        "vars",
        "vars_files",
        "connection",
        "become",
    }
)

ALLOWED = frozenset(
    {
        "name",
        "hosts",
        "gather_facts",
        "serial",
        "max_fail_percentage",
        "any_errors_fatal",
        "order",
        "strategy",
        "roles",
    }
)


def check_playbook(path: Path) -> list[str]:
    """Devuelve los errores de estructura de un archivo YAML."""
    try:
        return check_content(path.read_text(encoding="utf-8"), str(path))
    except OSError as exc:
        return [f"{path}: no se puede leer el playbook: {exc}"]


def check_content(text: str, path: str) -> list[str]:
    """Valida el contenido de un playbook."""
    try:
        content: Any = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return [f"{path}: no se puede leer el playbook: {exc}"]
    if (
        not isinstance(content, list)
        or len(content) != 1
        or not isinstance(content[0], dict)
    ):
        return [f"{path}: debe contener exactamente un play"]
    play = content[0]
    errors = [
        f"{path}: campo prohibido {key}" for key in sorted(FORBIDDEN & play.keys())
    ]
    errors.extend(
        f"{path}: campo no permitido {key}"
        for key in sorted(set(play) - ALLOWED - FORBIDDEN, key=str)
    )
    roles = play.get("roles")
    if not isinstance(roles, list) or len(roles) != 1:
        errors.append(f"{path}: debe llamar exactamente un rol estratégico")
    else:
        role = roles[0]
        if isinstance(role, dict):
            if set(role) != {"role"}:
                errors.append(
                    f"{path}: el rol solo admite la clave role, sin vars, when ni tags"
                )
            role = role.get("role")
        if not isinstance(role, str) or not role.split(".")[-1].startswith("strategy_"):
            errors.append(f"{path}: el rol debe comenzar por strategy_")
    return errors


FENCE = re.compile(
    r"^```(?:yaml|yml)\s*\n(.*?)^```\s*$", re.MULTILINE | re.DOTALL | re.IGNORECASE
)
PLAY = re.compile(r"^-\s*[\w.]+\s*:", re.MULTILINE)
HOSTS = re.compile(r"^\s*(?:-\s*)?hosts\s*:", re.MULTILINE)


def check_document(path: Path) -> list[str]:
    """Revisa playbooks en bloques YAML sin confundir inventarios."""
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"{path}: no se puede leer el documento: {exc}"]
    for match in FENCE.finditer(text):
        block = match.group(1)
        if not PLAY.search(block) or not (
            HOSTS.search(block) or "import_playbook:" in block
        ):
            continue
        line = text.count("\n", 0, match.start()) + 1
        # La copia histórica inmutable usa un marcador para el rol estratégico.
        if path == ROOT / "docs/ansible/v1/golden-path-deploy-k8s/index.md":
            block = block.replace("<rol_estrategico>", "strategy_ejemplo")
        errors.extend(check_content(block, f"{path}:{line}"))
    return errors


def main() -> int:
    """Revisa los playbooks del repositorio."""
    errors: list[str] = []
    for path in sorted(ROOT.rglob("*")):
        if (
            path.is_file()
            and path.suffix in {".yml", ".yaml"}
            and "playbooks" in path.parts
            and "molecule" not in path.parts
        ):
            errors.extend(check_playbook(path))
    documents = list((ROOT / "docs").rglob("*.md"))
    for project in ("ansible-platform", "ansible-platform-v2"):
        documents.extend((ROOT / project).glob("README*.md"))
    for path in sorted(documents):
        errors.extend(check_document(path))
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
