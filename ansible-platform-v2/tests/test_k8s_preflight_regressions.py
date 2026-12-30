"""Regression tests for the k8s and api preflight and the Helm chart schema."""

import json
import re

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
