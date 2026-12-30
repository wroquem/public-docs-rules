"""Exercise all example contracts and rejection cases."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import ROOT
from jsonschema import Draft202012Validator
from validate_v2_contracts import load_yaml, validate_example

EXAMPLES = sorted((ROOT / "examples/deployments").glob("*/.deploy/golden-path.yaml"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.parents[1].name)
def test_examples(path: Path) -> None:
    assert not validate_example(path)


def test_example_count() -> None:
    assert len(EXAMPLES) == 10


@pytest.mark.parametrize(
    "change", ["unknown", "family", "adapter", "mobile", "traversal", "jinja"]
)
def test_invalid_example(tmp_path: Path, change: str) -> None:
    source = ROOT / "examples/deployments/linux-nodejs/.deploy"
    data = copy.deepcopy(load_yaml(source / "golden-path.yaml"))
    (tmp_path / "linux.yaml").write_text((source / "linux.yaml").read_text())
    if change == "unknown":
        data["spec"]["unknown"] = True
    elif change == "family":
        data["spec"]["family"] = "invalid"
    elif change == "adapter":
        data["spec"]["adapter"] = "invalid"
    elif change == "mobile":
        data["spec"]["family"] = "mobile"
    elif change == "traversal":
        data["spec"]["files"] = ["../linux.yaml"]
    else:
        data["spec"]["files"] = ["{{ secret }}"]
    path = tmp_path / "golden-path.yaml"
    path.write_text(yaml.safe_dump(data))
    assert validate_example(path)


# Estas pruebas del esquema incluyen reglas reservadas para entornos futuros.
@pytest.mark.parametrize(
    ("environment", "ref", "valid"),
    [
        ("prod", "a" * 40, True),
        ("prod", "refs/tags/v1", False),
        ("dev", "refs/tags/v1", True),
        ("staging", "A" * 40, True),
        ("dev", "main", False),
        ("prod", "a" * 39, False),
    ],
)
def test_request_refs(environment: str, ref: str, valid: bool) -> None:
    schema = json.loads((ROOT / "schemas/request.schema.json").read_text())
    request = {
        "gp_family": "linux",
        "gp_adapter": "nodejs",
        "gp_project": "orders",
        "gp_ref": ref,
        "gp_environment": environment,
        "gp_request_id": "00000000-0000-0000-0000-000000000000",
    }
    assert (not list(Draft202012Validator(schema).iter_errors(request))) == valid


@pytest.mark.parametrize("family", ["k8s", "api", "linux", "database"])
def test_adapter_presence_depends_on_family(family: str) -> None:
    schema = json.loads((ROOT / "schemas/golden-path.schema.json").read_text())
    source = next(p for p in EXAMPLES if load_yaml(p)["spec"]["family"] == family)
    data = load_yaml(source)
    validator = Draft202012Validator(schema)
    assert not list(validator.iter_errors(data))
    if family in {"k8s", "api"}:
        data["spec"]["adapter"] = "unexpected"
    else:
        del data["spec"]["adapter"]
    assert list(validator.iter_errors(data))


@pytest.mark.parametrize(("ref", "returncode"), [("refs/tags/v1", 1), ("a" * 40, 0)])
def test_future_schema_rule_for_production(ref: str, returncode: int) -> None:
    payload = {
        "request": {
            "gp_family": "k8s",
            "gp_project": "orders",
            "gp_ref": ref,
            "gp_environment": "prod",
            "gp_request_id": "00000000-0000-0000-0000-000000000000",
        },
        "platform": {
            "projects": {"orders": {"repository": "https://example.com/repo"}}
        },
    }
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "roles/deploy_config_ops/files/request.py"),
            str(ROOT / "schemas/request.schema.json"),
        ],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) == (returncode == 0)
