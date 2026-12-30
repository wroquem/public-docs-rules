"""Verify the loader and strategy agree on the family contract."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from ansible.module_utils.common.arg_spec import ArgumentSpecValidator
from conftest import ROOT
from validate_v2_contracts import dispatch_tables, load_yaml, validate_example

EXAMPLES = sorted((ROOT / "examples/deployments").glob("*/.deploy/golden-path.yaml"))


def assert_schema_fields(schema: dict, options: dict, value: dict) -> None:
    """Check every declared field, including absent optional fields, recursively."""
    for name, field in schema.get("properties", {}).items():
        assert name in options, f"Missing argument option {name}"
        option = options[name]
        if name not in schema.get("required", []):
            assert option["required"] is False, f"Optional field {name} became required"
        if name in value:
            assert value[name] is not None
        if field.get("properties"):
            assert_schema_fields(field, option["options"], value.get(name, {}))


@pytest.mark.parametrize("index", EXAMPLES, ids=lambda p: p.parents[1].name)
@pytest.mark.parametrize("use_template", [False, True], ids=["example", "template"])
def test_family_contract(index: Path, use_template: bool, tmp_path: Path) -> None:
    if use_template:
        import yaml

        template = ROOT / "vars" / f"{index.parents[1].name}.yaml"
        index_data, native_data = list(yaml.safe_load_all(template.read_text()))
        directory = tmp_path / ".deploy"
        shutil.copytree(index.parent, directory)
        index = directory / "golden-path.yaml"
        index.write_text(yaml.safe_dump(index_data))
        native_name = {
            "k8s": "values.yaml",
            "api": "api.yaml",
            "linux": "linux.yaml",
            "database": "database.yaml",
        }[index_data["spec"]["family"]]
        (directory / native_name).write_text(yaml.safe_dump(native_data))
    document = load_yaml(index)
    spec = document["spec"]
    family = spec["family"]
    assert not validate_example(index)
    payload = {
        "directory": str(index.parent),
        "family": family,
        "project": document["metadata"]["name"],
        "environment": "dev",
        "adapter": spec.get("adapter"),
        "dispatch": dispatch_tables()["strategy_gp_dispatcher_dispatch"],
        "platform": load_yaml(ROOT / "inventories/dev/group_vars/all.yml")[
            "gp_platform"
        ],
    }
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "roles/deploy_config_ops/files/load.py"),
            str(ROOT),
        ],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    output = json.loads(result.stdout)
    actual = set(output["family_vars"])
    native_name = {
        "k8s": "values.yaml",
        "linux": "linux.yaml",
        "database": "database.yaml",
        "api": "api.yaml",
    }[family]
    native = load_yaml(index.parent / native_name)
    assert output["family_vars"][f"strategy_gp_{family}_config"] == native
    schema_path = (
        ROOT / "charts/k8s-app/values.schema.json"
        if family == "k8s"
        else ROOT / f"schemas/{family}/{spec.get('adapter', family)}.schema.json"
    )
    schema = json.loads(schema_path.read_text())
    prefix = f"strategy_gp_{family}_"
    arguments = load_yaml(ROOT / f"roles/{prefix[:-1]}/meta/argument_specs.yml")[
        "argument_specs"
    ]["main"]["options"]
    assert all(option.get("required") is True for option in arguments.values())
    assert_schema_fields(schema, arguments[prefix + "config"]["options"], native)
    assert actual | {prefix + "context", prefix + "credentials"} == set(arguments)
    supplied = dict(
        output["family_vars"], **{prefix + "context": {}, prefix + "credentials": {}}
    )
    assert not ArgumentSpecValidator(arguments).validate(supplied).errors.messages
    dispatcher = load_yaml(ROOT / "roles/strategy_gp_dispatcher/tasks/main.yml")
    tasks = next(
        task["block"]
        for task in dispatcher
        if task.get("name") == "Entrada | Ejecución auditada"
    )
    family_task = next(
        task
        for task in tasks
        if task.get("ansible.builtin.include_role", {}).get("name") == prefix[:-1]
    )
    assert set(family_task["vars"]) == set(arguments)


def test_loader_rejects_mismatched_adapter() -> None:
    index = ROOT / "examples/deployments/linux-nodejs/.deploy/golden-path.yaml"
    payload = {
        "directory": str(index.parent),
        "family": "linux",
        "project": "orders",
        "environment": "dev",
        "adapter": "python",
        "dispatch": dispatch_tables()["strategy_gp_dispatcher_dispatch"],
        "platform": load_yaml(ROOT / "inventories/dev/group_vars/all.yml")[
            "gp_platform"
        ],
    }
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "roles/deploy_config_ops/files/load.py"),
            str(ROOT),
        ],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Adaptador incompatible" in result.stderr


@pytest.mark.parametrize(
    ("family", "field", "bad_value"),
    [
        ("linux-nodejs", ("common", "paths", "deploy"), "/opt/unauthorized"),
        ("linux-nodejs", ("common", "service", "user"), "root"),
        ("linux-nodejs", ("common", "healthcheck", "url"), "https://attacker.example/"),
        ("database-oracle", ("execution", "command"), "/tmp/untrusted"),
        ("api", ("healthcheck", "url"), "https://attacker.example/"),
    ],
)
def test_unauthorized_implementation_values_rejected(
    tmp_path: Path, family: str, field: tuple[str, ...], bad_value: str
) -> None:
    import shutil

    import yaml

    source = ROOT / "examples/deployments" / family / ".deploy"
    shutil.copytree(source, tmp_path / ".deploy")
    directory = tmp_path / ".deploy"
    index = load_yaml(directory / "golden-path.yaml")
    spec = index["spec"]
    name = {"linux": "linux.yaml", "database": "database.yaml", "api": "api.yaml"}[
        spec["family"]
    ]
    native_path = directory / name
    native = load_yaml(native_path)
    obj = native
    for key in field[:-1]:
        obj = obj[key]
    obj[field[-1]] = bad_value
    native_path.write_text(yaml.safe_dump(native, sort_keys=False))
    payload = {
        "directory": str(directory),
        "family": spec["family"],
        "project": index["metadata"]["name"],
        "adapter": spec.get("adapter"),
        "environment": "dev",
        "dispatch": dispatch_tables()["strategy_gp_dispatcher_dispatch"],
        "platform": load_yaml(ROOT / "inventories/dev/group_vars/all.yml")[
            "gp_platform"
        ],
    }
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "roles/deploy_config_ops/files/load.py"),
            str(ROOT),
        ],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "no autorizad" in result.stderr
