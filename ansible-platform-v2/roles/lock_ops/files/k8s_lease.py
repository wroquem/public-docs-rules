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
        data.update(status=status, key=self.key, updated_at=timestamp)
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
        while True:
            request = self.request()
            lease = self.lease()
            if request and request.data.get("key") != self.key:
                raise ValueError("El ID de solicitud pertenece a otra clave")
            if request and request.data.get("status") == "succeeded":
                return "duplicate_succeeded"
            if (
                request
                and request.data.get("status") == "running"
                and self.valid(lease)
                and lease.spec.holder_identity == self.owner
            ):
                raise RuntimeError(
                    "duplicate_running: solicitud concurrente en ejecución"
                )
            if not self.valid(lease) or lease.spec.holder_identity == self.owner:
                timestamp = now()
                body = client.V1Lease(
                    metadata=client.V1ObjectMeta(
                        name=self.lease_name,
                        resource_version=lease.metadata.resource_version
                        if lease
                        else None,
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
                    self.write_request("running", request)
                    return "changed"
                except ApiException as exc:
                    if exc.status != 409:
                        raise
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Tiempo de espera agotado para adquirir el lock")
            time.sleep(min(interval, remaining))

    def renew(self) -> bool:
        lease = self.lease()
        if (
            not lease
            or lease.spec.holder_identity != self.owner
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
            if not lease or lease.spec.holder_identity != self.owner:
                return "unchanged"
            request = self.request()
            try:
                if request and request.data.get("key") == self.key:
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
                    f"{child.pid} {process_info(child.pid)[1]}", encoding="utf-8"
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
            pid, started = path.read_text(encoding="utf-8").split()
            if alive(int(pid), started):
                os.kill(int(pid), signal.SIGTERM)
            path.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        print(backend.release(p["status"]))
    else:
        raise ValueError("Operación desconocida")


if __name__ == "__main__":
    main()
