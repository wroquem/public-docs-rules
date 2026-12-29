"""Validate the two reference documents and their schema field documentation."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import ROOT
from jsonschema import Draft202012Validator

TEMPLATES = sorted((ROOT / "vars").glob("*.yaml"))
NATIVE = {
    "k8s": "values.yaml",
    "api": "api.yaml",
    "linux": "linux.yaml",
    "database": "database.yaml",
}


def validate_template(text: str) -> list[str]:
    """Require each schema property and a structured comment immediately above it."""
    errors: list[str] = []
    documents = list(yaml.safe_load_all(text))
    nodes = list(yaml.compose_all(text))
    if len(documents) != 2 or len(nodes) != 2:
        return ["Expected exactly two YAML documents"]
    index, _native = documents
    family = index["spec"]["family"]
    adapter = index["spec"].get("adapter")
    schema_path = (
        ROOT / "charts/k8s-app/values.schema.json"
        if family == "k8s"
        else ROOT / "schemas" / family / f"{adapter or family}.schema.json"
    )
    schemas = [
        json.loads((ROOT / "schemas/golden-path.schema.json").read_text()),
        json.loads(schema_path.read_text()),
    ]
    lines = text.splitlines()

    def check(node: Any, schema: dict[str, Any], path: str) -> None:
        if not isinstance(node, yaml.MappingNode):
            errors.append(f"{path}: expected mapping")
            return
        entries = {key.value: (key, value) for key, value in node.value}
        for name, field in schema.get("properties", {}).items():
            if path == "index.spec" and name == "adapter" and family in {"k8s", "api"}:
                continue
            field_path = f"{path}.{name}"
            if name not in entries:
                errors.append(f"{field_path}: missing attribute")
                continue
            key, value = entries[name]
            number = key.start_mark.line
            preceding: list[str] = []
            cursor = number - 1
            while (
                cursor >= 0
                and lines[cursor].lstrip().startswith("#")
                and len(lines[cursor]) - len(lines[cursor].lstrip())
                == key.start_mark.column
            ):
                preceding.insert(0, lines[cursor])
                cursor -= 1
            required = name in schema.get("required", []) or (
                path == "index.spec" and name == "adapter"
            )
            status = "obligatorio" if required else "opcional"
            if not any(
                re.search(rf"# Tipo: \S+; {status}; propósito: \S", line)
                for line in preceding
            ) or not any(re.search(r"# Formato: \S", line) for line in preceding):
                errors.append(f"{field_path}: missing documentation")
            if field.get("properties"):
                check(value, field, field_path)

    for label, data, node, schema in zip(
        ("index", "native"), documents, nodes, schemas, strict=True
    ):
        errors.extend(
            f"{label}: {error.message}"
            for error in Draft202012Validator(schema).iter_errors(data)
        )
        check(node, schema, label)
    return errors


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.stem)
def test_reference_template(path: Path) -> None:
    assert not validate_template(path.read_text())
    index, _ = list(yaml.safe_load_all(path.read_text()))
    expected = index["spec"]["family"] + (
        "-" + index["spec"]["adapter"] if "adapter" in index["spec"] else ""
    )
    assert path.stem == expected


def test_template_count() -> None:
    assert len(TEMPLATES) == 10


@pytest.mark.parametrize(
    "change",
    ["missing_optional", "missing_comment", "missing_nested", "extra_document"],
)
def test_template_rejects_missing_fields_or_documentation(change: str) -> None:
    text = (ROOT / "vars/linux-nodejs.yaml").read_text()
    if change == "missing_optional":
        text = text.replace("  env: {NODE_ENV: production}\n", "")
    elif change == "missing_comment":
        text = text.replace("  # Formato: Objeto con los campos indicados.\n", "", 1)
    elif change == "missing_nested":
        text = re.sub(r"      entrypoint: .*\n", "", text)
        if "entrypoint:" in text:
            text = re.sub(r"    entrypoint: .*\n", "", text)
    else:
        text += "---\n{}\n"
    assert validate_template(text)


def test_reference_templates_are_not_loaded_by_ansible() -> None:
    """Keep project references out of the Ansible variable loading paths."""
    import configparser

    config = configparser.ConfigParser()
    config.read(ROOT / "ansible.cfg")
    for section in config.sections():
        for key, value in config.items(section):
            if "vars" in key:
                assert not re.search(r"(^|[/: ])vars(?:/|$)", value)
    for directory in ("playbooks", "roles", "inventories", "execution-environments"):
        for path in (ROOT / directory).rglob("*"):
            if not path.is_file() or path.suffix not in {".yml", ".yaml"}:
                continue
            text = path.read_text()
            assert not re.search(
                r"(?:ansible-platform-v2/vars|(?:\.\./)+vars/)", text
            ), path
            assert not re.search(r"(?:include_vars|vars_files):", text), path
