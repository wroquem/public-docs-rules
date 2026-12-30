"""Deployment lock as a lease: an owner, a lifetime and an atomic acquisition.

Two interchangeable backends hold the lease:

* ``lease``: a ``coordination.k8s.io/v1`` Lease in the target cluster. Creating
  is atomic (409 when it exists) and every replacement carries the
  ``resourceVersion`` that was read, so two concurrent acquirers never both win.
* ``shared_volume``: files ``<name>.lock.<generation>`` in a shared, persistent
  directory. The generation plays the role of ``resourceVersion``: the next one
  is published with a hard link, which fails when the target exists.

The decision logic (who may take, renew or release the lease) is the same for
both backends and does not depend on the Kubernetes client.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

DOCUMENTATION = r"""
module: deploy_lock
short_description: Take, renew and release a deployment lock held as a lease
description:
  - The lock has an owner (C(holder)), a lifetime (C(lease_duration_seconds)) and an atomic acquisition.
  - With C(backend=lease) it is a C(coordination.k8s.io/v1) Lease in C(namespace); with
    C(backend=shared_volume) it is a set of files in C(dir).
  - It never waits and never queues. A lease that is held and not expired makes C(acquire) fail.
options:
  action:
    description: Operation to run. C(check) only verifies that the backend is usable.
    type: str
    required: true
    choices: [acquire, renew, release, check]
  backend:
    description: Where the lease lives.
    type: str
    default: lease
    choices: [lease, shared_volume]
  name:
    description: Lease name, or file prefix with C(shared_volume).
    type: str
    required: true
  namespace:
    description: Namespace of the Lease. Required with C(backend=lease).
    type: str
  dir:
    description: Directory of the lock files. Required with C(backend=shared_volume).
    type: path
  holder:
    description: Identity of this run. Required by C(acquire), C(renew) and C(release).
    type: str
  lease_duration_seconds:
    description: Seconds the lease stays valid without a renewal. Required by C(acquire).
    type: int
extends_documentation_fragment:
  - kubernetes.core.k8s_auth_options
requirements:
  - kubernetes.core and the kubernetes Python client (C(backend=lease))
"""

EXAMPLES = r"""
- name: Take the deployment lease
  deploy_lock:
    action: acquire
    name: app-demo-deploy
    namespace: demo
    holder: job-1234-ab12cd34
    lease_duration_seconds: 900
    host: https://api.example.com:6443
    api_key: "{{ k8s_ops_session.api_key }}"

- name: Renew it
  deploy_lock:
    action: renew
    name: app-demo-deploy
    namespace: demo
    holder: job-1234-ab12cd34

- name: Take a lock on a shared volume
  deploy_lock:
    action: acquire
    backend: shared_volume
    name: app-demo-deploy
    dir: /mnt/deploy-locks
    holder: job-1234-ab12cd34
    lease_duration_seconds: 900
"""

RETURN = r"""
acquired:
  description: True when this run holds the lock after C(acquire) or C(renew).
  returned: acquire, renew
  type: bool
holder:
  description: Owner recorded in the lease.
  returned: always
  type: str
lease_transitions:
  description: How many times the lease changed owner.
  returned: acquire, renew
  type: int
resource_version:
  description: Version of the lease that was written (resourceVersion or file generation).
  returned: acquire, renew
  type: str
expires_at:
  description: Moment the lease expires if it is not renewed.
  returned: acquire, renew
  type: str
previous_holder:
  description: Owner of the lease that was replaced, when there was one.
  returned: acquire
  type: str
released:
  description: True when the lease was released by this run.
  returned: release
  type: bool
held:
  description: True when the failure is another owner holding a valid lease.
  returned: failed
  type: bool
lock_lost:
  description: True when a renewal failed because this run is no longer the owner.
  returned: failed
  type: bool
problems:
  description: Why the backend is not usable.
  returned: check
  type: list
  elements: str
