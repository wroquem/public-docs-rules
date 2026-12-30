"""Append one deployment event to an S3-compatible central registry.

JSON on stdin with ``backend`` (endpoint, bucket, region, prefix) and
``event``. Credentials come from GP_RECORD_ACCESS_KEY and GP_RECORD_SECRET_KEY.
The endpoint comes from the trusted platform inventory, never from the request.
Plain http is accepted only for loopback when GP_RECORD_ALLOW_LOOPBACK=1 (tests).
Objects are created once with ``If-None-Match: *`` and are never overwritten
or deleted; an identical replay is accepted, a conflicting one fails.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from typing import Any

SEQUENCE = {"started": 1, "succeeded": 2, "failed": 2}
NAMES = {"started": "started", "succeeded": "result", "failed": "result"}
FIELDS = (
    "request_id",
    "event",
    "project",
    "family",
    "adapter",
    "environment",
    "commit",
    "job_id",
    "job_user",
    "job_template",
)
PATTERNS = {
    "request_id": r"[A-Za-z0-9_-]{1,80}",
    "project": r"[a-z0-9][a-z0-9-]{0,99}",
    "family": r"[a-z]{1,20}",
    "adapter": r"[a-z]{0,20}",
    "environment": r"[a-z]{1,20}",
    "commit": r"[0-9a-f]{0,64}",
    "job_id": r"[A-Za-z0-9_-]{1,40}",
    "job_user": r"[A-Za-z0-9_.@+ -]{0,100}",
    "job_template": r"[A-Za-z0-9 _.():+@-]{0,100}",
}
BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{2,62}")
PREFIX = re.compile(r"(?!/)(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]{0,200}")
REGION = re.compile(r"[a-z0-9-]{2,30}")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
LOOPBACK_VARIABLE = "GP_RECORD_ALLOW_LOOPBACK"


class Conflict(Exception):
    """Raised when an event key already holds different content."""


def validate(
    backend: dict[str, Any], event: dict[str, Any]
) -> urllib.parse.SplitResult:
    url = urllib.parse.urlsplit(str(backend.get("endpoint", "")))
    secure = url.scheme == "https" or (
        url.scheme == "http"
        and url.hostname in LOOPBACK
        and os.environ.get(LOOPBACK_VARIABLE) == "1"
    )
    if (
        not secure
        or not url.hostname
        or url.username
        or url.password
        or url.path not in {"", "/"}
        or url.query
        or url.fragment
    ):
        raise ValueError("Endpoint inválido: se requiere https sin ruta")
    if not BUCKET.fullmatch(str(backend.get("bucket", ""))):
        raise ValueError("Bucket inválido")
    if not PREFIX.fullmatch(str(backend.get("prefix", ""))):
        raise ValueError("Prefijo inválido")
    if not REGION.fullmatch(str(backend.get("region", ""))):
        raise ValueError("Región inválida")
    if event.get("event") not in SEQUENCE:
        raise ValueError("Evento inválido")
    for name in FIELDS:
        if name != "event" and not re.fullmatch(
            PATTERNS[name], str(event.get(name, ""))
        ):
            raise ValueError(f"Campo inválido: {name}")
    if not event.get("request_id") or not event.get("project"):
        raise ValueError("Faltan request_id o project")
    return url


def build(event: dict[str, Any]) -> dict[str, Any]:
    return {name: str(event.get(name, "")) for name in FIELDS}


def key_for(backend: dict[str, Any], event: dict[str, Any]) -> str:
    parts = [
        str(backend["prefix"]).strip("/"),
        event["request_id"],
        event["job_id"],
        f"{SEQUENCE[event['event']]:04d}-{NAMES[event['event']]}.json",
    ]
    return "/".join(part for part in parts if part)


def sign(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def signed_request(
    method: str,
    url: urllib.parse.SplitResult,
    backend: dict[str, Any],
    key: str,
    body: bytes,
    extra: dict[str, str],
    now: datetime,
) -> urllib.request.Request:
    access, secret = (
        os.environ["GP_RECORD_ACCESS_KEY"],
        os.environ["GP_RECORD_SECRET_KEY"],
    )
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    path = "/" + urllib.parse.quote(f"{backend['bucket']}/{key}", safe="/-_.~")
    digest = hashlib.sha256(body).hexdigest()
    headers = {
        "host": url.netloc,
        "x-amz-content-sha256": digest,
        "x-amz-date": stamp,
        **extra,
    }
    names = ";".join(sorted(headers))
    canonical = "\n".join(
        [
            method,
            path,
            "",
            "".join(f"{name}:{headers[name]}\n" for name in sorted(headers)),
            names,
            digest,
        ]
    )
    scope = f"{day}/{backend['region']}/s3/aws4_request"
    text = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            stamp,
            scope,
            hashlib.sha256(canonical.encode()).hexdigest(),
        ]
    )
    signing = sign(
        sign(sign(sign(("AWS4" + secret).encode(), day), backend["region"]), "s3"),
        "aws4_request",
    )
    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access}/{scope}, SignedHeaders={names}, "
        f"Signature={hmac.new(signing, text.encode(), hashlib.sha256).hexdigest()}"
    )
    return urllib.request.Request(
        f"{url.scheme}://{url.netloc}{path}",
        data=body if method == "PUT" else None,
        headers=headers,
        method=method,
    )


def comparable(document: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in document.items() if k != "recorded_at"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward a signed request to another endpoint."""

    def redirect_request(
        self, req: Any, fp: Any, code: Any, msg: Any, headers: Any, newurl: Any
    ) -> None:
        return None


def append(backend: dict[str, Any], event: dict[str, Any], now: datetime) -> str:
    url = validate(backend, event)
    key = key_for(backend, event)
    document = {**build(event), "recorded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    body = json.dumps(document, sort_keys=True).encode()
    request = signed_request(
        "PUT",
        url,
        backend,
        key,
        body,
        {"content-type": "application/json", "if-none-match": "*"},
        now,
    )
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=30):
            return "created"
    except urllib.error.HTTPError as exc:
        if exc.code not in {409, 412}:
            raise
    read = signed_request("GET", url, backend, key, b"", {}, now)
    with opener.open(read, timeout=30) as response:
        stored = json.loads(response.read())
    if comparable(stored) != comparable(document):
        raise Conflict(f"El evento {key} ya existe con otro contenido")
    return "duplicate"


def main() -> int:
    payload = json.load(sys.stdin)
    print(append(payload["backend"], payload["event"], datetime.now(UTC)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
