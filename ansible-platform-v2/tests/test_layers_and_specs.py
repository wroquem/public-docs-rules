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
    assert len(errors) == 3
    assert all(
        name in " ".join(errors)
        for name in ("missing_required", "has_default", "child")
    )


def test_sensitive_names_require_no_log() -> None:
    for name in ("token", "secret", "kubeconfig"):
        errors: list[str] = []
        inspect_tasks(
            [{"debug": {"msg": "{{ " + name + " }}"}}], Path("tasks.yml"), errors, False
        )
        assert errors
