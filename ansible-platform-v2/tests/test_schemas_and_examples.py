"""Exercise all example contracts and rejection cases."""

import copy
import json
from pathlib import Path

import pytest
import yaml
from conftest import ROOT
from jsonschema import Draft202012Validator
from validate_v2_contracts import load_yaml, validate_example

EXAMPLES = sorted((ROOT / "examples/deployments").glob("*/deployment/golden-path.yaml"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.parents[1].name)
def test_examples(path: Path) -> None:
    assert not validate_example(path)


def test_example_count() -> None:
    assert len(EXAMPLES) == 12


@pytest.mark.parametrize(
    "change", ["unknown", "family", "adapter", "mobile", "traversal", "jinja"]
)
def test_invalid_example(tmp_path: Path, change: str) -> None:
    source = ROOT / "examples/deployments/linux-nodejs/deployment"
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


def test_branch_rejected_in_production() -> None:
    schema = json.loads((ROOT / "schemas/request.schema.json").read_text())
    request = {
        "gp_family": "linux",
        "gp_project": "orders",
        "gp_ref": "main",
        "gp_environment": "prod",
        "gp_request_id": "00000000-0000-0000-0000-000000000000",
    }
    assert list(Draft202012Validator(schema).iter_errors(request))
    request["gp_ref"] = "a" * 40
    assert not list(Draft202012Validator(schema).iter_errors(request))
