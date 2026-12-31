"""Pruebas del control de política y del aprovisionamiento."""

from pathlib import Path
from unittest.mock import Mock

import check_ee_policy
import provision_ee
import pytest


def test_repository_policy() -> None:
    assert not check_ee_policy.validate_policy()


def test_direct_commands_are_rejected(tmp_path: Path) -> None:
    for command in (
        "ansible-navigator run playbook.yml",
        "ansible-navigator exec -- ansible-playbook x.yml",
        "ansible-playbook x.yml",
    ):
        assert check_ee_policy.DIRECT.search(command)
    assert not check_ee_policy.DIRECT.search(
        "python tools/verify_ee_signature.py --key /key --run playbook.yml"
    )


def test_provision_verifies_before_applying(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "aap").mkdir()
    (tmp_path / "aap/container-group.yml").write_text(
        "container_group:\n  name: group\n  pod_spec_override: |\n    spec:\n      containers:\n      - image: image@sha256:"
        + "a" * 64
        + "\n"
    )
    events: list[str] = []
    monkeypatch.setattr(
        provision_ee, "validate", lambda root: "image@sha256:" + "a" * 64
    )
    monkeypatch.setattr(
        provision_ee, "verify", lambda reference, key: events.append("verify")
    )
    monkeypatch.setattr(
        provision_ee,
        "apply",
        lambda url, token, collection, payload: events.append(collection),
    )
    provision_ee.provision(
        tmp_path, tmp_path / "key", "https://controller.example.com", "token", "ee", 1
    )
    assert events == ["verify", "execution_environments", "instance_groups"]


def test_rejected_signature_never_applies(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        provision_ee, "validate", lambda root: "image@sha256:" + "a" * 64
    )

    def reject(reference: str, key: Path) -> None:
        raise RuntimeError("firma inválida")

    monkeypatch.setattr(provision_ee, "verify", reject)
    apply = Mock()
    monkeypatch.setattr(provision_ee, "apply", apply)
    with pytest.raises(RuntimeError):
        provision_ee.provision(
            tmp_path,
            tmp_path / "key",
            "https://controller.example.com",
            "token",
            "ee",
            1,
        )
    apply.assert_not_called()


def test_control_detects_documentation_and_configuration_drift(tmp_path: Path) -> None:
    import shutil

    root = tmp_path / "platform"
    (root / "aap").mkdir(parents=True)
    (root / "tools").mkdir()
    for name in (
        "ansible-navigator.yml",
        "aap/container-group.yml",
        "tools/verify_ee_signature.py",
    ):
        shutil.copy(check_ee_policy.ROOT / name, root / name)
    guide = root / "guide.md"
    guide.write_text("```bash\nansible-playbook playbooks/golden-path.yml\n```\n")
    assert any(
        "ejecución directa" in error
        for error in check_ee_policy.validate_policy(root, tmp_path)
    )
    guide.write_text(
        "python tools/verify_ee_signature.py --key /key --run playbook.yml\n"
    )
    assert not check_ee_policy.validate_policy(root, tmp_path)
    group = root / "aap/container-group.yml"
    group.write_text(group.read_text().replace("sha256:" + "0" * 64, "latest"))
    assert any(
        "Imagen de EE inválida" in error
        for error in check_ee_policy.validate_policy(root, tmp_path)
    )
    verifier = root / "tools/verify_ee_signature.py"
    verifier.write_text(
        verifier.read_text().replace(
            '"--key", type=Path, required=True', '"--key", type=Path'
        )
    )
    assert any(
        "--key" in error for error in check_ee_policy.validate_policy(root, tmp_path)
    )
