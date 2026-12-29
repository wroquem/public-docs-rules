"""Coordinate Golden Path jobs through Kubernetes Leases and ConfigMaps."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from kubernetes import client, config
from kubernetes.client.exceptions import ApiException


def name(prefix: str, value: str) -> str:
    return prefix + hashlib.sha256(value.encode()).hexdigest()[:40]


def now() -> datetime:
    return datetime.now(UTC)


def process_info(pid: int) -> tuple[int, str]:
    stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(stat[1]), stat[19]


def find_parent() -> tuple[int, str]:
    pid = os.getppid()
    found = None
    while pid > 1:
        parent, started = process_info(pid)
        if b"ansible" in Path(f"/proc/{pid}/cmdline").read_bytes().lower():
            found = (pid, started)
        pid = parent
    if found is None:
        raise RuntimeError("No se encontró el proceso ansible padre")
    return found


def alive(pid: int, started: str) -> bool:
    try:
        return process_info(pid)[1] == started
    except (OSError, IndexError, ValueError):
        return False


class LeaseBackend:
    def __init__(self, params: dict[str, Any], coordination: Any, core: Any):
        self.p = params
        self.backend = params["backend"]
        self.namespace = self.backend["namespace"]
        self.key = params["key"]
        self.owner = params["owner"]
        self.token = params.get("token", uuid.uuid4().hex)
        self.ttl = self.backend["ttl"]
        if not all(
            isinstance(x, str) and x for x in (self.namespace, self.key, self.owner)
        ):
            raise ValueError("Namespace, clave o propietario inválido")
        if isinstance(self.ttl, bool) or not isinstance(self.ttl, int) or self.ttl < 3:
            raise ValueError("TTL debe ser un entero de al menos 3 segundos")
        self.coordination = coordination
        self.core = core
        self.lease_name = name("gp-lock-", self.key)
        self.request_name = name("gp-request-", self.owner)

    def read(self, method: Any, resource_name: str) -> Any:
        try:
            return method(resource_name, self.namespace)
        except ApiException as exc:
            if exc.status == 404:
                return None
            raise

    def lease(self) -> Any:
        return self.read(self.coordination.read_namespaced_lease, self.lease_name)

    def request(self) -> Any:
        return self.read(self.core.read_namespaced_config_map, self.request_name)

    @staticmethod
    def valid(lease: Any) -> bool:
        return bool(
            lease
            and lease.spec.holder_identity
            and lease.spec.renew_time
            and lease.spec.lease_duration_seconds
            and lease.spec.renew_time
            + timedelta(seconds=lease.spec.lease_duration_seconds)
            > now()
        )

    def write_request(self, status: str, existing: Any = None) -> None:
        timestamp = now().isoformat()
        data = dict(existing.data or {}) if existing else {}
        data.update(status=status, key=self.key, updated_at=timestamp, token=self.token)
        if status == "running":
            data["started_at"] = timestamp
        else:
            data["finished_at"] = timestamp
        metadata = client.V1ObjectMeta(
            name=self.request_name,
            resource_version=existing.metadata.resource_version if existing else None,
        )
        body = client.V1ConfigMap(metadata=metadata, data=data)
        if existing:
            self.core.replace_namespaced_config_map(
                self.request_name, self.namespace, body
            )
        else:
            self.core.create_namespaced_config_map(self.namespace, body)

    def acquire(self) -> str:
        timeout, interval = self.p["wait_timeout"], self.p["retry_interval"]
        if any(
            isinstance(x, bool) or not isinstance(x, (int, float)) or x <= 0
            for x in (timeout, interval)
        ):
            raise ValueError("Timeout o intervalo inválido")
        deadline = time.monotonic() + timeout
        # Create-only is the arbiter for a new request. A conflicting create
        # must inspect the existing record, never proceed as its owner.
        try:
            self.write_request("running")
        except ApiException as exc:
            if exc.status != 409:
                raise
            request = self.request()
            if not request:
                raise RuntimeError("Registro de solicitud desapareció") from exc
            if request.data.get("key") != self.key:
                raise ValueError("El ID de solicitud pertenece a otra clave")
            status = request.data.get("status")
            if status == "succeeded":
                return "duplicate_succeeded"
            if status == "running":
                lease = self.lease()
                try:
                    updated = datetime.fromisoformat(request.data["updated_at"])
                    fresh = updated + timedelta(seconds=self.ttl) > now()
                except (KeyError, ValueError, TypeError):
                    raise ValueError("Registro de solicitud inválido") from exc
                if fresh or (
                    self.valid(lease) and lease.spec.holder_identity == self.owner
                ):
                    raise RuntimeError(
                        "duplicate_running: solicitud concurrente en ejecución"
                    ) from exc
            elif status != "failed":
                raise ValueError("Estado de solicitud inválido") from exc
            try:
                self.write_request("running", request)
            except ApiException as conflict:
                if conflict.status == 409:
                    raise RuntimeError(
                        "duplicate_running: solicitud concurrente en ejecución"
                    ) from conflict
                raise

        while True:
            request = self.request()
            if (
                not request
                or request.data.get("token") != self.token
                or request.data.get("status") != "running"
            ):
                raise RuntimeError("Reserva de solicitud perdida")
            # Refresh waiting reservations with a conditional write.
            try:
                self.write_request("running", request)
            except ApiException as exc:
                if exc.status == 409:
                    raise RuntimeError("Reserva de solicitud perdida") from exc
                raise
            lease = self.lease()
            if not self.valid(lease):
                timestamp = now()
                body = client.V1Lease(
                    metadata=client.V1ObjectMeta(
                        name=self.lease_name,
                        resource_version=lease.metadata.resource_version
                        if lease
                        else None,
                        annotations={"gp-attempt": self.token},
                    ),
                    spec=client.V1LeaseSpec(
                        holder_identity=self.owner,
                        lease_duration_seconds=self.ttl,
                        acquire_time=timestamp,
                        renew_time=timestamp,
                    ),
                )
                try:
                    if lease:
                        self.coordination.replace_namespaced_lease(
                            self.lease_name, self.namespace, body
                        )
                    else:
                        self.coordination.create_namespaced_lease(self.namespace, body)
                except ApiException as exc:
                    if exc.status != 409:
                        raise
                else:
                    request = self.request()
                    if (
                        not request
                        or request.data.get("token") != self.token
                        or request.data.get("status") != "running"
                    ):
                        raise RuntimeError("Reserva de solicitud perdida")
                    return "changed"
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                # A timed-out reservation is safely retryable via CAS.
                request = self.request()
                if request and request.data.get("token") == self.token:
                    self.write_request("failed", request)
                raise TimeoutError("Tiempo de espera agotado para adquirir el lock")
            time.sleep(min(interval, remaining))

    def renew(self) -> bool:
        request = self.request()
        if (
            not request
            or request.data.get("token") != self.token
            or request.data.get("status") != "running"
        ):
            return False
        lease = self.lease()
        if (
            not lease
            or lease.spec.holder_identity != self.owner
            or (lease.metadata.annotations or {}).get("gp-attempt") != self.token
            or not self.valid(lease)
        ):
            return False
        lease.spec.renew_time = now()
        try:
            self.coordination.replace_namespaced_lease(
                self.lease_name, self.namespace, lease
            )
        except ApiException as exc:
            if exc.status == 409:
                return True
            raise
        return True

    def release(self, status: str) -> str:
        if status not in ("succeeded", "failed"):
            raise ValueError("Estado de cierre inválido")
        while True:
            lease = self.lease()
            if (
                not lease
                or lease.spec.holder_identity != self.owner
                or (lease.metadata.annotations or {}).get("gp-attempt") != self.token
            ):
                return "unchanged"
            request = self.request()
            try:
                if (
                    not request
                    or request.data.get("key") != self.key
                    or request.data.get("token") != self.token
                    or request.data.get("status") != "running"
                ):
                    return "unchanged"
                self.write_request(status, request)
                lease.spec.holder_identity = ""
                self.coordination.replace_namespaced_lease(
                    self.lease_name, self.namespace, lease
                )
                return "changed"
            except ApiException as exc:
                if exc.status != 409:
                    raise


def pid_path(p: dict[str, Any]) -> Path:
    parent_pid, parent_start = find_parent()
    root = (
        Path(tempfile.gettempdir())
        / f"gp-lock-{os.getuid()}-{parent_pid}-{parent_start}"
    )
    root.mkdir(mode=0o700, exist_ok=True)
    return root / (name("", p["owner"] + "\0" + p["key"]) + ".pid")


def renew_loop(backend: LeaseBackend, parent_pid: int, parent_start: str) -> None:
    while alive(parent_pid, parent_start):
        time.sleep(backend.ttl / 3)
        if not alive(parent_pid, parent_start):
            break
        try:
            if not backend.renew():
                break
        except (ApiException, OSError) as exc:
            print(f"Error renovando lease: {exc}", file=sys.stderr)


def main() -> None:
    operation = sys.argv[1]
    p = json.load(sys.stdin)
    if p["backend"].get("kubeconfig"):
        config.load_kube_config(config_file=p["backend"]["kubeconfig"])
    else:
        config.load_incluster_config()
    backend = LeaseBackend(p, client.CoordinationV1Api(), client.CoreV1Api())
    if operation == "acquire":
        path = pid_path(p)
        parent = find_parent()
        result = backend.acquire()
        if result == "changed":
            p["parent"] = parent
            p["token"] = backend.token
            try:
                child = subprocess.Popen(
                    [sys.executable, __file__, "renew"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                assert child.stdin is not None
                child.stdin.write(json.dumps(p).encode())
                child.stdin.close()
                path.write_text(
                    f"{child.pid} {process_info(child.pid)[1]} {backend.token}",
                    encoding="utf-8",
                )
            except Exception:
                backend.release("failed")
                raise
        print(result)
    elif operation == "renew":
        parent_pid, parent_start = p["parent"]
        renew_loop(backend, parent_pid, parent_start)
    elif operation == "release":
        path = pid_path(p)
        try:
            pid, started, backend.token = path.read_text(encoding="utf-8").split()
            if alive(int(pid), started):
                os.kill(int(pid), signal.SIGTERM)
            path.unlink(missing_ok=True)
        except FileNotFoundError:
            print("unchanged")
            return
        print(backend.release(p["status"]))
    else:
        raise ValueError("Operación desconocida")


if __name__ == "__main__":
    main()
