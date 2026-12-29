"""Exercise secret metadata without displaying the secret."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "secrets_metadata", Path(__file__).parents[1] / "filter_plugins/secrets_metadata.py"
)
assert spec and spec.loader
metadata = importlib.util.module_from_spec(spec)
spec.loader.exec_module(metadata)


def test_expiry_and_unknown() -> None:
    assert (
        metadata.secret_expiry_status({"expires_at": "2000-01-01T00:00:00Z"})["status"]
        == "expired"
    )
    assert metadata.secret_expiry_status("opaque") == {
        "status": "expiry_unknown",
        "days_remaining": None,
    }


def test_secret_path_validation() -> None:
    assert metadata.secret_path_valid("team/account")
    assert not metadata.secret_path_valid("invalid")


def test_expiry_boundaries_and_jwt(monkeypatch) -> None:
    import base64
    import json
    from datetime import UTC, datetime, timedelta

    now = datetime(2030, 1, 1, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(metadata, "datetime", FrozenDateTime)
    for delta, expected, days in [
        (-1, "expired", -1),
        (0, "expired", 0),
        (1, "expiring", 1),
        (2, "valid", 2),
    ]:
        result = metadata.secret_expiry_status(
            {"expires_at": (now + timedelta(days=delta)).isoformat()}, 1
        )
        assert (result["status"], result["days_remaining"]) == (expected, days)
    payload = (
        base64.urlsafe_b64encode(
            json.dumps({"exp": (now + timedelta(days=2)).timestamp()}).encode()
        )
        .decode()
        .rstrip("=")
    )
    assert metadata.secret_expiry_status(f"x.{payload}.x")["status"] == "valid"
    assert (
        metadata.secret_expiry_status({"expires_at": "2030-01-01T00:00:00"})["status"]
        == "expiry_unknown"
    )


def test_central_extract_fields_and_aliases() -> None:
    account = {"UserName": "user", "Content": '{"key": "value"}'}
    assert metadata.central_extract(account, ["username", "access_token", "key"]) == {
        "username": "user",
        "access_token": account["Content"],
        "key": "value",
    }
    assert metadata.central_extract({"Content": None}, ["key"]) == {"key": None}
    assert metadata.secret_path_valid("cluster/ocp-dev/account")
    assert not metadata.secret_path_valid("team/object/extra/more")


def test_central_translation_is_deterministic() -> None:
    assert metadata.central_parts("cluster/ocp-dev/sa-deploy-app-demo") == {
        "container": "OCP-DEV",
        "object": "sa-deploy-app-demo",
    }
    assert metadata.central_parts("artifacts/repo-user") == {
        "container": "ARTIFACTS",
        "object": "repo-user",
    }
    native = metadata.central_query("cluster/ocp-dev/sa-deploy-app-demo")
    assert dict(pair.split("=", 1) for pair in native.split(";")) == {
        "Safe": "OCP-DEV",
        "Object": "sa-deploy-app-demo",
    }


def test_generic_path_rules() -> None:
    for invalid in [
        "single",
        "Upper/case",
        "has space/object",
        "team/obj+ect",
        "team/obj&ect",
        "team/obj%ect",
        "team//object",
        "/team/object",
        "team/object/",
        "a/b/c/d",
        "team/../object",
        None,
        42,
    ]:
        assert not metadata.secret_path_valid(invalid), invalid
    native = metadata.central_query("team/account")
    assert not metadata.secret_path_valid(native)
    assert not metadata.secret_path_valid("team/obj;ect")


def test_central_parts_rejects_native_syntax() -> None:
    native = metadata.central_query("team/account")
    for invalid in (native, "invalid"):
        try:
            metadata.central_parts(invalid)
        except ValueError:
            continue
        raise AssertionError(invalid)


def test_central_auth_type_normalizes_ldap_and_radius() -> None:
    assert metadata.central_auth_type("ldap") == "LDAP"
    assert metadata.central_auth_type("radius") == "RADIUS"
    assert metadata.central_auth_type("LDAP") == "LDAP"
    assert metadata.central_auth_type("Radius") == "RADIUS"
    assert metadata.central_auth_type("RADIUS") == "RADIUS"


def test_central_auth_type_keeps_other_methods() -> None:
    assert metadata.central_auth_type("Windows") == "Windows"
    assert metadata.central_auth_type("saml") == "saml"


def test_central_auth_type_is_registered_as_filter() -> None:
    filters = metadata.FilterModule().filters()
    assert filters["central_auth_type"]("radius") == "RADIUS"


def test_write_and_rotate_use_the_same_normalization() -> None:
    root = Path(__file__).parents[1] / "tasks/backends"
    for name in ("write_central_provider.yml", "rotate_central_provider.yml"):
        text = (root / name).read_text()
        assert "__admin.auth_type | central_auth_type" in text
        assert "{'ldap': 'LDAP'}" not in text
