"""Regression tests for the k8s and api preflight and the Helm chart schema."""

import json
import re
import shutil
import subprocess

import pytest
import yaml
from conftest import ROOT

# Go (RE2), used by Helm, rejects lookaround assertions.
RE2_UNSUPPORTED = re.compile(r"\(\?(?:!|=|<=|<!)")


def test_chart_schema_patterns_are_re2_compatible() -> None:
    """Helm compiles every pattern with RE2, so lookaround would break helm lint."""
    text = (ROOT / "charts/k8s-app/values.schema.json").read_text(encoding="utf-8")
    patterns = [
        value for key, value in re.findall(r'"(pattern)":\s*"((?:[^"\\]|\\.)*)"', text)
    ]
    assert patterns
    assert not [p for p in patterns if RE2_UNSUPPORTED.search(p)]


def test_chart_secret_ref_pattern_keeps_original_semantics() -> None:
    """The RE2 pattern accepts and rejects what the old lookahead pattern did."""
    schema = json.loads((ROOT / "charts/k8s-app/values.schema.json").read_text())
    pattern = re.compile(
        schema["properties"]["secretRefs"]["additionalProperties"]["pattern"]
    )
    for good in ("orders/database", "a", "a.b", "a-b_c/d.e", "a."):
        assert pattern.search(good), good
    for bad in ("/a", "a..b", "a{{b", "", ".a", "a b", "a..", "-a"):
        assert not pattern.search(bad), bad


def test_dispatcher_does_not_serialize_omit() -> None:
    """omit cannot pass through to_json, so the request must not carry it."""
    text = (ROOT / "roles/strategy_gp_dispatcher/tasks/main.yml").read_text()
    assert "default(omit" not in text


def _helm_template(*sets: str) -> subprocess.CompletedProcess[str]:
    arguments = ["helm", "template", "orders", str(ROOT / "charts/k8s-app")]
    for value in sets:
        arguments += ["--set", value]
    return subprocess.run(arguments, text=True, capture_output=True, check=False)


needs_helm = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm not installed"
)


@needs_helm
def test_chart_is_compatible_with_restricted_scc() -> None:
    """No fixed UID, no root, no privilege escalation and no capabilities."""
    result = _helm_template()
    assert result.returncode == 0, result.stderr
    manifests = [m for m in yaml.safe_load_all(result.stdout) if m]
    deployment = next(m for m in manifests if m["kind"] == "Deployment")
    pod = deployment["spec"]["template"]["spec"]
    container = pod["containers"][0]
    assert pod["securityContext"] == {
        "runAsNonRoot": True,
        "seccompProfile": {"type": "RuntimeDefault"},
    }
    assert container["securityContext"] == {
        "allowPrivilegeEscalation": False,
        "capabilities": {"drop": ["ALL"]},
    }
    assert "runAsUser" not in pod["securityContext"]
    assert "runAsUser" not in container["securityContext"]
    assert "DeploymentConfig" not in result.stdout


@needs_helm
def test_route_is_optional_and_uses_tls() -> None:
    """The Route renders only when enabled and always redirects plain HTTP."""
    kinds = [m["kind"] for m in yaml.safe_load_all(_helm_template().stdout) if m]
    assert "Route" not in kinds
    off = _helm_template("route.enabled=false")
    assert "Route" not in [m["kind"] for m in yaml.safe_load_all(off.stdout) if m]
    on = _helm_template("route.enabled=true", "route.host=orders.apps.example.com")
    assert on.returncode == 0, on.stderr
    route = next(m for m in yaml.safe_load_all(on.stdout) if m and m["kind"] == "Route")
    assert route["apiVersion"] == "route.openshift.io/v1"
    assert route["spec"]["host"] == "orders.apps.example.com"
    assert route["spec"]["to"] == {"kind": "Service", "name": "orders", "weight": 100}
    assert route["spec"]["tls"] == {
        "termination": "edge",
        "insecureEdgeTerminationPolicy": "Redirect",
    }


@needs_helm
@pytest.mark.parametrize(
    "value",
    [
        "route.termination=reencrypt",
        "route.host=-bad",
        "route.host=a..b",
        "route.extra=x",
    ],
)
def test_route_rejects_invalid_values(value: str) -> None:
    assert _helm_template("route.enabled=true", value).returncode != 0
