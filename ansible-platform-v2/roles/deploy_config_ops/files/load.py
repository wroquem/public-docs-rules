"""Validate deployment files and resolve trusted inventory targets."""

import json
import re
import sys
from pathlib import Path

import jsonschema
import yaml

p = json.load(sys.stdin)
root = Path(p["directory"]).resolve(strict=True)
base = Path(sys.argv[1]).resolve(strict=True)


def safe(relative):
    path = Path(relative)
    if (
        path.is_absolute()
        or not path.parts
        or any(part in ("..", ".") for part in path.parts)
    ):
        raise ValueError("Ruta no permitida")
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Enlace simbólico no permitido")
    if not current.resolve(strict=True).is_relative_to(root):
        raise ValueError("Ruta fuera de deployment")
    return current


def read(relative):
    text = safe(relative).read_text(encoding="utf-8")
    if "{{" in text or "{%" in text:
        raise ValueError("Jinja no permitido")
    return text


def check_vars(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and (
                key.startswith("ansible_")
                or key in {"remote_user", "connection", "become", "become_user"}
            ):
                raise ValueError("Variable de conexión no permitida")
            check_vars(item)
    elif isinstance(value, list):
        for item in value:
            check_vars(item)


def validate(value, path):
    schema = json.loads(path.read_text(encoding="utf-8"))
    jsonschema.validate(value, schema, format_checker=jsonschema.FormatChecker())


family = p["family"]
if family not in p["dispatch"] or not re.fullmatch(r"[a-z][a-z0-9]*", family):
    raise ValueError("Familia desconocida")
candidates = ["golden-path.yaml", f"{family}/golden-path.yaml"]
existing = [
    name for name in candidates if (root / name).exists() or (root / name).is_symlink()
]
if len(existing) != 1:
    raise ValueError("Índice ausente o ambiguo")
index = yaml.safe_load(read(existing[0]))
validate(index, base / "schemas/golden-path.schema.json")
if index["spec"]["family"] != family or index["metadata"]["name"] != p["project"]:
    raise ValueError("Familia o proyecto incompatible")
adapter = index["spec"]["adapter"]
if not re.fullmatch(r"[a-z][a-z0-9_-]*", adapter):
    raise ValueError("Adaptador inválido")
prefix = str(Path(existing[0]).parent)
files = [str(Path(prefix) / name) for name in index["spec"]["files"]]
for name in files:
    read(name)
config = yaml.safe_load(read(files[0]))
check_vars(index)
check_vars(config)
schema = base / (
    "charts/k8s-app/values.schema.json"
    if family == "k8s"
    else f"schemas/{family}/{adapter}.schema.json"
)
validate(config, schema)
if family == "database" and config.get("database_type") != index["spec"].get(
    "database_type"
):
    raise ValueError("Tipo de base de datos incompatible")
choices = p["platform"]["targets"][family][adapter]
ref = config.get("target_ref")
if ref is None:
    if len(choices) != 1:
        raise ValueError("Destino ambiguo")
    ref = next(iter(choices))
target = choices[ref]
targets = dict(target)
targets.update(
    {
        "k8s_target": target,
        "api_target": target,
        "database_targets": choices,
        "linux_adapter_targets": {adapter: target},
        "windows_adapter_targets": {adapter: target},
    }
)
print(json.dumps({"index": index, "config": config, "targets": targets}))
