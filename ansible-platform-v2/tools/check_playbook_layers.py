"""Validate playbook and role boundaries."""

import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
# Explicit allowlist: add only immutable, role-internal constants here.
ROLE_CONSTANTS: dict[str, frozenset[str]] = {
    "lock_ops": frozenset({"lock_ops_wait_timeout", "lock_ops_retry_interval"}),
}
ADAPTER_FAMILIES = frozenset({"linux", "database"})
DISPATCH_ROLES = {
    "strategy_gp_dispatcher": "strategy_gp_",
    **{f"strategy_gp_{family}": f"{family}_adapter_" for family in ADAPTER_FAMILIES},
}
ADAPTER_NAME = re.compile(r"(?:linux|database)_adapter_[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
SECRET = re.compile(r"gp_credentials|token|secret|password|kubeconfig", re.IGNORECASE)


def validate(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    roles = root / "roles"
    for path in (root / "playbooks").glob("*.yml"):
        data = yaml.safe_load(path.read_text())
        if (
            not isinstance(data, list)
            or len(data) != 1
            or not isinstance(data[0], dict)
        ):
            errors.append(f"{path}: expected one play")
            continue
        play = data[0]
        role_list = play.get("roles", [])
        if path.name == "golden-path.yml" and role_list != ["strategy_gp_dispatcher"]:
            errors.append(f"{path}: expected strategy_gp_dispatcher")
        if set(play) - {"name", "hosts", "gather_facts", "roles"}:
            errors.append(f"{path}: play contains extra directives")
        if (
            not isinstance(role_list, list)
            or len(role_list) != 1
            or not isinstance(role_list[0], str)
            or not role_list[0].startswith("strategy_")
        ):
            errors.append(f"{path}: expected one strategy role")
    for role in sorted(p for p in roles.iterdir() if p.is_dir()):
        if not (
            role.name.startswith("strategy_")
            or "_adapter_" in role.name
            or role.name.endswith("_ops")
        ):
            errors.append(f"{role}: unrecognized layer")
        if "_adapter_" in role.name and not ADAPTER_NAME.fullmatch(role.name):
            errors.append(f"{role}: invalid adapter name or multitechnology family")
        for path in (role / "vars").rglob("*.yml"):
            inspect_role_vars(
                yaml.safe_load(path.read_text()), role.name, roles, path, errors
            )
        for path in (role / "vars").rglob("*.yaml"):
            inspect_role_vars(
                yaml.safe_load(path.read_text()), role.name, roles, path, errors
            )
        for required in ("README.md", "meta/argument_specs.yml"):
            if not (role / required).is_file():
                errors.append(f"{role}: missing {required}")
        spec = role / "meta/argument_specs.yml"
        if spec.is_file():
            data = yaml.safe_load(spec.read_text())
            for entry in (data or {}).get("argument_specs", {}).values():
                inspect_options(entry.get("options", {}), spec, errors)
        defaults = role / "defaults/main.yml"
        if defaults.exists() and yaml.safe_load(defaults.read_text()):
            errors.append(f"{defaults}: operational defaults forbidden")
        for path in (role / "tasks").rglob("*.yml"):
            data = yaml.safe_load(path.read_text())
            inspect_tasks(data, path, errors, role.name.endswith("_ops"))
    return errors


def inspect_role_vars(
    data: Any, role: str, roles: Path, path: Path, errors: list[str]
) -> None:
    if not isinstance(data, dict):
        errors.append(f"{path}: vars must be a mapping")
        return
    for name, value in data.items():
        if name in ROLE_CONSTANTS.get(role, frozenset()):
            if type(value) is not int or value <= 0:
                errors.append(f"{path}: invalid positive integer constant {name}")
            continue
        prefix = DISPATCH_ROLES.get(role)
        if name != f"{role}_dispatch" or prefix is None:
            errors.append(f"{path}: undeclared role variable {name}")
            continue

        def check_table(table: Any, depth: int, prefix: str = prefix) -> bool:
            if not isinstance(table, dict) or not table:
                return False
            for key, target in table.items():
                if not isinstance(key, str) or not re.fullmatch(
                    r"[a-z][a-z0-9_]*", key
                ):
                    return False
                if isinstance(target, dict):
                    if (
                        role != "strategy_gp_database"
                        or depth != 0
                        or not check_table(target, depth + 1)
                    ):
                        return False
                elif (
                    not isinstance(target, str)
                    or not target.startswith(prefix)
                    or not (roles / target).is_dir()
                    or target != (prefix + key)
                ):
                    return False
            return True

        if not check_table(value, 0):
            errors.append(f"{path}: invalid closed role dispatch {name}")


def inspect_options(
    options: dict[str, Any], path: Path, errors: list[str], nested: bool = False
) -> None:
    for name, option in options.items():
        if (
            (
                not nested
                and option.get("required") is not True
                and not (
                    path.parent.parent.name == "strategy_gp_dispatcher"
                    and name == "gp_adapter"
                )
            )
            or (nested and not isinstance(option.get("required"), bool))
            or "default" in option
        ):
            errors.append(f"{path}: {name} must be required and have no default")
        inspect_options(option.get("options", {}), path, errors, nested=True)


def inspect_tasks(
    data: Any, path: Path, errors: list[str], ops: bool, inherited: bool = False
) -> None:
    if not isinstance(data, list):
        errors.append(f"{path}: expected task list")
        return
    for task in data:
        if not isinstance(task, dict):
            errors.append(f"{path}: invalid task")
            continue
        if ops and "rescue" in task:
            errors.append(f"{path}: rescue forbidden in ops")
        protected = inherited or task.get("no_log") is True
        own = {k: v for k, v in task.items() if k not in {"block", "rescue", "always"}}
        if SECRET.search(str(own)) and not protected:
            errors.append(f"{path}: secret reference without no_log")
        for key in ("block", "rescue", "always"):
            if key in task:
                inspect_tasks(task[key], path, errors, ops, protected)


def main() -> int:
    errors = validate()
    print("\n".join(errors) if errors else "Playbook layers: OK")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
