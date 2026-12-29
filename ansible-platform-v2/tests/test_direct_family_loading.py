"""Exercise the same loader used by the direct family strategies."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ROOT
from validate_v2_contracts import dispatch_tables, load_yaml


@pytest.mark.parametrize("family", ["k8s", "api"])
def test_direct_family_loader(family: str) -> None:
    directory = ROOT / "examples/deployments" / family / ".deploy"
    platform = load_yaml(ROOT / "inventories/dev/group_vars/all.yml")["gp_platform"]
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "roles/deploy_config_ops/files/load.py"),
            str(ROOT),
        ],
        input=json.dumps(
            {
                "directory": str(directory),
                "family": family,
                "project": "orders",
                "environment": "dev",
                "dispatch": dispatch_tables()["strategy_gp_dispatcher_dispatch"],
                "platform": platform,
            }
        ),
        text=True,
        capture_output=True,
        check=True,
    )
    output = json.loads(result.stdout)
    assert "adapter" not in output["index"]["spec"]
    if family == "k8s":
        assert Path(
            output["family_vars"]["strategy_gp_k8s_resources"]["chart"]
        ).is_dir()
        assert Path(
            output["family_vars"]["strategy_gp_k8s_resources"]["values_file"]
        ).is_file()
        assert output["targets"]["k8s_target"]["namespace"] == "orders-dev"
    else:
        assert (
            output["family_vars"]["strategy_gp_api_resources"]["openapi"]["openapi"]
            == "3.0.3"
        )
        assert output["config"]["api"]["route"] == "/orders"
        assert output["config"]["healthcheck"]["status_codes"] == [200]
