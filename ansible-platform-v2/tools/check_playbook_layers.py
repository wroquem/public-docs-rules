"""Validate playbook and role boundaries."""

import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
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
        # Open decision: *_adapter_* names are recognized as layer 2.
        if not (
            role.name.startswith("strategy_")
            or "_adapter_" in role.name
            or role.name.endswith("_ops")
        ):
            errors.append(f"{role}: unrecognized layer")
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


def inspect_options(options: dict[str, Any], path: Path, errors: list[str]) -> None:
    for name, option in options.items():
        if option.get("required") is not True or "default" in option:
            errors.append(f"{path}: {name} must be required and have no default")
        inspect_options(option.get("options", {}), path, errors)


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
