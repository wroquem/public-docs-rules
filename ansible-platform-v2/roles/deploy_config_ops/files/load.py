"""Validate deployment files and resolve trusted inventory targets."""

import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

import jsonschema
import yaml

p = json.load(sys.stdin)
root = Path(p["directory"]).resolve(strict=True)
base = Path(sys.argv[1]).resolve(strict=True)


def safe(relative: str) -> Path:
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
        raise ValueError("Ruta fuera de .deploy")
    return current


def read(relative: str) -> str:
    text = safe(relative).read_text(encoding="utf-8")
    if "{{" in text or "{%" in text:
        raise ValueError("Jinja no permitido")
    return text


def check_vars(value: Any) -> None:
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


def validate(value: Any, path: Path) -> None:
    schema = json.loads(path.read_text(encoding="utf-8"))
    jsonschema.validate(value, schema, format_checker=jsonschema.FormatChecker())


family = p["family"]
if family not in p["dispatch"] or not re.fullmatch(r"[a-z][a-z0-9]*", family):
    raise ValueError("Familia desconocida")
index = yaml.safe_load(read("golden-path.yaml"))
validate(index, base / "schemas/golden-path.schema.json")
if index["spec"]["family"] != family or index["metadata"]["name"] != p["project"]:
    raise ValueError("Familia o proyecto incompatible")
adapter = index["spec"].get("adapter")
if adapter != p.get("adapter"):
    raise ValueError("Adaptador incompatible con la solicitud")
if adapter is not None and not re.fullmatch(r"[a-z][a-z0-9_-]*", adapter):
    raise ValueError("Adaptador inválido")
filename = {
    "k8s": "values.yaml",
    "linux": "linux.yaml",
    "database": "database.yaml",
    "api": "api.yaml",
}[family]
config = yaml.safe_load(read(filename))
check_vars(index)
check_vars(config)
schema = base / (
    "charts/k8s-app/values.schema.json"
    if family == "k8s"
    else f"schemas/{family}/{adapter or family}.schema.json"
)
validate(config, schema)
native_config = copy.deepcopy(config)
resources: dict[str, Any] = {}
if family == "k8s":
    resources = {
        "chart": str(base / "charts/k8s-app"),
        "values_file": str(safe(filename)),
    }
elif family == "api":
    api = config["api"]
    definition = api["definition"]
    openapi = yaml.safe_load(read(definition))
    validate(openapi, base / "schemas/api/openapi.schema.json")
    resources = {"openapi": openapi}
if family == "database":
    if config["engine"] != adapter:
        raise ValueError("Motor incompatible")
    migration = config["migration"]
    if migration["tool"] == "liquibase":
        seen: set[str] = set()

        def check_changelog(relative: str) -> None:
            if relative in seen:
                raise ValueError("Inclusión cíclica de changelog")
            seen.add(relative)
            changelog = yaml.safe_load(read(relative))
            if not isinstance(changelog, dict) or not isinstance(
                changelog.get("databaseChangeLog"), list
            ):
                raise TypeError("Changelog inválido")
            for entry in changelog["databaseChangeLog"]:
                if isinstance(entry, dict) and "includeAll" in entry:
                    raise ValueError("includeAll no permitido")
                if isinstance(entry, dict) and "include" in entry:
                    include = entry["include"]
                    child = include["file"]
                    if include.get("relativeToChangelogFile", False):
                        child = str(Path(relative).parent / child)
                    check_changelog(child)

        check_changelog(migration["changelog"])
        resources["migration"] = dict(
            migration, changelog=str(safe(migration["changelog"]))
        )
    else:
        resources["migration"] = dict(
            migration,
            scripts=[str(safe(resource)) for resource in migration["scripts"]],
        )
choices = p["platform"]["targets"][family]
if adapter is not None:
    choices = choices[adapter]
ref = config["common"]["target_ref"] if family == "linux" else config.get("target_ref")
if ref is None:
    if len(choices) != 1:
        raise ValueError("Destino ambiguo")
    ref = next(iter(choices))
target = choices[ref]
if family == "linux":
    common = config["common"]
    artifact = common["artifact"]
    if not artifact["ref"].endswith("@" + artifact["digest"]):
        raise ValueError("Digest de artefacto incompatible")
    checks = {
        "allowed_deploy_paths": common["paths"]["deploy"],
        "allowed_healthcheck_urls": common["healthcheck"]["url"],
        "allowed_users": common["service"]["user"],
        "allowed_services": common["service"]["name"],
    }
    runtime = config[adapter]["runtime"]
    if adapter in ("websphere", "weblogic"):
        checks.update(
            {
                "allowed_commands": runtime["command"],
                "allowed_clusters": runtime["cluster"],
                "allowed_admin_urls": runtime["admin_url"],
            }
        )
    if any(value not in target[key] for key, value in checks.items()):
        raise ValueError("Parámetro Linux no autorizado")
    target = dict(
        target,
        deploy_path=common["paths"]["deploy"],
        authorized_secret_refs=p["platform"]["allowed_secret_refs"],
        signing_key=p["platform"]["trusted_artifact_signing_key"],
    )
    if adapter in ("websphere", "weblogic"):
        target.update(
            server_type=runtime["type"],
            command=runtime["command"],
            cluster=runtime["cluster"],
            admin_url=runtime["admin_url"],
        )
elif family == "api":
    if config["healthcheck"]["url"] not in target["allowed_healthcheck_urls"]:
        raise ValueError("Healthcheck no autorizado")
elif family == "database":
    execution = config["execution"]
    if (
        execution["command"] not in target["allowed_commands"]
        or execution["history"] not in target["allowed_histories"]
    ):
        raise ValueError("Ejecución de base de datos no autorizada")
    target = dict(target, **execution)
    choices = dict(choices, **{ref: target})
targets = dict(target)
targets.update(
    {
        "k8s_target": target,
        "api_target": target,
        "database_targets": choices,
        "linux_adapter_targets": {adapter: target},
    }
)
family_vars = {
    f"strategy_gp_{family}_config": native_config,
    f"strategy_gp_{family}_targets": targets,
}
if family != "linux":
    family_vars[f"strategy_gp_{family}_resources"] = resources
if adapter is not None:
    family_vars[f"strategy_gp_{family}_adapter"] = adapter
print(
    json.dumps(
        {
            "index": index,
            "config": native_config,
            "targets": targets,
            "family_vars": family_vars,
        }
    )
)
