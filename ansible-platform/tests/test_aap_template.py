"""Validate the versioned controller launch policy."""

from pathlib import Path

import yaml


def test_controller_launch_policy() -> None:
    path = Path(__file__).resolve().parents[1] / "aap/job-template.yml"
    play = yaml.safe_load(path.read_text(encoding="utf-8"))
    template = play[0]["tasks"][0]["awx.awx.job_template"]
    assert template["ask_variables_on_launch"] is False
    assert template["survey_enabled"] is True
    assert {item["variable"] for item in template["survey_spec"]["spec"]} == {
        "deploy_k8s_app_name"
    }
    assert "vars/deploy-k8s/dev.yml" in template["extra_vars"]


def test_documented_launch_examples_match_survey() -> None:
    import json
    import re

    root = Path(__file__).resolve().parents[2]
    guide = (root / "docs/ansible/golden-path-deploy-k8s/index.md").read_text(
        encoding="utf-8"
    )
    examples = re.findall(
        r"Cuerpo JSON de la API:\s*```json\s*(.*?)\s*```", guide, re.DOTALL
    )
    assert examples
    for example in examples:
        assert set(json.loads(example)["extra_vars"]) == {"deploy_k8s_app_name"}
