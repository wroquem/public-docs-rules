"""Validate generic secret paths and inspect secret expiry without exposing secret values."""

from __future__ import annotations

import base64
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

_SEGMENT = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")


def secret_path_valid(path: Any) -> bool:
    """Return whether a path is generic: <scope>/<object> or <scope>/<environment>/<name>.

    Lowercase segments, never empty, without spaces or the characters ; + & %.
    Provider-native queries are rejected.
    """
    if not isinstance(path, str):
        return False
    segments = path.split("/")
    return 2 <= len(segments) <= 3 and all(
        _SEGMENT.fullmatch(segment) for segment in segments
    )


def central_parts(path: Any) -> dict[str, str]:
    """Translate a generic path to the container and object of the central provider.

    The next-to-last segment is the uppercase container and the last segment the
    object; a leading scope segment only classifies the path.
    """
    if not secret_path_valid(path):
        raise ValueError("Ruta de secreto inválida")
    segments = str(path).split("/")
    return {"container": segments[-2].upper(), "object": segments[-1]}


def central_query(path: Any) -> str:
    """Build the native query of the central provider from a generic path."""
    parts = central_parts(path)
    pairs = (("Safe", parts["container"]), ("Object", parts["object"]))
    return ";".join(f"{key}={value}" for key, value in pairs)


def secret_expiry(value: Any) -> dict[str, str]:
    """Return only expiry metadata; opaque or malformed values have unknown expiry."""
    raw: Any = None
    if isinstance(value, dict):
        raw = value.get("expires_at")
    elif isinstance(value, str):
        if value.startswith("-----BEGIN CERTIFICATE-----"):
            try:
                from cryptography import x509

                cert = x509.load_pem_x509_certificate(value.encode())
                date = getattr(cert, "not_valid_after_utc", None)
                if date is None:
                    date = cert.not_valid_after.replace(tzinfo=UTC)
                return {"expiry": date.isoformat()}
            except (ImportError, ValueError, TypeError):
                pass
        parts = value.split(".")
        if len(parts) == 3:
            try:
                payload = json.loads(
                    base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
                )
                raw = payload.get("exp") if isinstance(payload, dict) else None
            except (ValueError, TypeError, UnicodeError):
                pass
    try:
        if isinstance(raw, (float, int)) and not isinstance(raw, bool):
            date = datetime.fromtimestamp(raw, UTC)
        elif isinstance(raw, str):
            date = datetime.fromisoformat(raw)
            if date.tzinfo is None:
                return {"status": "expiry_unknown"}
            date = date.astimezone(UTC)
        else:
            return {"status": "expiry_unknown"}
        return {"expiry": date.isoformat()}
    except (ValueError, OverflowError, OSError):
        return {"status": "expiry_unknown"}


def secret_expiry_status(value: Any, warn_days: int = 0) -> dict[str, Any]:
    """Classify expiration relative to the current UTC time."""
    metadata: dict[str, Any] = secret_expiry(value)
    if "expiry" not in metadata:
        return {**metadata, "days_remaining": None}
    date = datetime.fromisoformat(metadata["expiry"])
    now = datetime.now(UTC)
    metadata["days_remaining"] = (date - now).days
    metadata["status"] = (
        "expired"
        if date <= now
        else (
            "expiring"
            if warn_days > 0 and date <= now + timedelta(days=warn_days)
            else "valid"
        )
    )
    return metadata


def central_extract(account: dict[str, Any], fields: list[str]) -> Any:
    """Extract requested fields from a central provider response or its JSON Content."""
    content = account.get("Content")
    if not fields:
        return content
    try:
        parsed = json.loads(content) if isinstance(content, str) else {}
    except (ValueError, TypeError):
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}
    aliases = {"username": "UserName", "access_token": "Content"}
    return {
        field: parsed.get(field, account.get(aliases.get(field, field)))
        for field in fields
    }


_CENTRAL_AUTH_TYPES = {"ldap": "LDAP", "radius": "RADIUS"}


def central_auth_type(auth_type: Any) -> str:
    """Return the login method segment of the central provider admin API.

    ldap and radius (any letter case) are sent as LDAP and RADIUS; any other
    method the manager accepts is sent unchanged.
    """
    value = str(auth_type)
    return _CENTRAL_AUTH_TYPES.get(value.lower(), value)


class FilterModule:
    """Ansible filter registration."""

    def filters(self) -> dict[str, Any]:
        return {
            "secret_path_valid": secret_path_valid,
            "central_parts": central_parts,
            "central_query": central_query,
            "secret_expiry": secret_expiry,
            "central_extract": central_extract,
            "central_auth_type": central_auth_type,
            "secret_expiry_status": secret_expiry_status,
        }
