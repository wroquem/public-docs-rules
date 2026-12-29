"""Resolve input credentials through a configurable secrets adapter."""

from __future__ import annotations

DOCUMENTATION = r"""
name: secret
short_description: Resolve credentials from a secret store
description:
  - Read a field from a central credential provider, a KV v2 compatible secret
    manager or an environment variable.
  - Terms are generic paths (C(<scope>/<object>) or C(<scope>/<environment>/<name>));
    each adapter translates the path to its native syntax.
options:
  _terms:
    description: Generic secret path, or the variable name for the C(env) backend.
    required: true
  backend:
    description: Secret store adapter.
    type: str
  field:
    description: Field to select.
    type: str
  url:
    description: Central credential provider URL.
    type: str
  reason:
    description: Reason for the access request to the central provider.
    type: str
  app_id:
    description: Application identity presented to the central provider.
    type: str
  client_cert:
    description: Client certificate path.
    type: str
  client_key:
    description: Client key path.
    type: str
  ca_cert:
    description: CA certificate path.
    type: str
  verify_ssl:
    description: Verify TLS certificates.
    type: str
  timeout:
    description: Request timeout in seconds.
    type: str
  addr:
    description: KV v2 server URL.
    type: str
  token:
    description: KV v2 authentication token.
    type: str
  namespace:
    description: KV v2 namespace.
    type: str
  mount:
    description: KV v2 mount.
    type: str
"""

import json
import os
import re
import ssl
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from ansible.errors import AnsibleLookupError
from ansible.plugins.lookup import LookupBase

try:
    from ansible.module_utils.secrets import register_secret
except ImportError:
    register_secret = None

AdapterFn = Callable[[str, dict[str, Any]], str]
ADAPTERS: dict[str, AdapterFn] = {}


def register_adapter(name: str, handler: AdapterFn) -> None:
    """Register a secret adapter."""
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or not callable(handler):
        raise ValueError("Invalid adapter registration")
    ADAPTERS[name] = handler


def option(kwargs: dict[str, Any], name: str, env: str, default: str = "") -> str:
    """Return a keyword option or its environment fallback."""
    return str(kwargs.get(name) or os.environ.get(env) or default)


def context(ca: str, verify: str, cert: str = "", key: str = "") -> ssl.SSLContext:
    """Build a TLS context without exposing configuration errors."""
    if verify.lower() not in ("true", "false", "1", "0", "yes", "no"):
        raise AnsibleLookupError("La opción de verificación TLS debe ser true o false")
    try:
        ctx = ssl.create_default_context(cafile=ca or None)
        if verify.lower() in ("false", "0", "no"):
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        if cert:
            ctx.load_cert_chain(cert, key or None)
        elif key:
            raise AnsibleLookupError("Se requiere certificado para la clave mTLS")
        return ctx
    except (OSError, ValueError, ssl.SSLError) as exc:
        raise AnsibleLookupError("No se pudo configurar TLS") from exc


def request(
    url: str, headers: dict[str, str], ctx: ssl.SSLContext, timeout: str
) -> dict[str, Any]:
    """Fetch a JSON object, reporting only safe error metadata."""
    try:
        seconds = float(timeout)
        if seconds <= 0:
            raise ValueError
        with urlopen(
            Request(url, headers=headers), context=ctx, timeout=seconds
        ) as response:
            result = json.load(response)
        if not isinstance(result, dict):
            raise TypeError
        return result
    except HTTPError as exc:
        raise AnsibleLookupError(f"Error HTTP {exc.code}") from None
    except (
        URLError,
        TimeoutError,
        OSError,
        ValueError,
        TypeError,
        json.JSONDecodeError,
    ):
        raise AnsibleLookupError(
            "Error de conexión, timeout o respuesta JSON inválida"
        ) from None


def select(data: dict[str, Any], field: str, default: str = "") -> str:
    """Select a nonempty string without including its value in errors."""
    name = field or default
    if not name:
        if len(data) == 1:
            name = next(iter(data))
        elif "value" in data:
            name = "value"
        else:
            names = ", ".join(sorted(str(k) for k in data))
            raise AnsibleLookupError(f"Indique field; claves disponibles: {names}")
    value = data.get(name)
    if not isinstance(value, str) or not value:
        raise AnsibleLookupError(f"Campo ausente o vacío: {name}")
    return value


