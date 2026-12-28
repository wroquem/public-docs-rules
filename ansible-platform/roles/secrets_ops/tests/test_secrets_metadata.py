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


def test_ccp_query_validation() -> None:
    assert metadata.ccp_query_valid("Safe=team;Object=account")
    assert not metadata.ccp_query_valid("invalid")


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


def test_ccp_extract_fields_and_aliases() -> None:
    account = {"UserName": "user", "Content": '{"key": "value"}'}
    assert metadata.ccp_extract(account, ["username", "access_token", "key"]) == {
        "username": "user",
        "access_token": account["Content"],
        "key": "value",
    }
    assert metadata.ccp_extract({"Content": None}, ["key"]) == {"key": None}
    assert metadata.ccp_query_valid("Safe=team;Folder=root;Object=account")
    assert not metadata.ccp_query_valid("Safe=team;Object=a;extra=b")
