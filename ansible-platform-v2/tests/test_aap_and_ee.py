"""Validate launch defaults and execution environment configuration."""

import yaml
from conftest import ROOT


def test_aap() -> None:
    paths = list((ROOT / "aap").glob("*.yml"))
    assert paths
    for path in paths:
        text = path.read_text()
        data = yaml.safe_load(text)
        assert isinstance(data, dict)
        assert "harbor" not in text.lower()
        if "job_template" in data:
            assert data["job_template"]["ask_variables_on_launch"] is False
            assert data["job_template"]["ask_inventory_on_launch"] is True
    assert "ANSIBLE_SECRET_" in (ROOT / "aap/credential-types.yml").read_text()


def test_execution_environments() -> None:
    paths = list((ROOT / "execution-environments").glob("*/execution-environment.yml"))
    assert len(paths) == 2
    for path in paths:
        text = path.read_text()
        assert isinstance(yaml.safe_load(text), dict)
        assert "harbor" not in text.lower()