"""

TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"
MAX_ATTEMPTS = 5
MIN_DURATION_SECONDS = 30
LEASE_API_VERSION = "coordination.k8s.io/v1"
HOLDER_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
NAME_PATTERN = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")


class Conflict(Exception):
    """The lease changed (or already exists) since it was read."""


class LockError(Exception):
    """The operation cannot continue; the message is meant for the operator."""

    def __init__(
        self, message: str, held: bool = False, lock_lost: bool = False
    ) -> None:
        super().__init__(message)
        self.held = held
        self.lock_lost = lock_lost


@dataclass(frozen=True)
class LockRecord:
    """Backend neutral view of a lease."""

    holder: str
    duration: int
    acquire_time: datetime | None
    renew_time: datetime | None
    transitions: int
    version: str = ""


class LockBackend(Protocol):
    """What the decision logic needs from a store."""

    def read(self) -> LockRecord | None: ...

    def create(self, record: LockRecord) -> LockRecord: ...

    def replace(self, record: LockRecord, version: str) -> LockRecord: ...

    def release(self, record: LockRecord) -> None: ...

    def check(self) -> list[str]: ...


# --- time and decisions (pure) ----------------------------------------------------------------------


def format_time(moment: datetime) -> str:
    """Format a MicroTime as the Kubernetes API expects it."""
    return moment.astimezone(UTC).strftime(TIME_FORMAT)


def parse_time(value: Any) -> datetime | None:
    """Parse an RFC 3339 time with or without fractional seconds."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def expires_at(record: LockRecord) -> datetime | None:
    """Return when the lease expires: the last renewal plus its duration."""
    base = record.renew_time or record.acquire_time
    if base is None:
        return None
    return base + timedelta(seconds=record.duration)


def is_free(record: LockRecord) -> bool:
    """A lease without an owner (released) can be taken at once."""
    return not record.holder


def is_expired(record: LockRecord, now: datetime) -> bool:
    """Return whether renewTime + leaseDurationSeconds is before now."""
    if is_free(record):
        return True
    limit = expires_at(record)
    return limit is None or limit < now


def describe_held(name: str, record: LockRecord, holder: str, now: datetime) -> str:
    """Build the message of a lease held by another valid owner."""
    limit = expires_at(record)
    remaining = max(0, int((limit - now).total_seconds())) if limit else 0
    seen = record.renew_time or record.acquire_time
    age = max(0, int((now - seen).total_seconds())) if seen else 0
    same = (
        " (coincide con el de esta corrida: el holder debe ser único por corrida)"
        if record.holder == holder
        else ""
    )
    return (
        f"Hay otro despliegue en curso: el lock {name} lo tiene {record.holder}{same} "
        f"(renovado hace {age} s; vence en {remaining} s). No se esperó ni se encoló: "
        "reintente cuando termine o venza."
    )


def new_record(
    holder: str, duration: int, now: datetime, previous: LockRecord | None
) -> LockRecord:
    """Return the record this run writes when it takes the lease."""
    transitions = 0 if previous is None else previous.transitions + 1
    return LockRecord(holder, duration, now, now, transitions)


def acquire(
    backend: LockBackend,
    name: str,
    holder: str,
    duration: int,
    now_fn: Callable[[], datetime],
    dry_run: bool = False,
) -> tuple[LockRecord, str]:
    """Take the lease atomically. Return the written record and the previous holder."""
    for _ in range(MAX_ATTEMPTS):
        now = now_fn()
        current = backend.read()
        if current is not None and not is_expired(current, now):
            raise LockError(describe_held(name, current, holder, now), held=True)
        wanted = new_record(holder, duration, now, current)
        previous = current.holder if current is not None else ""
        if dry_run:
            return wanted, previous
        try:
            if current is None:
                return backend.create(wanted), previous
            return backend.replace(wanted, current.version), previous
        except Conflict:
            continue
    raise LockError(
        f"No se pudo tomar el lock {name}: otra corrida lo modificó en {MAX_ATTEMPTS} intentos seguidos.",
        held=True,
    )


