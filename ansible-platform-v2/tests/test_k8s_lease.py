"""Exercise Kubernetes coordination with an optimistic in-memory API."""

import copy
import importlib.util
import sys
from datetime import timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

try:
    from kubernetes.client.exceptions import ApiException
except ModuleNotFoundError:
    # CI installs the v1 development requirements; model the optional EE client.
    class ApiException(Exception):  # type: ignore[no-redef]
        def __init__(self, status: int) -> None:
            self.status = status

    kubernetes = ModuleType("kubernetes")
    client = ModuleType("kubernetes.client")
    exceptions = ModuleType("kubernetes.client.exceptions")
    exceptions.ApiException = ApiException  # type: ignore[attr-defined]
    client.V1ObjectMeta = SimpleNamespace  # type: ignore[attr-defined]
    client.V1LeaseSpec = SimpleNamespace  # type: ignore[attr-defined]
    client.V1Lease = SimpleNamespace  # type: ignore[attr-defined]
    client.V1ConfigMap = SimpleNamespace  # type: ignore[attr-defined]
    kubernetes.client = client  # type: ignore[attr-defined]
    kubernetes.config = ModuleType("kubernetes.config")  # type: ignore[attr-defined]
    sys.modules.update(
        {
            "kubernetes": kubernetes,
            "kubernetes.client": client,
            "kubernetes.client.exceptions": exceptions,
        }
    )

spec = importlib.util.spec_from_file_location(
    "k8s_lease",
    Path(__file__).resolve().parents[1] / "roles/lock_ops/files/k8s_lease.py",
)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class Api:
    def __init__(self) -> None:
        self.objects: dict[str, Any] = {}
        self.version = 0

    def read(self, name: str, namespace: str) -> Any:
        if name not in self.objects:
            raise ApiException(status=404)
        return copy.deepcopy(self.objects[name])

    def create(self, namespace: str, body: Any) -> None:
        if body.metadata.name in self.objects:
            raise ApiException(status=409)
        self.save(body)

    def replace(self, name: str, namespace: str, body: Any) -> None:
        if (
            self.objects[name].metadata.resource_version
            != body.metadata.resource_version
        ):
            raise ApiException(status=409)
        self.save(body)

    def save(self, body: Any) -> None:
        self.version += 1
        body.metadata.resource_version = str(self.version)
        self.objects[body.metadata.name] = copy.deepcopy(body)

    read_namespaced_lease = read
    read_namespaced_config_map = read
    create_namespaced_lease = create
    create_namespaced_config_map = create
    replace_namespaced_lease = replace
    replace_namespaced_config_map = replace


@pytest.fixture
def backend() -> Any:
    api = Api()
    return module.LeaseBackend(
        {
            "key": "dev/app",
            "owner": "request",
            "backend": {"namespace": "locks", "ttl": 30},
            "wait_timeout": 0.02,
            "retry_interval": 0.001,
        },
        api,
        api,
    )


def test_acquire_and_release(backend: Any) -> None:
    assert backend.acquire() == "changed"
    assert backend.lease().spec.holder_identity == "request"
    assert backend.release("succeeded") == "changed"
    assert backend.request().data["status"] == "succeeded"
    assert backend.acquire() == "duplicate_succeeded"


def test_running_and_failed_retry(backend: Any) -> None:
    backend.acquire()
    with pytest.raises(RuntimeError, match="duplicate_running"):
        backend.acquire()
    backend.release("failed")
    assert backend.acquire() == "changed"


def test_busy_timeout_and_wait(backend: Any, monkeypatch: Any) -> None:
    backend.acquire()
    backend.owner = "other"
    backend.request_name = module.name("gp-request-", backend.owner)
    with pytest.raises(TimeoutError):
        backend.acquire()
    monkeypatch.setattr(
        module.time,
        "sleep",
        lambda _: backend.coordination.objects.pop(backend.lease_name),
    )
    assert backend.acquire() == "changed"


