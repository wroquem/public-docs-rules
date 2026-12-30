"""Exercise the append-only registry client against a local S3-style server."""

import hashlib
import hmac
import importlib.util
import json
import sys
import threading
import urllib.error
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
import yaml
from conftest import ROOT

spec = importlib.util.spec_from_file_location(
    "record_event", ROOT / "roles/deploy_record_ops/files/record_event.py"
)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

ACCESS, SECRET, REGION = "AKIATEST", "test-secret-key", "us-east-1"
NOW = datetime(2026, 12, 30, 15, 0, 0, tzinfo=UTC)


class Store:
    objects: dict[str, bytes]
    methods: list[str]
    bad_signatures: int

    def __init__(self) -> None:
        self.objects = {}
        self.methods = []
        self.bad_signatures = 0


def expected_signature(handler: BaseHTTPRequestHandler, body: bytes) -> str:
    """Recompute SigV4 from the received request, independently of the client."""
    auth = handler.headers["Authorization"]
    signed = auth.split("SignedHeaders=")[1].split(",")[0].split(";")
    stamp = handler.headers["x-amz-date"]
    day = stamp[:8]
    canonical = "\n".join(
        [
            handler.command,
            handler.path,
            "",
            "".join(f"{name}:{handler.headers[name]}\n" for name in signed),
            ";".join(signed),
            hashlib.sha256(body).hexdigest(),
        ]
    )
    scope = f"{day}/{REGION}/s3/aws4_request"
    text = f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{hashlib.sha256(canonical.encode()).hexdigest()}"
    key = ("AWS4" + SECRET).encode()
    for part in (day, REGION, "s3", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, Store]]:
    store = Store()

    class Handler(BaseHTTPRequestHandler):
        def authorized(self, body: bytes) -> bool:
            auth = self.headers.get("Authorization", "")
            ok = (
                f"Credential={ACCESS}/" in auth
                and auth.endswith(expected_signature(self, body))
                and self.headers["x-amz-content-sha256"]
                == hashlib.sha256(body).hexdigest()
            )
            if not ok:
                store.bad_signatures += 1
                self.send_response(403)
                self.end_headers()
            return ok

        def do_PUT(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            store.methods.append("PUT")
            if not self.authorized(body):
                return
            if self.headers.get("If-None-Match") == "*" and self.path in store.objects:
                self.send_response(412)
            else:
                store.objects[self.path] = body
                self.send_response(200)
            self.end_headers()

        def do_GET(self) -> None:
            store.methods.append("GET")
            if not self.authorized(b""):
                return
            body = store.objects.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.end_headers()
            if body is not None:
                self.wfile.write(body)

        def do_DELETE(self) -> None:
            store.methods.append("DELETE")
            self.send_response(405)
            self.end_headers()

        def log_message(self, *args: Any) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("GP_RECORD_ALLOW_LOOPBACK", "1")
    monkeypatch.setenv("GP_RECORD_ACCESS_KEY", ACCESS)
    monkeypatch.setenv("GP_RECORD_SECRET_KEY", SECRET)
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", store
    finally:
        httpd.shutdown()


def backend(endpoint: str) -> dict[str, Any]:
    return {
        "type": "s3",
        "endpoint": endpoint,
        "bucket": "gp-records",
        "region": REGION,
        "prefix": "dev",
    }


def event(name: str = "started") -> dict[str, Any]:
    return {
        "request_id": "11111111-2222-3333-4444-555555555555",
        "event": name,
        "project": "orders",
        "family": "database",
        "adapter": "postgresql",
        "environment": "dev",
        "commit": "a" * 40,
        "job_id": "42",
        "job_user": "alice",
        "job_template": "golden-path-platform",
    }


def test_append_signs_and_creates_immutable_object(server: tuple[str, Store]) -> None:
    endpoint, store = server
    assert module.append(backend(endpoint), event(), NOW) == "created"
    [(path, body)] = store.objects.items()
    assert (
        path
        == "/gp-records/dev/11111111-2222-3333-4444-555555555555/42/0001-started.json"
    )
    document = json.loads(body)
    assert document["recorded_at"] == "2026-12-30T15:00:00Z"
    assert document["project"] == "orders" and document["job_id"] == "42"
    assert SECRET not in body.decode() and store.bad_signatures == 0


def test_started_and_final_events_use_distinct_keys(server: tuple[str, Store]) -> None:
    endpoint, store = server
    module.append(backend(endpoint), event("started"), NOW)
    module.append(backend(endpoint), event("failed"), NOW)
    assert sorted(path.rsplit("/", 1)[1] for path in store.objects) == [
        "0001-started.json",
        "0002-result.json",
    ]


def test_identical_replay_is_accepted_and_never_overwrites(
    server: tuple[str, Store],
) -> None:
    endpoint, store = server
    module.append(backend(endpoint), event(), NOW)
    before = dict(store.objects)
    later = datetime(2026, 12, 30, 15, 5, 0, tzinfo=UTC)
    assert module.append(backend(endpoint), event(), later) == "duplicate"
    assert store.objects == before
    assert "DELETE" not in store.methods


def test_conflicting_replay_fails_without_overwriting(
    server: tuple[str, Store],
) -> None:
    endpoint, store = server
    module.append(backend(endpoint), event("succeeded"), NOW)
    before = dict(store.objects)
    changed = dict(event("succeeded"), commit="b" * 40)
    with pytest.raises(module.Conflict):
        module.append(backend(endpoint), changed, NOW)
    assert store.objects == before


def test_wrong_secret_is_rejected(
    server: tuple[str, Store], monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint, store = server
    monkeypatch.setenv("GP_RECORD_SECRET_KEY", "other")
    with pytest.raises(urllib.error.HTTPError):
        module.append(backend(endpoint), event(), NOW)
    assert not store.objects and store.bad_signatures == 1


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"endpoint": "http://objects.example.com"}, "Endpoint"),
        ({"endpoint": "https://user:pw@objects.example.com"}, "Endpoint"),
        ({"endpoint": "https://objects.example.com/path"}, "Endpoint"),
        ({"bucket": "UPPER"}, "Bucket"),
        ({"prefix": "../escape"}, "Prefijo"),
        ({"prefix": "/absolute"}, "Prefijo"),
        ({"region": "bad region"}, "Región"),
    ],
)
def test_backend_validation(change: dict[str, str], message: str) -> None:
    config = dict(backend("https://objects.example.com"), **change)
    with pytest.raises(ValueError, match=message):
        module.validate(config, event())


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"event": "deleted"}, "Evento"),
        ({"request_id": "a/b"}, "request_id"),
        ({"project": "UPPER"}, "project"),
        ({"commit": "xyz"}, "commit"),
        ({"job_user": "alice\nother"}, "job_user"),
        ({"job_user": "alice\u202eother"}, "job_user"),
        ({"job_template": "job\u2028other"}, "job_template"),
        ({"job_id": ""}, "job_id"),
        ({"request_id": ""}, "request_id"),
    ],
)
def test_event_validation(change: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        module.validate(backend("https://objects.example.com"), dict(event(), **change))


def test_only_allowlisted_fields_are_stored() -> None:
    extra = dict(event(), password="x", token="y")
    assert set(module.build(extra)) == set(module.FIELDS)


def test_retry_in_new_job_records_an_independent_outcome(
    server: tuple[str, Store],
) -> None:
    endpoint, store = server
    module.append(backend(endpoint), event("started"), NOW)
    module.append(backend(endpoint), event("failed"), NOW)
    retry_start = dict(
        event("started"),
        job_id="43",
        job_user="alice+ops@example.org",
        job_template="Deployment (dev): retry",
    )
    retry_result = dict(retry_start, event="succeeded")
    module.append(backend(endpoint), retry_start, NOW)
    module.append(backend(endpoint), retry_result, NOW)
    assert len(store.objects) == 4


def test_signed_requests_do_not_follow_redirects() -> None:
    handler = module.NoRedirect()
    assert (
        handler.redirect_request(
            None, None, 302, "redirect", {}, "https://other.example"
        )
        is None
    )


def test_dispatcher_records_start_and_finish_with_backend() -> None:
    text = (ROOT / "roles/strategy_gp_dispatcher/tasks/main.yml").read_text()
    assert (
        text.count('deploy_record_ops_backend: "{{ gp_platform.record_backend }}"') == 2
    )
    assert (
        text.count('deploy_record_ops_credentials: "{{ gp_record_credentials }}"') == 2
    )
    assert "Se requiere la credencial de registro con ambas llaves no vacías" in text
    assert "awx_job_id is defined" in text
    assert "El registro requiere un ID de job de AAP válido" in text
    platform = yaml.safe_load((ROOT / "inventories/dev/group_vars/all.yml").read_text())
    record = platform["gp_platform"]["record_backend"]
    assert record["endpoint"].startswith("https://")
    module.validate(record, event())


def test_registry_credentials_are_injected_only_for_the_record_task() -> None:
    types = yaml.safe_load((ROOT / "aap/credential-types.yml").read_text())[
        "credential_types"
    ]
    registry = next(
        item for item in types if item["name"].endswith("registro de eventos")
    )
    assert set(registry["injectors"]) == {"extra_vars"}
    assert set(registry["injectors"]["extra_vars"]["gp_record_credentials"]) == {
        "access_key",
        "secret_key",
    }
    task = yaml.safe_load(
        (ROOT / "roles/deploy_record_ops/tasks/append.yml").read_text()
    )[0]
    assert set(task["environment"]) == {"GP_RECORD_ACCESS_KEY", "GP_RECORD_SECRET_KEY"}
    assert (
        task["environment"]["GP_RECORD_ACCESS_KEY"]
        == "{{ deploy_record_ops_credentials.access_key }}"
    )
    assert (
        task["environment"]["GP_RECORD_SECRET_KEY"]
        == "{{ deploy_record_ops_credentials.secret_key }}"
    )
    assert task["no_log"] is True
    assert all(field["secret"] for field in registry["inputs"]["fields"])
    others = [item for item in types if item is not registry]
    assert not any("GP_RECORD" in json.dumps(item) for item in others)


def test_a_job_cannot_record_both_final_outcomes(server: tuple[str, Store]) -> None:
    endpoint, store = server
    module.append(backend(endpoint), event("succeeded"), NOW)
    with pytest.raises(module.Conflict):
        module.append(backend(endpoint), event("failed"), NOW)
    assert len(store.objects) == 1


def test_plain_http_requires_the_loopback_test_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GP_RECORD_ALLOW_LOOPBACK", raising=False)
    with pytest.raises(ValueError, match="Endpoint"):
        module.validate(backend("http://127.0.0.1:9000"), event())


def test_bucket_policy_example_denies_deletes_and_unconditional_writes() -> None:
    policy = json.loads((ROOT / "rbac/registry-bucket-policy.json").read_text())
    statements = {item["Sid"]: item for item in policy["Statement"]}
    assert "s3:DeleteObject" in statements["DenyDelete"]["Action"]
    condition = statements["DenyUnconditionalWrites"]["Condition"]
    assert condition == {"Null": {"s3:if-none-match": "true"}}
    assert all(item["Effect"] == "Deny" for item in policy["Statement"])