def renew(
    backend: LockBackend,
    name: str,
    holder: str,
    now_fn: Callable[[], datetime],
    dry_run: bool = False,
) -> LockRecord:
    """Extend the lease, only while this run is still the owner."""
    for _ in range(MAX_ATTEMPTS):
        now = now_fn()
        current = backend.read()
        if current is None or current.holder != holder:
            owner = "nadie" if current is None or is_free(current) else current.holder
            raise LockError(
                f"Se perdió el lock del despliegue: {name} ya no es de {holder} (dueño actual: {owner}).",
                lock_lost=True,
            )
        wanted = replace(current, renew_time=now)
        if dry_run:
            return wanted
        try:
            return backend.replace(wanted, current.version)
        except Conflict:
            continue
    raise LockError(
        f"No se pudo renovar el lock {name}: otra corrida lo modificó en {MAX_ATTEMPTS} intentos seguidos.",
        lock_lost=True,
    )


def release(backend: LockBackend, holder: str, dry_run: bool = False) -> bool:
    """Free the lease only when this run owns it. Return whether it was released."""
    current = backend.read()
    if current is None or current.holder != holder:
        return False
    if dry_run:
        return True
    try:
        backend.release(current)
    except Conflict:
        return False
    return True


# --- Kubernetes Lease backend -----------------------------------------------------------------------


class LeaseApi(Protocol):
    """The calls the Lease backend needs from the cluster."""

    def get(self) -> dict[str, Any] | None: ...

    def create(self, body: dict[str, Any]) -> dict[str, Any]: ...

    def replace(self, body: dict[str, Any]) -> dict[str, Any]: ...

    def delete(self, resource_version: str) -> None: ...

    def allowed(self, resource: str, verb: str) -> bool: ...


LEASE_VERBS = ("get", "create", "update", "delete")


def lease_to_record(lease: dict[str, Any]) -> LockRecord:
    """Read a Lease object as a LockRecord."""
    spec = lease.get("spec") or {}
    metadata = lease.get("metadata") or {}
    acquire_time = parse_time(spec.get("acquireTime"))
    renew_time = parse_time(spec.get("renewTime"))
    if acquire_time is None and renew_time is None:
        renew_time = parse_time(metadata.get("creationTimestamp"))
    return LockRecord(
        holder=str(spec.get("holderIdentity") or ""),
        duration=int(spec.get("leaseDurationSeconds") or 0),
        acquire_time=acquire_time,
        renew_time=renew_time,
        transitions=int(spec.get("leaseTransitions") or 0),
        version=str(metadata.get("resourceVersion") or ""),
    )


class LeaseBackend:
    """Lease of coordination.k8s.io/v1 in a namespace."""

    def __init__(self, api: LeaseApi, name: str, namespace: str) -> None:
        self.api = api
        self.name = name
        self.namespace = namespace

    def body(self, record: LockRecord, version: str | None = None) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "name": self.name,
            "namespace": self.namespace,
            "labels": {"app.kubernetes.io/managed-by": "deploy-lock"},
        }
        if version:
            metadata["resourceVersion"] = version
        spec: dict[str, Any] = {
            "holderIdentity": record.holder,
            "leaseDurationSeconds": record.duration,
            "leaseTransitions": record.transitions,
        }
        if record.acquire_time:
            spec["acquireTime"] = format_time(record.acquire_time)
        if record.renew_time:
            spec["renewTime"] = format_time(record.renew_time)
        return {
            "apiVersion": LEASE_API_VERSION,
            "kind": "Lease",
            "metadata": metadata,
            "spec": spec,
        }

    def read(self) -> LockRecord | None:
        lease = self.api.get()
        return None if lease is None else lease_to_record(lease)

    def create(self, record: LockRecord) -> LockRecord:
        return lease_to_record(self.api.create(self.body(record)))

    def replace(self, record: LockRecord, version: str) -> LockRecord:
        return lease_to_record(self.api.replace(self.body(record, version)))

    def release(self, record: LockRecord) -> None:
        self.api.delete(record.version)

    def check(self) -> list[str]:
        missing = [verb for verb in LEASE_VERBS if not self.api.allowed("leases", verb)]
        if not missing:
            return []
        return [
            f"Sin permiso para {', '.join(missing)} sobre leases de coordination.k8s.io en el namespace {self.namespace}."
        ]


