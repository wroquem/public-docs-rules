"""Check that distributed variable files do not define inventory connection keys."""

import json
import re
import sys
import tarfile
import textwrap
from pathlib import Path
from typing import Any

import yaml

FORBIDDEN = frozenset(
    {"deploy_k8s_namespace", "deploy_k8s_cluster", "deploy_k8s_credentials"}
)
ROOT = Path(__file__).resolve().parents[1]


def find_forbidden(value: Any) -> set[str]:
    """Find forbidden mapping keys recursively, including nested lists."""
    if isinstance(value, dict):
        found = {
            key
            for key in value
            if isinstance(key, str)
            and (key in FORBIDDEN or key.startswith(("ansible_", "k8s_inventory_")))
        }
        for child in value.values():
            found.update(find_forbidden(child))
        return found
    if isinstance(value, list):
        found = set()
        for child in value:
            found.update(find_forbidden(child))
        return found
    return set()


def parse_content(content: str, name: str) -> set[str]:
    """Parse JSON strictly or all YAML documents and inspect their keys."""
    if name.endswith(".json"):
        return find_forbidden(json.loads(content))
    return set().union(*(find_forbidden(doc) for doc in yaml.safe_load_all(content)))


def check_markdown(path: Path) -> set[str]:
    """Inspect fenced examples and validate the scope of annotated blocks."""
    lines = path.read_text(encoding="utf-8").splitlines()
    found: set[str] = set()
    marker = None
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if line in {"<!-- checker: inventory -->", "<!-- checker: configuration -->"}:
            if marker:
                found.add("marcador sin bloque")
            marker = line.split(": ")[1].split()[0]
            index += 1
            continue
        fence = re.match(r"^(`{3,}|~{3,})([^`]*)$", line)
        if not fence and re.match(r"^(?: {4}|\t)\S", lines[index]):
            indented_block: list[str] = []
            while index < len(lines) and (
                not lines[index].strip() or re.match(r"^(?: {4}|\t)", lines[index])
            ):
                indented_block.append(lines[index])
                index += 1
            content = textwrap.dedent("\n".join(indented_block))
            try:
                found.update(parse_content(content, "example.yml"))
            except yaml.YAMLError:
                pass
            continue
        if not fence:
            if line and marker:
                found.add("marcador sin bloque")
                marker = None
            index += 1
            continue
        delimiter = fence.group(1)
        block: list[str] = []
        index += 1
        while index < len(lines) and not re.fullmatch(
            re.escape(delimiter[0]) + "{" + str(len(delimiter)) + r",}\s*",
            lines[index].strip(),
        ):
            block.append(lines[index])
            index += 1
        if index == len(lines):
            found.add("bloque sin cierre")
        content = textwrap.dedent("\n".join(block))
        keys: set[str] = set()
        for match in re.finditer(
            r"(?m)^\s*[- ]*[\"']?([a-zA-Z_][a-zA-Z_0-9]*)[\"']?\s*:", content
        ):
            keys.update(find_forbidden({match.group(1): None}))
        try:
            keys.update(parse_content(content, "example.yml"))
        except yaml.YAMLError:
            pass
        if marker == "configuration":
            keys.difference_update({"ansible_core", "ansible_runner"})
        if marker:
            try:
                data = yaml.safe_load(content)
            except yaml.YAMLError:
                data = None
            if marker == "inventory":
                valid = (
                    isinstance(data, dict)
                    and bool(keys)
                    and all(
                        str(key) == "all"
                        or key in FORBIDDEN
                        or str(key).startswith(("ansible_", "k8s_inventory_"))
                        for key in data
                    )
                )
            else:
                valid = (
                    isinstance(data, dict)
                    and {"version", "images", "dependencies"} <= set(data)
                    and not keys
                )
            if not valid:
                found.add("marcador " + marker + " inválido")
                found.update(keys)
        else:
            found.update(keys)
        marker = None
        index += 1
    if marker:
        found.add("marcador sin bloque")
    return found


