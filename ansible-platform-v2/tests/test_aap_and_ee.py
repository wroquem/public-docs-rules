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
        assert "\u0068\u0061\u0072\u0062\u006f\u0072" not in text.lower()
        if "job_template" in data:
            assert data["job_template"]["ask_variables_on_launch"] is False
            assert data["job_template"]["ask_inventory_on_launch"] is True
    assert "ANSIBLE_SECRET_" in (ROOT / "aap/credential-types.yml").read_text()


def test_execution_environments() -> None:
    paths = list((ROOT / "execution-environments").glob("*/execution-environment.yml"))
    assert len(paths) == 1
    for path in paths:
        text = path.read_text()
        assert isinstance(yaml.safe_load(text), dict)
        assert "\u0068\u0061\u0072\u0062\u006f\u0072" not in text.lower()


def test_survey_includes_only_common_variables() -> None:
    template = yaml.safe_load((ROOT / "aap/job-template-platform.yml").read_text())
    questions = template["survey_spec"]["spec"]
    assert {question["variable"] for question in questions} == {
        "gp_family",
        "gp_adapter",
        "gp_project",
        "gp_ref",
        "gp_environment",
        "gp_request_id",
    }
    adapter = next(
        question for question in questions if question["variable"] == "gp_adapter"
    )
    assert adapter["required"] is False
