"""Validate the versioned controller launch policy."""

from pathlib import Path

import yaml


def test_controller_launch_policy() -> None:
    path = Path(__file__).resolve().parents[1] / "aap/job-template.yml"
    play = yaml.safe_load(path.read_text(encoding="utf-8"))
    template = play[0]["tasks"][1]["awx.awx.job_template"]
    assert template["ask_variables_on_launch"] is False
    for option in (
        "inventory",
        "limit",
        "credential",
        "tags",
        "skip_tags",
        "scm_branch",
        "job_type",
    ):
        assert template[f"ask_{option}_on_launch"] is False
    assert template["survey_enabled"] is True
    assert {item["variable"] for item in template["survey_spec"]["spec"]} == {
        "deploy_k8s_app_name"
    }
    assert "controller_vars_file" in template["extra_vars"]
    assert "controller_template_name" in template["name"]
    assert "controller_inventory" in template["inventory"]


def test_documented_launch_examples_match_survey() -> None:
    import json
    import re

    root = Path(__file__).resolve().parents[2]
    guide_path = root / "docs/ansible/golden-path-deploy-k8s/index.md"
    if not guide_path.exists():
        import pytest

        pytest.skip("La guía no está presente en esta copia")
    guide = guide_path.read_text(encoding="utf-8")
    examples = re.findall(
        r"Cuerpo JSON de lanzamiento para la survey:\s*```json\s*(.*?)\s*```",
        guide,
        re.DOTALL,
    )
    assert examples
    for example in examples:
        assert set(json.loads(example)["extra_vars"]) == {"deploy_k8s_app_name"}
