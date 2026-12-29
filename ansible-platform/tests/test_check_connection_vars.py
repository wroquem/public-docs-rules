"""Tests for the repository connection-variable check."""

import importlib.util
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "tools/check_connection_vars.py"
spec = importlib.util.spec_from_file_location("check_connection_vars", MODULE)
assert spec and spec.loader
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def test_detects_nested_and_multidocument_keys(tmp_path: Path) -> None:
    path = tmp_path / "examples/render/vars/case.yml"
    path.parent.mkdir(parents=True)
    path.write_text("app: demo\n---\nnested:\n  - deploy_k8s_cluster: {}\n")
    assert "deploy_k8s_cluster" in checker.check(tmp_path)[0]


def test_inventory_excluded_and_application_allowed(tmp_path: Path) -> None:
    inventory = tmp_path / "inventories/dev/group_vars/target.yml"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("deploy_k8s_namespace: demo\n")
    variables = tmp_path / "vars/app.yml"
    variables.parent.mkdir()
    variables.write_text("deploy_k8s_app_name: demo\n")
    assert checker.check(tmp_path) == []


def test_invalid_yaml_fails(tmp_path: Path) -> None:
    path = tmp_path / "vars/bad.yaml"
    path.parent.mkdir()
    path.write_text("broken: [\n")
    assert checker.check(tmp_path)


def test_repository_smoke() -> None:
    assert checker.check(checker.ROOT) == []
