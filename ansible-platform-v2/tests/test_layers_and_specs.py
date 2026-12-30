"""Check layers and demonstrate sensitive task enforcement."""

from pathlib import Path

from check_connection_vars import validate as connections
from check_playbook_layers import inspect_tasks, validate
from conftest import ROOT


def test_checkers() -> None:
    assert not validate()
    assert not connections()


def test_all_roles_have_specs() -> None:
    for role in (ROOT / "roles").iterdir():
        if role.is_dir():
            assert (role / "meta/argument_specs.yml").is_file()
            assert (role / "README.md").is_file()


def test_rescue_and_secret_detection() -> None:
    errors: list[str] = []
    inspect_tasks(
        [{"block": [], "rescue": []}, {"debug": {"msg": "{{ gp_credentials }}"}}],
        Path("tasks.yml"),
        errors,
        True,
    )
    assert len(errors) == 2
    errors.clear()
    inspect_tasks(
        [{"debug": {"msg": "{{ gp_credentials }}"}, "no_log": True}],
        Path("tasks.yml"),
        errors,
        True,
    )
    assert not errors


def test_argument_spec_options_are_required_without_defaults() -> None:
    from check_playbook_layers import inspect_options

    errors: list[str] = []
    inspect_options(
        {
            "valid": {"required": True},
            "missing_required": {"type": "str"},
            "has_default": {"required": True, "default": "value"},
            "nested": {"required": True, "options": {"child": {"required": False}}},
        },
        Path("spec.yml"),
        errors,
    )
    assert len(errors) == 2
    assert all(name in " ".join(errors) for name in ("missing_required", "has_default"))


def test_sensitive_names_require_no_log() -> None:
    for name in ("token", "secret", "kubeconfig"):
        errors: list[str] = []
        inspect_tasks(
            [{"debug": {"msg": "{{ " + name + " }}"}}], Path("tasks.yml"), errors, False
        )
        assert errors


def test_role_vars_are_closed_dispatches(tmp_path: Path) -> None:
    from check_playbook_layers import inspect_role_vars

    roles = tmp_path / "roles"
    (roles / "linux_adapter_python").mkdir(parents=True)
    errors: list[str] = []
    inspect_role_vars(
        {"strategy_gp_linux_dispatch": {"python": "linux_adapter_python"}},
        "strategy_gp_linux",
        roles,
        tmp_path,
        errors,
    )
    assert not errors
    for value in (
        {"url": "https://example.com"},
        {"python": "https://example.com"},
        {"python": "linux_adapter_python", "timeout": 30},
    ):
        errors = []
        inspect_role_vars(
            {"strategy_gp_linux_dispatch": value},
            "strategy_gp_linux",
            roles,
            tmp_path,
            errors,
        )
        assert errors
    errors = []
    inspect_role_vars({"timeout": 30}, "strategy_gp_linux", roles, tmp_path, errors)
    assert errors


def test_adapter_families_are_restricted(tmp_path: Path) -> None:
    for name in ("playbooks", "roles"):
        (tmp_path / name).mkdir()
    for name in (
        "k8s_adapter_helm",
        "api_adapter_gateway",
        "windows_adapter_iis",
        "linux_adapter_python",
    ):
        (tmp_path / "roles" / name).mkdir()
    errors = validate(tmp_path)
    assert any("k8s_adapter_helm" in e and "multitechnology" in e for e in errors)
    assert any("api_adapter_gateway" in e and "multitechnology" in e for e in errors)
    assert not any(
        "linux_adapter_python" in e and "multitechnology" in e for e in errors
    )


def test_interface_requires_dispatcher(tmp_path: Path) -> None:
    (tmp_path / "playbooks").mkdir()
    (tmp_path / "roles").mkdir()
    playbook = tmp_path / "playbooks/golden-path.yml"
    playbook.write_text("- hosts: all\n  roles: [strategy_gp_dispatcher]\n")
    assert not validate(tmp_path)
    playbook.write_text("- hosts: all\n  roles: [strategy_gp_linux]\n")
    assert any(
        "expected strategy_gp_dispatcher" in error for error in validate(tmp_path)
    )


def test_adapter_names_require_family_and_technology(tmp_path: Path) -> None:
    roles = tmp_path / "roles"
    roles.mkdir()
    (tmp_path / "playbooks").mkdir()
    for name in (
        "linux_adapter_",
        "database_adapter_Foo",
        "linux_adapter_x__y",
        "linux_adapter_python",
    ):
        (roles / name).mkdir()
    errors = validate(tmp_path)
    for name in ("linux_adapter_", "database_adapter_Foo", "linux_adapter_x__y"):
        assert any(name in error and "invalid adapter" in error for error in errors)
    assert not any(
        "linux_adapter_python" in error and "invalid adapter" in error
        for error in errors
    )