class KubernetesLeaseApi:
    """LeaseApi on top of the kubernetes.core client (dynamic client of the kubernetes package)."""

    def __init__(self, client: Any, name: str, namespace: str) -> None:
        self.client = client
        self.name = name
        self.namespace = namespace
        self.resource = client.resource("Lease", LEASE_API_VERSION)

    @staticmethod
    def status(exc: Exception) -> int | None:
        value = getattr(exc, "status", None)
        return value if isinstance(value, int) else None

    def api_error(self, exc: Exception, action: str) -> LockError:
        status = self.status(exc)
        cause = (
            "revise los permisos"
            if status == 403
            else "revise el estado de la API"
            if status and status >= 500
            else "revise la conexión y la respuesta de la API"
        )
        return LockError(
            f"No se pudo {action} el Lease {self.name}: código {status or 'desconocido'}; {cause}."
        )

    def get(self) -> dict[str, Any] | None:
        try:
            result = self.client.get(
                self.resource, name=self.name, namespace=self.namespace
            )
        except Exception as exc:
            if self.status(exc) == 404:
                return None
            raise self.api_error(exc, "consultar") from exc
        return dict(result.to_dict())

    def create(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            result = self.client.create(self.resource, body, namespace=self.namespace)
        except Exception as exc:
            if self.status(exc) == 409:
                raise Conflict(str(exc)) from exc
            raise self.api_error(exc, "crear") from exc
        return dict(result.to_dict())

    def replace(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            result = self.client.replace(
                self.resource,
                body,
                name=self.name,
                namespace=self.namespace,
            )
        except Exception as exc:
            if self.status(exc) in (404, 409):
                raise Conflict(str(exc)) from exc
            raise self.api_error(exc, "actualizar") from exc
        return dict(result.to_dict())

    def delete(self, resource_version: str) -> None:
        options = {
            "apiVersion": "v1",
            "kind": "DeleteOptions",
            "preconditions": {"resourceVersion": resource_version},
        }
        try:
            self.client.delete(
                self.resource, name=self.name, namespace=self.namespace, body=options
            )
        except Exception as exc:
            if self.status(exc) in (404, 409):
                raise Conflict(str(exc)) from exc
            raise self.api_error(exc, "eliminar") from exc

    def allowed(self, resource: str, verb: str) -> bool:
        review = self.client.resource(
            "SelfSubjectAccessReview", "authorization.k8s.io/v1"
        )
        body = {
            "apiVersion": "authorization.k8s.io/v1",
            "kind": "SelfSubjectAccessReview",
            "spec": {
                "resourceAttributes": {
                    "namespace": self.namespace,
                    "group": "coordination.k8s.io",
                    "resource": resource,
                    "verb": verb,
                }
            },
        }
        result = self.client.create(review, body).to_dict()
        return bool((result.get("status") or {}).get("allowed"))


# --- shared volume backend --------------------------------------------------------------------------


class FileBackend:
    """Lock files <name>.lock.<generation>; the highest generation is the current lock."""

    def __init__(self, directory: str, name: str) -> None:
        self.directory = directory
        self.name = name
        self.pattern = re.compile(rf"^{re.escape(name)}\.lock\.(\d{{10}})$")

    def path(self, generation: int) -> str:
        return os.path.join(self.directory, f"{self.name}.lock.{generation:010d}")

    def generations(self) -> list[int]:
        try:
            names = os.listdir(self.directory)
        except OSError as exc:
            raise LockError(
                f"No se puede leer el directorio del lock {self.directory}: {exc.strerror}."
            ) from exc
        return sorted(int(m.group(1)) for n in names if (m := self.pattern.match(n)))

    def read(self) -> LockRecord | None:
        found = self.generations()
        if not found:
            return None
        latest = found[-1]
        path = self.path(latest)
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict):
                raise TypeError("no es un objeto JSON")
            return LockRecord(
                holder=str(data.get("holderIdentity") or ""),
                duration=int(data.get("leaseDurationSeconds") or 0),
                acquire_time=parse_time(data.get("acquireTime")),
                renew_time=parse_time(data.get("renewTime")),
                transitions=int(data.get("leaseTransitions") or 0),
                version=str(latest),
            )
        except (OSError, ValueError, TypeError) as exc:
            raise LockError(
                f"El archivo de lock {path} no se puede leer ({exc}); no se tomó nada. Revíselo o bórrelo a mano."
            ) from exc

    @staticmethod
    def serialize(record: LockRecord) -> str:
        data: dict[str, Any] = {
            "holderIdentity": record.holder,
            "leaseDurationSeconds": record.duration,
            "leaseTransitions": record.transitions,
        }
        if record.acquire_time:
            data["acquireTime"] = format_time(record.acquire_time)
        if record.renew_time:
            data["renewTime"] = format_time(record.renew_time)
        return json.dumps(data, sort_keys=True) + "\n"

    def publish(self, generation: int, record: LockRecord) -> LockRecord:
        """Write a complete temporary file and link it: the link fails if the generation exists."""
        target = self.path(generation)
        temp = os.path.join(self.directory, f".{self.name}.tmp.{uuid.uuid4().hex}")
        try:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(self.serialize(record))
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(temp, target)
            except FileExistsError as exc:
                if not os.path.samefile(temp, target):
                    raise Conflict(f"La generación {generation} ya existe.") from exc
            except OSError as exc:
                raise LockError(
                    f"El volumen no admite enlaces duros en {self.directory}: {exc.strerror}."
                ) from exc
        except OSError as exc:
            raise LockError(
                f"No se pudo escribir el lock en {self.directory}: {exc.strerror}."
            ) from exc
        finally:
            try:
                os.unlink(temp)
            except OSError:
                pass
        return replace(record, version=str(generation))

    def create(self, record: LockRecord) -> LockRecord:
        return self.publish(1, record)

    def replace(self, record: LockRecord, version: str) -> LockRecord:
        return self.publish(int(version) + 1, record)

    def release(self, record: LockRecord) -> None:
        free = LockRecord(
            "",
            record.duration,
            record.acquire_time,
            record.renew_time,
            record.transitions,
        )
        self.publish(int(record.version) + 1, free)

    def check(self) -> list[str]:
        problems: list[str] = []
        if not os.path.isdir(self.directory):
            return [
                f"El directorio del lock {self.directory} no existe o no es un directorio."
            ]
        probe = os.path.join(self.directory, f".{self.name}.probe.{uuid.uuid4().hex}")
        probe_link = probe + ".link"
        try:
            with open(probe, "w", encoding="utf-8") as handle:
                handle.write("probe\n")
            os.link(probe, probe_link)
        except OSError as exc:
            problems.append(
                f"No se puede escribir ni crear enlaces duros en {self.directory}: {exc.strerror}."
            )
        finally:
            for path in (probe_link, probe):
                try:
                    os.unlink(path)
                except OSError:
                    pass
        return problems


# --- module -----------------------------------------------------------------------------------------


def now_utc() -> datetime:
    return datetime.now(UTC)


def summarize(record: LockRecord) -> dict[str, Any]:
    limit = expires_at(record)
    return {
        "holder": record.holder,
        "lease_transitions": record.transitions,
        "resource_version": record.version,
        "acquire_time": format_time(record.acquire_time) if record.acquire_time else "",
        "renew_time": format_time(record.renew_time) if record.renew_time else "",
        "expires_at": format_time(limit) if limit else "",
    }


def validate_params(params: dict[str, Any]) -> list[str]:
    """Return what is wrong with the parameters (empty when valid)."""
    errors: list[str] = []
    action = params["action"]
    if not NAME_PATTERN.match(params["name"] or "") or len(params["name"]) > 63:
        errors.append(
            "name debe cumplir ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ y tener hasta 63 caracteres."
        )
    if params["backend"] == "lease" and not params.get("namespace"):
        errors.append("namespace es obligatorio con backend=lease.")
    if params["backend"] == "shared_volume" and not (
        params.get("dir") or ""
    ).startswith("/"):
        errors.append(
            "dir es obligatorio con backend=shared_volume y debe ser una ruta absoluta."
        )
    if action in ("acquire", "renew", "release") and not HOLDER_PATTERN.match(
        params.get("holder") or ""
    ):
        errors.append("holder debe cumplir ^[A-Za-z0-9_.:-]{1,128}$.")
    if (
        action == "acquire"
        and int(params.get("lease_duration_seconds") or 0) < MIN_DURATION_SECONDS
    ):
        errors.append(f"lease_duration_seconds debe ser {MIN_DURATION_SECONDS} o más.")
    return errors


def run(
    params: dict[str, Any],
    backend: LockBackend,
    check_mode: bool = False,
    now_fn: Callable[[], datetime] = now_utc,
) -> dict[str, Any]:
    """Run one action against a backend and return the module result."""
    action, name, holder = params["action"], params["name"], params.get("holder") or ""
    if action == "check":
        problems = backend.check()
        if problems:
            raise LockError(" ".join(problems))
        return {"changed": False, "problems": [], "holder": ""}
    if action == "acquire":
        record, previous = acquire(
            backend,
            name,
            holder,
            int(params["lease_duration_seconds"]),
            now_fn,
            check_mode,
        )
        return {
            "changed": not check_mode,
            "acquired": True,
            "previous_holder": previous,
            **summarize(record),
        }
    if action == "renew":
        record = renew(backend, name, holder, now_fn, check_mode)
        return {"changed": not check_mode, "acquired": True, **summarize(record)}
    released = release(backend, holder, check_mode)
    return {
        "changed": released and not check_mode,
        "released": released,
        "holder": holder,
    }


def build_backend(module: Any) -> LockBackend:
    """Create the store the parameters ask for."""
    params = module.params
    if params["backend"] == "shared_volume":
        return FileBackend(params["dir"], params["name"])
    module.requires("kubernetes")
    from ansible_collections.kubernetes.core.plugins.module_utils.k8s.client import (
        get_api_client,
    )

    client = get_api_client(module=module)
    return LeaseBackend(
        KubernetesLeaseApi(client, params["name"], params["namespace"]),
        params["name"],
        params["namespace"],
    )


def main() -> None:
    from ansible.module_utils.basic import AnsibleModule
    from ansible_collections.kubernetes.core.plugins.module_utils.args_common import (
        AUTH_ARG_SPEC,
    )
    from ansible_collections.kubernetes.core.plugins.module_utils.k8s.core import (
        AnsibleK8SModule,
    )

    spec: dict[str, Any] = {
        "action": {
            "type": "str",
            "required": True,
            "choices": ["acquire", "renew", "release", "check"],
        },
        "backend": {
            "type": "str",
            "default": "lease",
            "choices": ["lease", "shared_volume"],
        },
        "name": {"type": "str", "required": True},
        "namespace": {"type": "str"},
        "dir": {"type": "path"},
        "holder": {"type": "str"},
        "lease_duration_seconds": {"type": "int"},
    }
    module = AnsibleK8SModule(
        module_class=AnsibleModule,
        argument_spec={**AUTH_ARG_SPEC, **spec},
        supports_check_mode=True,
        check_k8s=False,
        check_pyyaml=False,
    )
    errors = validate_params(module.params)
    if errors:
        module.fail_json(msg=" ".join(errors))
    try:
        result = run(module.params, build_backend(module), module.check_mode)
    except LockError as exc:
        module.fail_json(msg=str(exc), held=exc.held, lock_lost=exc.lock_lost)
    module.exit_json(**result)


if __name__ == "__main__":
    main()