def secret_path(term: str) -> list[str]:
    """Validate a generic secret path and return its segments."""
    if ";" in term or "=" in term:
        raise AnsibleLookupError(
            "La ruta del secreto debe ser genérica (<ámbito>/<objeto> o "
            "<ámbito>/<entorno>/<nombre>); no se admite la sintaxis nativa del proveedor"
        )
    segments = term.split("/")
    if not 2 <= len(segments) <= 3 or not all(
        re.fullmatch(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", segment) for segment in segments
    ):
        raise AnsibleLookupError(
            "Ruta de secreto inválida: use <ámbito>/<objeto> o <ámbito>/<entorno>/<nombre>, "
            "en minúsculas y sin espacios ni ; + & %"
        )
    return segments


def central_query(term: str) -> str:
    """Translate a generic path to the native query of the central provider.

    The next-to-last segment becomes the uppercase container and the last segment
    the object; a leading scope segment only classifies the path.
    """
    segments = secret_path(term)
    pairs = (("Safe", segments[-2].upper()), ("Object", segments[-1]))
    return ";".join(f"{key}={value}" for key, value in pairs)


def central_provider(term: str, kwargs: dict[str, Any]) -> str:
    """Read an account from the central credential provider."""
    addr = option(kwargs, "url", "ANSIBLE_SECRET_CENTRAL_URL")
    app = option(kwargs, "app_id", "ANSIBLE_SECRET_CENTRAL_APP_ID")
    if not addr or not app:
        raise AnsibleLookupError("El proveedor central requiere url y app_id")
    if not re.match(r"^(https://|http://127\.0\.0\.1(:[0-9]+)?(/|$))", addr):
        raise AnsibleLookupError("Esquema o dirección URL inválidos")
    query = central_query(term)
    ctx = context(
        option(kwargs, "ca_cert", "ANSIBLE_SECRET_CENTRAL_CA_CERT"),
        option(kwargs, "verify_ssl", "ANSIBLE_SECRET_CENTRAL_VERIFY_SSL", "true"),
        option(kwargs, "client_cert", "ANSIBLE_SECRET_CENTRAL_CLIENT_CERT"),
        option(kwargs, "client_key", "ANSIBLE_SECRET_CENTRAL_CLIENT_KEY"),
    )
    params = {"AppID": app, "Query": query}
    reason = option(kwargs, "reason", "ANSIBLE_SECRET_CENTRAL_REASON")
    if reason:
        params["Reason"] = reason
    payload = request(
        addr.rstrip("/") + "/AIMWebService/api/Accounts?" + urlencode(params),
        {},
        ctx,
        option(kwargs, "timeout", "ANSIBLE_SECRET_CENTRAL_TIMEOUT", "30"),
    )
    field = option(kwargs, "field", "ANSIBLE_SECRET_FIELD")
    if field and field not in payload:
        try:
            content = json.loads(payload.get("Content", ""))
        except (TypeError, ValueError):
            content = None
        if isinstance(content, dict):
            return select(content, field)
    return select(payload, field, "Content")


def kv_v2(term: str, kwargs: dict[str, Any]) -> str:
    """Read a field from a KV v2 compatible secret manager."""
    addr = option(kwargs, "addr", "ANSIBLE_SECRET_KV_ADDR")
    token = option(kwargs, "token", "ANSIBLE_SECRET_KV_TOKEN")
    namespace = option(kwargs, "namespace", "ANSIBLE_SECRET_KV_NAMESPACE")
    if not addr or not token:
        raise AnsibleLookupError("KV v2 requiere dirección y token")
    if not re.match(r"^(https://|http://127\.0\.0\.1(:[0-9]+)?(/|$))", addr):
        raise AnsibleLookupError("Esquema o dirección URL inválidos")
    path = "/".join(secret_path(term))
    mount = option(kwargs, "mount", "ANSIBLE_SECRET_KV_MOUNT", "secret")
    ctx = context(
        option(kwargs, "ca_cert", "ANSIBLE_SECRET_KV_CA_CERT"),
        option(kwargs, "verify_ssl", "ANSIBLE_SECRET_KV_VERIFY_SSL", "true"),
    )
    headers = {"X-Vault-Token": token}
    if namespace:
        headers["X-Vault-Namespace"] = namespace
    url = addr.rstrip("/") + "/v1/" + quote(mount, "") + "/data/" + quote(path, "/")
    payload = request(
        url, headers, ctx, option(kwargs, "timeout", "ANSIBLE_SECRET_KV_TIMEOUT", "30")
    )
    data = payload.get("data", {})
    data = data.get("data", {}) if isinstance(data, dict) else {}
    if not isinstance(data, dict):
        raise AnsibleLookupError("Respuesta KV v2 inválida")
    return select(data, option(kwargs, "field", "ANSIBLE_SECRET_FIELD"))


def env(term: str, kwargs: dict[str, Any]) -> str:
    """Read a nonempty environment variable."""
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", term):
        raise AnsibleLookupError("Nombre de variable de entorno inválido")
    value = os.environ.get(term, "")
    if not value:
        raise AnsibleLookupError("Variable de entorno ausente o vacía")
    return value


register_adapter("central_provider", central_provider)
register_adapter("kv_v2", kv_v2)
register_adapter("env", env)


class LookupModule(LookupBase):  # type: ignore[misc]
    """Resolve each term using the chosen backend."""

    def run(self, terms: list[str], variables: Any = None, **kwargs: Any) -> list[str]:
        if hasattr(self, "_load_name"):
            self.set_options(var_options=variables, direct=kwargs)
        backend = option(kwargs, "backend", "ANSIBLE_SECRET_BACKEND")
        if backend not in ADAPTERS:
            raise AnsibleLookupError("Backend ausente o no soportado")
        values = []
        for term in terms:
            if not isinstance(term, str) or not term:
                raise AnsibleLookupError("La ruta del secreto debe ser texto no vacío")
            value = ADAPTERS[backend](term, kwargs)
            if register_secret is not None:
                register_secret(value)
            values.append(value)
        return values
