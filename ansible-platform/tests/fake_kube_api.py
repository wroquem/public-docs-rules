"""Minimal Kubernetes API server for tests: Lease, ConfigMap, Deployment and SelfSubjectAccessReview.

It implements what the kubernetes client and kubernetes.core need: discovery, resourceVersion with
409 on stale writes, 409 when creating an existing object, delete preconditions and merge patches.
"""

from __future__ import annotations

import copy
import datetime
import ipaddress
import json
import re
import ssl
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

API_RESOURCES: dict[str, dict[str, Any]] = {
    "v1": {
        "groupVersion": "v1",
        "resources": [
            {
                "name": "configmaps",
                "singularName": "configmap",
                "namespaced": True,
                "kind": "ConfigMap",
                "verbs": ["get", "list", "create", "patch", "update", "delete"],
            },
        ],
    },
    "coordination.k8s.io/v1": {
        "groupVersion": "coordination.k8s.io/v1",
        "resources": [
            {
                "name": "leases",
                "singularName": "lease",
                "namespaced": True,
                "kind": "Lease",
                "verbs": ["get", "list", "create", "patch", "update", "delete"],
            },
        ],
    },
    "apps/v1": {
        "groupVersion": "apps/v1",
        "resources": [
            {
                "name": "deployments",
                "singularName": "deployment",
                "namespaced": True,
                "kind": "Deployment",
                "verbs": ["get", "list", "create", "patch", "update", "delete"],
            },
        ],
    },
    "authorization.k8s.io/v1": {
        "groupVersion": "authorization.k8s.io/v1",
        "resources": [
            {
                "name": "selfsubjectaccessreviews",
                "singularName": "selfsubjectaccessreview",
                "namespaced": False,
                "kind": "SelfSubjectAccessReview",
                "verbs": ["create"],
            },
        ],
    },
}
GROUPS = ["coordination.k8s.io", "apps", "authorization.k8s.io"]
PATH = re.compile(
    r"^/(?:api/v1|apis/(?:coordination\.k8s\.io|apps)/v1)/namespaces/(?P<ns>[^/]+)/(?P<res>leases|configmaps|deployments)(?:/(?P<name>[^/?]+))?$"
)


