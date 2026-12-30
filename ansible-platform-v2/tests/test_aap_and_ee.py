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
            assert data["job_template"]["ask_inventory_on_launch"] is False
            assert data["job_template"]["inventory"] == "dev"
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
    environment = next(q for q in questions if q["variable"] == "gp_environment")
    assert environment["choices"].splitlines() == ["dev"]


def test_concurrency_configuration() -> None:
    template = yaml.safe_load((ROOT / "aap/job-template-platform.yml").read_text())[
        "job_template"
    ]
    assert template["allow_simultaneous"] is True
    assert template["job_slice_count"] == 1
    groups = yaml.safe_load((ROOT / "aap/container-group.yml").read_text())
    assert template["instance_groups"] == [
        groups["container_group"]["name"],
        groups["instance_group"]["name"],
    ]
    assert groups["container_group"]["is_container_group"] is True
    assert groups["instance_group"]["is_container_group"] is False
    for group in groups.values():
        assert group["max_concurrent_jobs"] > 0
        assert group["max_forks"] > 0
    pod = yaml.safe_load(groups["container_group"]["pod_spec_override"])
    spec = pod["spec"]
    assert spec["securityContext"]["runAsNonRoot"] is True
    assert spec["serviceAccountName"]
    container = spec["containers"][0]
    navigator = yaml.safe_load((ROOT / "ansible-navigator.yml").read_text())
    image = navigator["ansible-navigator"]["execution-environment"]["image"]
    assert image == container["image"]
    digest = image.rsplit("@sha256:", 1)[1]
    assert len(digest) == 64 and set(digest) <= set("0123456789abcdef")
    assert set(container["resources"]) == {"requests", "limits"}


def test_dev_lock_is_the_shared_lease_with_minimal_rbac() -> None:
    inventory = yaml.safe_load(
        (ROOT / "inventories/dev/group_vars/all.yml").read_text()
    )
    backend = inventory["gp_platform"]["lock_backend"]
    assert backend["type"] == "k8s_lease" and backend["ttl"] >= 3
    documents = list(yaml.safe_load_all((ROOT / "rbac/lock.yml").read_text()))
    role = next(doc for doc in documents if doc["kind"] == "Role")
    binding = next(doc for doc in documents if doc["kind"] == "RoleBinding")
    assert role["metadata"]["namespace"] == backend["namespace"]
    assert all(
        set(rule["verbs"]) == {"get", "create", "update"} for rule in role["rules"]
    )
    pod = yaml.safe_load(
        yaml.safe_load((ROOT / "aap/container-group.yml").read_text())[
            "container_group"
        ]["pod_spec_override"]
    )
    subject = binding["subjects"][0]
    assert subject["name"] == pod["spec"]["serviceAccountName"]
    assert subject["namespace"] == pod["metadata"]["namespace"]
