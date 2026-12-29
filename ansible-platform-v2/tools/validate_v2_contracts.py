"""Validate schemas, deployment examples, dispatch and repository hygiene."""

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(
    r"\b(?:SRO|ACO|MacGyver|Harbor|Artifactory|Nexus|JFrog|1Password)\b|\u00a7",
    re.IGNORECASE,
)


def load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def dispatch_tables(root: Path = ROOT) -> dict[str, Any]:
    tables: dict[str, Any] = {}
    for path in (root / "roles").glob("strategy_*/vars/main.yml"):
        data = load_yaml(path)
        if isinstance(data, dict):
            tables.update(
                {str(k): v for k, v in data.items() if str(k).endswith("_dispatch")}
            )
    return tables


def leaves(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [leaf for child in value.values() for leaf in leaves(child)]
    return [value] if isinstance(value, str) else []


def validate_example(path: Path, root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    data = load_yaml(path)
    schema = json.loads((root / "schemas/golden-path.schema.json").read_text())
    errors.extend(
        str(e.message) for e in Draft202012Validator(schema).iter_errors(data)
    )
    if errors or not isinstance(data, dict):
        return errors
    spec = data["spec"]
    family, adapter = spec["family"], spec["adapter"]
    table = dispatch_tables(root).get(f"strategy_gp_{family}_dispatch", {})
    if family == "database":
        table = table.get(spec.get("database_type"), {})
    if not isinstance(table, dict) or adapter not in table:
        return [f"invalid adapter {family}/{adapter}"]
    for name in spec["files"]:
        file = path.parent / name
        if (
            not file.resolve().is_relative_to(path.parent.resolve())
            or not file.is_file()
        ):
            errors.append(f"invalid file: {name}")
            continue
        text = file.read_text()
        if "{{" in text or "{%" in text:
            errors.append(f"Jinja forbidden: {file}")
        if family == "k8s":
            schema_path = root / "charts/k8s-app/values.schema.json"
        else:
            schema_path = root / "schemas" / family / f"{adapter}.schema.json"
        # Auxiliary files (such as OpenAPI documents) are not adapter configuration.
        if (
            file.name
            == {
                "linux": "linux.yaml",
                "windows": "windows.yaml",
                "database": "database.yaml",
                "api": "api.yaml",
                "k8s": "values.yaml",
            }[family]
        ):
            validator = Draft202012Validator(json.loads(schema_path.read_text()))
            errors.extend(
                f"{file}: {e.message}" for e in validator.iter_errors(load_yaml(file))
            )
    return errors


def validate(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for path in [
        *(root / "schemas").rglob("*.json"),
        root / "charts/k8s-app/values.schema.json",
    ]:
        try:
            Draft202012Validator.check_schema(json.loads(path.read_text()))
        except (OSError, ValueError, SchemaError) as exc:
            errors.append(f"{path}: {exc}")
    tables = dispatch_tables(root)
    for name, table in tables.items():
        if re.search(r"\b(?:php|mobile)\b", json.dumps(table), re.IGNORECASE):
            errors.append(f"{name}: forbidden dispatch")
        for role in leaves(table):
            if not (root / "roles" / role).is_dir():
                errors.append(f"{name}: missing role {role}")
    for path in (root / "examples/deployments").glob("*/deployment/golden-path.yaml"):
        text = path.read_text()
        if "{{" in text or "{%" in text:
            errors.append(f"{path}: Jinja forbidden")
        errors.extend(f"{path}: {error}" for error in validate_example(path, root))
    for path in root.rglob("*"):
        if path.is_symlink():
            errors.append(f"{path}: symlink forbidden")
        elif (
            path.is_file()
            and path.suffix.lower()
            in {
                ".md",
                ".yml",
                ".yaml",
                ".json",
            }
            and FORBIDDEN.search(path.read_text(encoding="utf-8"))
        ):
            errors.append(f"{path}: forbidden term")
    return errors


def main() -> int:
    errors = validate()
    print("\n".join(errors) if errors else "Contracts: OK")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