class FakeKubeApi:
    """In-memory store plus the HTTP server that exposes it."""

    def __init__(self, tls: bool = False) -> None:
        self.tls = tls
        self.ca_path = ""
        self.tempdir: tempfile.TemporaryDirectory[str] | None = None
        self.objects: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.version = 0
        self.denied: set[tuple[str, str]] = (
            set()
        )  # (resource, verb) the access review denies
        self.requests: list[tuple[str, str]] = []
        self.lock = threading.Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        if tls:
            self._wrap_tls()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def _wrap_tls(self) -> None:
        """Serve HTTPS with a throwaway self-signed certificate for 127.0.0.1."""
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID

        self.tempdir = tempfile.TemporaryDirectory(prefix="fake-kube-")
        base = Path(self.tempdir.name)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fake-kube-api")])
        now = datetime.datetime.now(datetime.UTC)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(
                x509.SubjectAlternativeName(
                    [
                        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                        x509.DNSName("localhost"),
                    ]
                ),
                critical=False,
            )
            .add_extension(
                x509.BasicConstraints(ca=True, path_length=None), critical=True
            )
            .sign(key, hashes.SHA256())
        )
        (base / "tls.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (base / "tls.key").write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.TraditionalOpenSSL,
                serialization.NoEncryption(),
            )
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(base / "tls.crt", base / "tls.key")
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.ca_path = str(base / "tls.crt")

    @property
    def url(self) -> str:
        scheme = "https" if self.tls else "http"
        return f"{scheme}://127.0.0.1:{self.server.server_address[1]}"

    def start(self) -> FakeKubeApi:
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        if self.tempdir:
            self.tempdir.cleanup()

    def get(self, resource: str, namespace: str, name: str) -> dict[str, Any] | None:
        stored = self.objects.get((resource, namespace, name))
        return copy.deepcopy(stored) if stored else None

    def _bump(self, obj: dict[str, Any]) -> None:
        self.version += 1
        obj.setdefault("metadata", {})["resourceVersion"] = str(self.version)

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                return

            def _send(self, code: int, body: dict[str, Any]) -> None:
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _status(self, code: int, reason: str, message: str) -> None:
                self._send(
                    code,
                    {
                        "kind": "Status",
                        "apiVersion": "v1",
                        "status": "Failure",
                        "reason": reason,
                        "message": message,
                        "code": code,
                    },
                )

            def _body(self) -> dict[str, Any]:
                size = int(self.headers.get("Content-Length") or 0)
                return dict(json.loads(self.rfile.read(size) or b"{}")) if size else {}

            def _discovery(self, path: str) -> bool:
                if path == "/version":
                    self._send(
                        200, {"major": "1", "minor": "30", "gitVersion": "v1.30.0"}
                    )
                elif path == "/api":
                    self._send(200, {"kind": "APIVersions", "versions": ["v1"]})
                elif path == "/apis":
                    groups = [
                        {
                            "name": g,
                            "versions": [{"groupVersion": f"{g}/v1", "version": "v1"}],
                            "preferredVersion": {
                                "groupVersion": f"{g}/v1",
                                "version": "v1",
                            },
                        }
                        for g in GROUPS
                    ]
                    self._send(
                        200,
                        {"kind": "APIGroupList", "apiVersion": "v1", "groups": groups},
                    )
                elif path == "/api/v1":
                    self._send(200, {"kind": "APIResourceList", **API_RESOURCES["v1"]})
                elif (
                    path.startswith("/apis/") and path[len("/apis/") :] in API_RESOURCES
                ):
                    self._send(
                        200,
                        {
                            "kind": "APIResourceList",
                            **API_RESOURCES[path[len("/apis/") :]],
                        },
                    )
                else:
                    return False
                return True

            def _route(self, method: str) -> None:
                path = self.path.split("?")[0]
                with api.lock:
                    api.requests.append((method, path))
                    if method == "GET" and self._discovery(path):
                        return
                    if (
                        method == "POST"
                        and path
                        == "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews"
                    ):
                        body = self._body()
                        attrs = body["spec"]["resourceAttributes"]
                        allowed = (attrs["resource"], attrs["verb"]) not in api.denied
                        self._send(201, {**body, "status": {"allowed": allowed}})
                        return
                    match = PATH.match(path)
                    if not match:
                        self._status(404, "NotFound", f"no route for {method} {path}")
                        return
                    key = (match["res"], match["ns"], match["name"] or "")
                    self._crud(method, key)

            def _crud(self, method: str, key: tuple[str, str, str]) -> None:
                resource, namespace, name = key
                stored = api.objects.get(key)
                if method == "GET":
                    if not name:
                        items = [
                            o
                            for (r, n, _), o in api.objects.items()
                            if r == resource and n == namespace
                        ]
                        self._send(
                            200,
                            {
                                "kind": "List",
                                "apiVersion": "v1",
                                "items": items,
                                "metadata": {},
                            },
                        )
                    elif stored is None:
                        self._status(404, "NotFound", f"{resource} {name} not found")
                    else:
                        self._send(200, stored)
                    return
                body = self._body()
                if method == "POST":
                    name = body["metadata"]["name"]
                    key = (resource, namespace, name)
                    if key in api.objects:
                        self._status(
                            409, "AlreadyExists", f"{resource} {name} already exists"
                        )
                        return
                    body["metadata"]["namespace"] = namespace
                    api._bump(body)
                    api.objects[key] = body
                    self._send(201, body)
                elif method == "PUT":
                    if stored is None:
                        self._status(404, "NotFound", f"{resource} {name} not found")
                    elif (
                        body.get("metadata", {}).get("resourceVersion")
                        != stored["metadata"]["resourceVersion"]
                    ):
                        self._status(
                            409,
                            "Conflict",
                            "the object has been modified; please apply your changes to the latest version",
                        )
                    else:
                        body["metadata"]["namespace"] = namespace
                        api._bump(body)
                        api.objects[key] = body
                        self._send(200, body)
                elif method == "PATCH":
                    if stored is None:
                        self._status(404, "NotFound", f"{resource} {name} not found")
                        return
                    wanted = body.get("metadata", {}).get("resourceVersion")
                    if wanted and wanted != stored["metadata"]["resourceVersion"]:
                        self._status(409, "Conflict", "the object has been modified")
                        return
                    for field in ("data", "spec"):
                        if field in body:
                            stored.setdefault(field, {}).update(body[field])
                    stored["metadata"].setdefault("labels", {}).update(
                        body.get("metadata", {}).get("labels", {})
                    )
                    api._bump(stored)
                    self._send(200, stored)
                elif method == "DELETE":
                    if stored is None:
                        self._status(404, "NotFound", f"{resource} {name} not found")
                        return
                    pre = (body.get("preconditions") or {}).get("resourceVersion")
                    if pre and pre != stored["metadata"]["resourceVersion"]:
                        self._status(
                            409, "Conflict", "Precondition failed: UID in precondition"
                        )
                        return
                    del api.objects[key]
                    self._send(
                        200, {"kind": "Status", "apiVersion": "v1", "status": "Success"}
                    )

            def do_GET(self) -> None:
                self._route("GET")

            def do_POST(self) -> None:
                self._route("POST")

            def do_PUT(self) -> None:
                self._route("PUT")

            def do_PATCH(self) -> None:
                self._route("PATCH")

            def do_DELETE(self) -> None:
                self._route("DELETE")

        return Handler
