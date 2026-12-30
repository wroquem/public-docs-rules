"""Pruebas de las reglas de estructura de playbooks."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "tools/check_playbook_layers.py"
spec = importlib.util.spec_from_file_location("check_playbook_layers", PATH)
assert spec and spec.loader
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def test_accepts_fqcn(tmp_path: Path) -> None:
    path = tmp_path / "play.yml"
    path.write_text(
        "- hosts: all\n  roles:\n    - role: example.collection.strategy_deploy\n"
    )
    assert checker.check_playbook(path) == []


@pytest.mark.parametrize("field", sorted(checker.FORBIDDEN))
def test_rejects_forbidden_fields(tmp_path: Path, field: str) -> None:
    path = tmp_path / "play.yml"
    path.write_text(f"- hosts: all\n  {field}: []\n  roles: [strategy_deploy]\n")
    assert any(field in error for error in checker.check_playbook(path))


@pytest.mark.parametrize(
    "content",
    [
        "[]",
        "- hosts: all\n- hosts: all",
        "- roles: [other]",
        "- roles: [strategy_a, strategy_b]",
        "- hosts: all",
        "[invalid",
    ],
)
def test_rejects_invalid_playbooks(tmp_path: Path, content: str) -> None:
    path = tmp_path / "play.yml"
    path.write_text(content)
    assert checker.check_playbook(path)


@pytest.mark.parametrize(
    "content",
    [
        "- hosts: all\n  import_role:\n    name: strategy_deploy\n  roles: [strategy_deploy]\n",
        "- hosts: all\n  environment: {}\n  roles: [strategy_deploy]\n",
        "- hosts: all\n  roles:\n    - role: strategy_deploy\n      vars: {}\n",
        "- hosts: all\n  roles:\n    - role: strategy_deploy\n      when: true\n",
    ],
)
def test_rejects_extra_logic(tmp_path: Path, content: str) -> None:
    path = tmp_path / "play.yml"
    path.write_text(content)
    assert checker.check_playbook(path)


@pytest.mark.parametrize(
    ("block", "valid"),
    [
        ("- hosts: all\n  serial: 1\n  roles: [strategy_ejemplo]", True),
        ("all:\n  hosts:\n    servidor: {}", True),
        (
            "- hosts: all\n  roles: [strategy_a]\n- hosts: all\n  roles: [strategy_b]",
            False,
        ),
        (
            "- hosts: all\n  tasks: [{include_role: {name: strategy_a}}]\n  roles: [strategy_a]",
            False,
        ),
        (
            "- hosts: all\n  tasks: [{import_role: {name: strategy_a}}]\n  roles: [strategy_a]",
            False,
        ),
        ("- import_playbook: otro.yml", False),
        ("- hosts: all\n  vars: {}\n  roles: [strategy_a]", False),
        ("- hosts: all\n  roles: [otro]", False),
        ("- hosts: all\n  roles: [strategy_a, strategy_b]", False),
        *[
            (f"- hosts: all\n  {key}: []\n  roles: [strategy_a]", False)
            for key in ("pre_tasks", "post_tasks", "handlers")
        ],
    ],
)
def test_document_blocks(tmp_path: Path, block: str, valid: bool) -> None:
    path = tmp_path / "guia.md"
    path.write_text(f"```yaml\n{block}\n```\n", encoding="utf-8")
    assert (checker.check_document(path) == []) is valid
