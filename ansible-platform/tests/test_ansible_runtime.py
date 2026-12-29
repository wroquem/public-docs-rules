"""Exercise supported Ansible behavior with deprecation warnings enabled."""

import os
import subprocess
from pathlib import Path


def test_extra_vars_are_visible_in_hostvars_without_ansible_deprecations(
    tmp_path: Path,
) -> None:
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(
        "all:\n  hosts:\n    target:\n      sample: inventory\n", encoding="utf-8"
    )
    playbook = tmp_path / "test.yml"
    playbook.write_text(
        "- hosts: target\n  gather_facts: false\n  tasks:\n"
        "    - ansible.builtin.assert:\n"
        "        that: hostvars[inventory_hostname].sample == 'override'\n",
        encoding="utf-8",
    )
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n", encoding="utf-8")
    env = os.environ | {
        "ANSIBLE_DEPRECATION_WARNINGS": "true",
        "ANSIBLE_CONFIG": str(config),
    }
    result = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            str(inventory),
            str(playbook),
            "-e",
            "sample=override",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "[DEPRECATION WARNING]" not in (result.stdout + result.stderr)