def test_expired_and_foreign_release(backend: Any) -> None:
    backend.acquire()
    backend.owner = "other"
    backend.request_name = module.name("gp-request-", backend.owner)
    assert backend.release("failed") == "unchanged"
    backend.coordination.objects[backend.lease_name].spec.renew_time -= timedelta(
        seconds=31
    )
    assert backend.acquire() == "changed"


def test_renew_and_parent_liveness(backend: Any) -> None:
    backend.acquire()
    before = backend.lease().spec.renew_time
    assert backend.renew()
    assert backend.lease().spec.renew_time > before
    assert not module.alive(99999999, "0")
    assert not module.alive(__import__("os").getpid(), "incorrect")
    backend.owner = "other"
    assert not backend.renew()


def test_renewer_stops_when_parent_dies(backend: Any, monkeypatch: Any) -> None:
    states = iter([True, False])
    monkeypatch.setattr(module, "alive", lambda *_: next(states))
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        backend, "renew", lambda: pytest.fail("renewed after parent died")
    )
    module.renew_loop(backend, 123, "1")


def test_create_race_rejects_loser_before_lease(backend: Any, monkeypatch: Any) -> None:
    loser = module.LeaseBackend(backend.p, backend.coordination, backend.core)
    create = backend.core.create_namespaced_config_map

    def competing_create(namespace: str, body: Any) -> None:
        create(namespace, body)
        with pytest.raises(RuntimeError, match="duplicate_running"):
            loser.acquire()
        assert loser.release("failed") == "unchanged"
        assert backend.lease() is None

    monkeypatch.setattr(backend.core, "create_namespaced_config_map", competing_create)
    assert backend.acquire() == "changed"
    assert loser.release("failed") == "unchanged"
    assert backend.request().data["status"] == "running"
    assert backend.lease().metadata.annotations["gp-attempt"] == backend.token


def test_abandoned_claim_recovery_is_conditional(backend: Any) -> None:
    backend.write_request("running")
    record = backend.core.objects[backend.request_name]
    record.data["updated_at"] = (module.now() - timedelta(seconds=31)).isoformat()
    replacement = module.LeaseBackend(backend.p, backend.coordination, backend.core)
    assert replacement.acquire() == "changed"
    assert backend.release("failed") == "unchanged"
    assert not backend.renew()
    assert replacement.request().data["token"] == replacement.token


def test_failed_retry_conflict_fails_closed(backend: Any, monkeypatch: Any) -> None:
    backend.write_request("failed")

    def conflict(*args: Any) -> None:
        raise ApiException(status=409)

    monkeypatch.setattr(backend.core, "replace_namespaced_config_map", conflict)
    with pytest.raises(RuntimeError, match="duplicate_running"):
        backend.acquire()
    assert backend.lease() is None


def test_create_api_error_fails_closed(backend: Any, monkeypatch: Any) -> None:
    def unavailable(*args: Any) -> None:
        raise ApiException(status=500)

    monkeypatch.setattr(backend.core, "create_namespaced_config_map", unavailable)
    with pytest.raises(ApiException):
        backend.acquire()
    assert backend.lease() is None


def test_duplicate_after_lease_create_cannot_close_winner(
    backend: Any, monkeypatch: Any
) -> None:
    loser = module.LeaseBackend(backend.p, backend.coordination, backend.core)
    create = backend.coordination.create_namespaced_lease

    def competing_create(namespace: str, body: Any) -> None:
        create(namespace, body)
        with pytest.raises(RuntimeError, match="duplicate_running"):
            loser.acquire()
        assert loser.release("failed") == "unchanged"
        assert backend.request().data["status"] == "running"
        assert backend.lease().metadata.annotations["gp-attempt"] == backend.token

    monkeypatch.setattr(
        backend.coordination, "create_namespaced_lease", competing_create
    )
    assert backend.acquire() == "changed"
    assert backend.release("succeeded") == "changed"
