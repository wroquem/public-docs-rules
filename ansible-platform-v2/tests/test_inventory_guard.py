"""Exercise the inventory guard before any remote connection."""

import os
import subprocess
from pathlib import Path

import pytest
from conftest import ROOT


@pytest.mark.parametrize("environment", ["dev", "staging", "prod", "other"])
def test_guard_rejects_non_dev_even_when_inventory_matches(
    tmp_path: Path, environment: str
) -> None:
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(
        "all:\n  hosts:\n    target:\n      ansible_host: 192.0.2.1\n"
        f"  vars:\n    gp_environment: {environment}\n"
        f"    gp_platform:\n      inventory_environment: {environment}\n"
    )
    playbook = tmp_path / "guard.yml"
    playbook.write_text(
        "- hosts: all\n  gather_facts: false\n  tasks:\n"
        "    - ansible.builtin.include_role:\n        name: inventory_guard_ops\n"
        "        rolespec_validate: false\n"
    )
    env = os.environ.copy()
    env["ANSIBLE_ROLES_PATH"] = str(ROOT / "roles")
    env["ANSIBLE_LOCAL_TEMP"] = str(tmp_path / "ansible-tmp")
    result = subprocess.run(
        ["ansible-playbook", "-i", str(inventory), str(playbook)],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) == (environment == "dev"), (
        result.stdout + result.stderr
    )
    assert "UNREACHABLE" not in result.stdout
    if environment != "dev":
        assert "Validar que el inventario contiene destinos" in result.stdout
        assert "Assertion failed" in result.stdout


def test_only_dev_inventory_is_present() -> None:
    assert {p.name for p in (ROOT / "inventories").iterdir()} == {"dev"}
