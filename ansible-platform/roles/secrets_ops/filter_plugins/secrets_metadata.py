"""Validate CCP queries and inspect secret expiry without exposing secret values."""

from __future__ import annotations

import base64
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

_QUERY = re.compile(r"^Safe=[^\s;+&%]+;(?:Folder=[^\s;+&%]+;)?Object=[^\s;+&%]+$")


def ccp_query_valid(query: Any) -> bool:
    """Return whether a CCP account query has the permitted exact format."""
    return isinstance(query, str) and _QUERY.fullmatch(query) is not None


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


def ccp_extract(account: dict[str, Any], fields: list[str]) -> Any:
    """Extract requested fields from CCP response or a JSON Content object."""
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


class FilterModule:
    """Ansible filter registration."""

    def filters(self) -> dict[str, Any]:
        return {
            "ccp_query_valid": ccp_query_valid,
            "secret_expiry": secret_expiry,
            "ccp_extract": ccp_extract,
            "secret_expiry_status": secret_expiry_status,
        }