def check_template(root: Path) -> list[str]:
    """Verify the template's complete file-loading guard and its allowlist."""
    path = root / "aap/job-template.yml"
    if not path.exists() and not (root / "aap").exists():
        return []
    try:
        plays = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(plays, list) or len(plays) != 1:
            raise ValueError("se esperaba un solo play")
        play = plays[0]
        if set(play) != {"name", "hosts", "connection", "gather_facts", "tasks"}:
            raise ValueError("estructura del play no admitida")
        if (play["hosts"], play["connection"], play["gather_facts"]) != (
            "localhost",
            "local",
            False,
        ):
            raise ValueError("contexto del play no admitido")
        tasks = play["tasks"]
        if not isinstance(tasks, list) or len(tasks) != 2:
            raise ValueError("se esperan únicamente la validación y la plantilla")
        guard, task = tasks
        if set(guard) != {"name", "ansible.builtin.assert"}:
            raise ValueError("validación modificada")
        assertion = guard["ansible.builtin.assert"]
        if set(assertion) != {"that", "fail_msg"}:
            raise ValueError("validación modificada")
        conditions = assertion["that"]
        if not isinstance(conditions, list) or len(conditions) != 3:
            raise ValueError("condiciones de validación modificadas")
        prefix = "controller_vars_file in "
        if not isinstance(conditions[0], str) or not conditions[0].startswith(prefix):
            raise ValueError("lista de archivos no declarativa")
        allowed = yaml.safe_load(conditions[0][len(prefix) :])
        if not isinstance(allowed, list) or not allowed:
            raise ValueError("lista de archivos vacía o inválida")
        if conditions[1:] != [
            (
                "(playbook_dir ~ '/../vars/deploy-k8s') | realpath == "
                "(playbook_dir ~ '/..') | realpath ~ '/vars/deploy-k8s'"
            ),
            (
                "(playbook_dir ~ '/../vars/deploy-k8s/' ~ controller_vars_file) | realpath == "
                "(playbook_dir ~ '/../vars/deploy-k8s') | realpath ~ '/' ~ controller_vars_file"
            ),
        ]:
            raise ValueError("protección de rutas modificada")
        if set(task) != {"name", "awx.awx.job_template"}:
            raise ValueError("tarea de plantilla modificada")
        template = task["awx.awx.job_template"]
        expected = (
            "{{ lookup('ansible.builtin.file', playbook_dir ~ "
            "'/../vars/deploy-k8s/' ~ controller_vars_file) | from_yaml }}"
        )
        options = {
            f"ask_{name}_on_launch"
            for name in (
                "variables",
                "inventory",
                "limit",
                "credential",
                "tags",
                "skip_tags",
                "scm_branch",
                "job_type",
                "execution_environment",
                "labels",
                "forks",
                "verbosity",
                "diff_mode",
                "timeout",
                "instance_groups",
                "job_slice_count",
            )
        }
        if any(template.get(option) is not False for option in options):
            raise ValueError("opciones de lanzamiento no desactivadas")
        if any(
            key.startswith("ask_") and key.endswith("_on_launch") and value is not False
            for key, value in template.items()
        ):
            raise ValueError("opción de lanzamiento no permitida")
        survey = template.get("survey_spec", {}).get("spec", [])
        if not isinstance(survey, list) or any(
            not isinstance(item, dict)
            or not isinstance(item.get("variable"), str)
            or find_forbidden({item["variable"]: None})
            or item["variable"].startswith("__")
            for item in survey
        ):
            raise ValueError("variables prohibidas o inválidas en la encuesta")
        if template.get("extra_vars") != expected:
            raise ValueError("origen de extra_vars no admitido")
        directory = root / "vars/deploy-k8s"
        for name in allowed:
            if not isinstance(name, str) or not re.fullmatch(
                r"[a-zA-Z0-9_-]+\.ya?ml", name
            ):
                raise ValueError(f"archivo no permitido: {name}")
            candidate = directory / name
            if directory.resolve() != root.resolve() / "vars/deploy-k8s":
                raise ValueError("directorio de variables fuera del proyecto")
            if (
                candidate.resolve() != directory.resolve() / name
                or not candidate.is_file()
            ):
                raise ValueError(f"archivo ausente o enlace no permitido: {name}")
            keys = parse_content(candidate.read_text(encoding="utf-8"), name)
            if keys:
                raise ValueError(
                    f"{candidate}: variables de conexión: {', '.join(sorted(keys))}"
                )
    except (
        OSError,
        UnicodeError,
        yaml.YAMLError,
        ValueError,
        TypeError,
        KeyError,
    ) as exc:
        return [f"{path}: {exc}"]
    return []


def check(root: Path) -> list[str]:
    """Check YAML under vars directories and examples, failing closed on parse errors."""
    paths: set[Path] = set()
    for pattern in (
        "**/vars/**/*.yml",
        "**/vars/**/*.yaml",
        "examples/**/*.yml",
        "examples/**/*.yaml",
        "**/vars/**/*.json",
        "examples/**/*.json",
        "examples/**/*.tar.gz",
        "README.md",
        "tools/README.md",
        "**/README.md",
        "examples/**/*.md",
    ):
        paths.update(root.glob(pattern))
    for name in ("golden-path-deploy-k8s", "estrategia-credenciales-secretos"):
        guide = root.parent / "docs/ansible" / name / "index.md"
        if guide.is_file():
            paths.add(guide)
    errors = check_template(root)
    for path in sorted(paths):
        if path.is_relative_to(root / "inventories"):
            continue
        try:
            if path.suffix == ".md":
                keys = check_markdown(path)
            elif path.name.endswith(".tar.gz"):
                keys = set()
                with tarfile.open(path, "r:gz") as archive:
                    for member in archive:
                        if member.isfile() and member.name.endswith(
                            (".yml", ".yaml", ".json")
                        ):
                            member_stream = archive.extractfile(member)
                            if member_stream is not None:
                                keys.update(
                                    parse_content(
                                        member_stream.read().decode("utf-8"),
                                        member.name,
                                    )
                                )
            else:
                keys = parse_content(path.read_text(encoding="utf-8"), path.name)
            if keys:
                errors.append(
                    f"{path}: variables de conexión: {', '.join(sorted(keys))}"
                )
        except (
            OSError,
            UnicodeError,
            yaml.YAMLError,
            json.JSONDecodeError,
            tarfile.TarError,
        ) as exc:
            errors.append(f"{path}: {exc}")
    return errors


def main() -> int:
    errors = check(ROOT)
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
