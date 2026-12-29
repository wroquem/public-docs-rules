"""Exercise origin checks through the real Ansible command line."""

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ANSIBLE = shutil.which("ansible-playbook")


@pytest.mark.skipif(not ANSIBLE, reason="ansible-playbook no disponible")
@pytest.mark.parametrize("form", ["file", "json", "key_value"])
@pytest.mark.parametrize(
    "key", ["deploy_k8s_namespace", "deploy_k8s_cluster", "deploy_k8s_credentials"]
)
def test_rejects_connection_even_if_identical(
    tmp_path: Path, form: str, key: str
) -> None:
    values = {
        "deploy_k8s_namespace": "demo",
        "deploy_k8s_cluster": {"name": "dev"},
        "deploy_k8s_credentials": {
            "cluster": {"type": "bearer", "token": "private-marker"}
        },
    }
    value = values[key]
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(
        json.dumps(
            {
                "all": {
                    "children": {
                        "k8s_deploy_targets": {
                            "hosts": {
                                "target": {
                                    "ansible_connection": "local",
                                    "k8s_inventory_environment": "dev",
                                    key: value,
                                }
                            }
                        }
                    }
                }
            }
        )
    )
    data = json.dumps({key: value})
    file = tmp_path / "strategy.json"
    file.write_text(data)
    extra = {
        "file": f"@{file}",
        "json": data,
        "key_value": f"{key}={json.dumps(value)}",
    }[form]
    result = subprocess.run(
        [str(ANSIBLE), "-i", str(inventory), "playbooks/deploy-k8s.yml", "-e", extra],
        cwd=ROOT,
        env={
            **os.environ,
            "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            "ANSIBLE_NOCOLOR": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "no se permiten en extra-vars" in output
    assert "private-marker" not in output
    assert "Comprobar conectividad" not in output


@pytest.mark.skipif(not ANSIBLE, reason="ansible-playbook no disponible")
@pytest.mark.parametrize(
    "key",
    [
        "ansible_connection",
        "k8s_ops_session",
        "preflight_endpoints",
        "__deploy_k8s_result",
    ],
)
def test_rejects_internal_overrides(key: str) -> None:
    result = subprocess.run(
        [
            str(ANSIBLE),
            "-i",
            "inventories/dev/hosts.yml",
            "playbooks/deploy-k8s.yml",
            "-e",
            f"{key}={'local' if key == 'ansible_connection' else 'ignored'}",
        ],
        cwd=ROOT,
        env={
            **os.environ,
            "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            "ANSIBLE_NOCOLOR": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "no se permiten en extra-vars" in result.stdout + result.stderr
    assert "Comprobar conectividad" not in result.stdout


def test_unknown_controller_context_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ansible import context
    from ansible.errors import AnsibleError

    path = ROOT / "plugins/lookup/connection_origin.py"
    spec = importlib.util.spec_from_file_location("connection_origin", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(context, "CLIARGS", {})
    with pytest.raises(AnsibleError, match="No se puede determinar el origen"):
        module.LookupModule().run([])


@pytest.mark.skipif(not ANSIBLE, reason="ansible-playbook no disponible")
def test_limit_does_not_skip_origin_check() -> None:
    result = subprocess.run(
        [
            str(ANSIBLE),
            "-i",
            "inventories/dev/hosts.yml",
            "playbooks/deploy-k8s.yml",
            "--limit",
            "k8s-dev",
            "-e",
            "deploy_k8s_namespace=demo",
        ],
        cwd=ROOT,
        env={
            **os.environ,
            "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            "ANSIBLE_NOCOLOR": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "no se permiten en extra-vars" in result.stdout + result.stderr
    assert "Comprobar conectividad" not in result.stdout


@pytest.mark.skipif(not ANSIBLE, reason="ansible-playbook no disponible")
@pytest.mark.parametrize(
    "options",
    [
        ["--skip-tags", "always"],
        ["--start-at-task", "Deploy_k8s | Conectar al clúster"],
        ["--step"],
    ],
)
def test_origin_check_precedes_task_selection(options: list[str]) -> None:
    result = subprocess.run(
        [
            str(ANSIBLE),
            "-i",
            "inventories/dev/hosts.yml",
            "playbooks/deploy-k8s.yml",
            *options,
            "-e",
            "deploy_k8s_namespace=demo",
        ],
        cwd=ROOT,
        env={
            **os.environ,
            "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            "ANSIBLE_NOCOLOR": "1",
        },
        input="y\n" * 100,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "no se permiten en extra-vars" in result.stdout + result.stderr
    assert "Comprobar conectividad" not in result.stdout


def test_application_files_do_not_define_connection() -> None:
    import yaml

    files = list((ROOT / "vars/deploy-k8s").glob("*.yml"))
    files += list((ROOT / "examples").glob("**/vars/*.yml"))
    assert files
    forbidden = {"deploy_k8s_cluster", "deploy_k8s_namespace", "deploy_k8s_credentials"}
    for path in files:
        data = yaml.safe_load(path.read_text()) or {}
        assert forbidden.isdisjoint(data), str(path)


@pytest.mark.skipif(not ANSIBLE, reason="ansible-playbook no disponible")
def test_role_in_another_playbook_uses_configured_strategy(tmp_path: Path) -> None:
    playbook = tmp_path / "deploy.yml"
    playbook.write_text(
        "---\n- hosts: k8s_deploy_targets\n  gather_facts: false\n"
        "  roles:\n    - deploy_k8s\n"
    )
    result = subprocess.run(
        [
            str(ANSIBLE),
            "-i",
            "inventories/dev/hosts.yml",
            str(playbook),
            "--skip-tags",
            "always",
            "-e",
            "deploy_k8s_namespace=demo",
        ],
        cwd=ROOT,
        env={
            **os.environ,
            "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            "ANSIBLE_NOCOLOR": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "no se permiten en extra-vars" in result.stdout + result.stderr


@pytest.mark.skipif(not ANSIBLE, reason="ansible-playbook no disponible")
def test_role_checks_origin_before_connectivity_with_linear(tmp_path: Path) -> None:
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(
        json.dumps(
            {
                "all": {
                    "children": {
                        "k8s_deploy_targets": {
                            "hosts": {
                                "target": {
                                    "ansible_connection": "local",
                                    "k8s_inventory_environment": "dev",
                                    "deploy_k8s_namespace": "demo",
                                    "deploy_k8s_cluster": {
                                        "name": "dev",
                                        "flavor": "openshift",
                                        "api_url": "https://api.example.com:6443",
                                        "auth": "token",
                                        "credential_ref": "cluster",
                                    },
                                    "deploy_k8s_credentials": {
                                        "cluster": {
                                            "type": "bearer",
                                            "token": "example",
                                        }
                                    },
                                }
                            }
                        }
                    }
                }
            }
        )
    )
    playbook = tmp_path / "deploy.yml"
    playbook.write_text(
        "---\n- hosts: k8s_deploy_targets\n  gather_facts: false\n"
        "  strategy: linear\n  roles:\n    - deploy_k8s\n"
    )
    result = subprocess.run(
        [
            str(ANSIBLE),
            "-i",
            str(inventory),
            str(playbook),
            "-e",
            "@vars/deploy-k8s/example-aap.yml",
            "-e",
            "deploy_k8s_namespace=demo",
        ],
        cwd=ROOT,
        env={
            **os.environ,
            "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            "ANSIBLE_NOCOLOR": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "no se permiten en extra-vars" in output
    assert "Comprobar conectividad" not in output
    assert "Preparar opciones de conexión" not in output


@pytest.mark.skipif(not ANSIBLE, reason="ansible-playbook no disponible")
def test_python_interpreter_extra_var_is_allowed(tmp_path: Path) -> None:
    playbook = tmp_path / "check.yml"
    playbook.write_text(
        "---\n- hosts: localhost\n  gather_facts: false\n  tasks:\n"
        "    - ansible.builtin.debug:\n        msg: ok\n"
    )
    result = subprocess.run(
        [
            str(ANSIBLE),
            "-i",
            "localhost,",
            str(playbook),
            "-e",
            "ansible_python_interpreter=/usr/bin/python3",
        ],
        cwd=ROOT,
        env={
            **os.environ,
            "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            "ANSIBLE_NOCOLOR": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
