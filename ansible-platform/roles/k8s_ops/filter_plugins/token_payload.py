"""Comprueba si un payload JWT puede decodificarse y analizarse sin errores."""

from __future__ import annotations

import base64
import json
import math
import re
from typing import Any


def token_payload_valido(token: str) -> bool:
    parts = token.split(".")
    if len(parts) != 3 or not re.fullmatch(r"[A-Za-z0-9_-]+", parts[1]):
        return False
    try:
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        return isinstance(json.loads(base64.urlsafe_b64decode(payload)), dict)
    except (ValueError, UnicodeError):
        return False


def token_exp_valido(value: Any) -> bool:
    return not isinstance(value, bool) and (
        isinstance(value, int) or isinstance(value, float) and math.isfinite(value)
    )


class FilterModule:
    def filters(self) -> dict[str, Any]:
        return {
            "token_payload_valido": token_payload_valido,
            "token_exp_valido": token_exp_valido,
        }
