"""Comprueba si un payload JWT puede decodificarse y analizarse sin errores."""
import base64
import json
import math
import re


def token_payload_valido(token):
    parts = token.split('.')
    if len(parts) != 3 or not re.fullmatch(r'[A-Za-z0-9_-]+', parts[1]):
        return False
    try:
        payload = parts[1] + '=' * (-len(parts[1]) % 4)
        return isinstance(json.loads(base64.urlsafe_b64decode(payload)), dict)
    except (ValueError, UnicodeError):
        return False


def token_exp_valido(value):
    return not isinstance(value, bool) and (isinstance(value, int) or
                                            isinstance(value, float) and math.isfinite(value))


class FilterModule:
    def filters(self):
        return {'token_payload_valido': token_payload_valido, 'token_exp_valido': token_exp_valido}
