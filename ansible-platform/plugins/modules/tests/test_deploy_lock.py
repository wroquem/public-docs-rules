"""Tests for the deploy_lock module: lease semantics against a simulated API and real files."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

spec = importlib.util.spec_from_file_location(
    "deploy_lock", Path(__file__).parents[1] / "deploy_lock.py"
)
assert spec and spec.loader
lock = importlib.util.module_from_spec(spec)
sys.modules["deploy_lock"] = lock
spec.loader.exec_module(lock)

T0 = datetime(2030, 1, 1, 12, 0, 0, tzinfo=UTC)


class Clock:
    """Controllable clock."""

    def __init__(self, start: datetime = T0) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class FakeLeaseApi:
    """Simulated coordination.k8s.io Lease endpoint with resourceVersion and 409 semantics."""

    def __init__(self) -> None:
        self.lease: dict[str, Any] | None = None
        self.version = 0
        self.denied: set[str] = set()
        self.calls: list[str] = []
        self.before_write: Any = None

    def _store(self, body: dict[str, Any]) -> dict[str, Any]:
        self.version += 1
        stored = deepcopy(body)
        stored["metadata"]["resourceVersion"] = str(self.version)
        self.lease = stored
        return deepcopy(stored)

    def get(self) -> dict[str, Any] | None:
        self.calls.append("get")
        return deepcopy(self.lease)

    def create(self, body: dict[str, Any]) -> dict[str, Any]:
        self.calls.append("create")
        if self.before_write:
            self.before_write()
        if self.lease is not None:
            raise lock.Conflict("AlreadyExists")
        assert "resourceVersion" not in body["metadata"]
        return self._store(body)

    def replace(self, body: dict[str, Any]) -> dict[str, Any]:
        self.calls.append("replace")
        if self.before_write:
            self.before_write()
        if (
            self.lease is None
            or body["metadata"].get("resourceVersion")
            != self.lease["metadata"]["resourceVersion"]
        ):
            raise lock.Conflict("the object has been modified")
        return self._store(body)

    def delete(self, resource_version: str) -> None:
        self.calls.append("delete")
        if (
            self.lease is None
            or self.lease["metadata"]["resourceVersion"] != resource_version
        ):
            raise lock.Conflict("precondition failed")
        self.lease = None

    def allowed(self, resource: str, verb: str) -> bool:
        assert resource == "leases"
        return verb not in self.denied


def lease_backend(api: FakeLeaseApi | None = None) -> tuple[Any, FakeLeaseApi]:
    api = api or FakeLeaseApi()
    return lock.LeaseBackend(api, "app-demo-deploy", "demo"), api


def take(backend: Any, holder: str, clock: Clock, duration: int = 900) -> Any:
    record, _ = lock.acquire(backend, "app-demo-deploy", holder, duration, clock)
    return record


# --- pure decisions ---------------------------------------------------------------------------------


def test_parse_and_format_time_round_trip() -> None:
    text = lock.format_time(T0)
    assert text == "2030-01-01T12:00:00.000000Z"
    assert lock.parse_time(text) == T0
    assert lock.parse_time("2030-01-01T12:00:00Z") == T0
    assert lock.parse_time("2030-01-01T14:00:00+02:00") == T0
    assert lock.parse_time("") is None
    assert lock.parse_time("no") is None
    assert lock.parse_time(None) is None


def test_expiry_is_renew_time_plus_duration() -> None:
    record = lock.LockRecord("a", 60, T0, T0 + timedelta(seconds=30), 0)
    assert lock.expires_at(record) == T0 + timedelta(seconds=90)
    assert not lock.is_expired(record, T0 + timedelta(seconds=89))
    assert lock.is_expired(record, T0 + timedelta(seconds=91))


def test_expiry_falls_back_to_acquire_time_and_free_or_unknown_is_expired() -> None:
    assert lock.expires_at(lock.LockRecord("a", 60, T0, None, 0)) == T0 + timedelta(
        seconds=60
    )
    assert lock.is_expired(lock.LockRecord("", 60, T0, T0, 0), T0)
    assert lock.is_expired(lock.LockRecord("a", 60, None, None, 0), T0)


def test_lease_without_times_uses_creation_timestamp() -> None:
    record = lock.lease_to_record(
        {
            "metadata": {
                "resourceVersion": "7",
                "creationTimestamp": "2030-01-01T12:00:00Z",
            },
            "spec": {"holderIdentity": "x", "leaseDurationSeconds": 60},
        }
    )
    assert record.renew_time == T0
    assert record.version == "7"
    assert not lock.is_expired(record, T0 + timedelta(seconds=30))


# --- lease: acquire ---------------------------------------------------------------------------------


def test_acquire_creates_the_lease_with_all_fields() -> None:
    backend, api = lease_backend()
    record, previous = lock.acquire(backend, "n", "job-1-aaaa", 900, Clock())
    assert previous == ""
    assert record.holder == "job-1-aaaa"
    spec_ = api.lease["spec"]
    assert spec_["holderIdentity"] == "job-1-aaaa"
    assert spec_["leaseDurationSeconds"] == 900
    assert spec_["acquireTime"] == lock.format_time(T0)
    assert spec_["renewTime"] == lock.format_time(T0)
    assert spec_["leaseTransitions"] == 0
    assert (
        api.lease["kind"] == "Lease"
        and api.lease["apiVersion"] == "coordination.k8s.io/v1"
    )
    assert api.calls == ["get", "create"]


def test_acquire_fails_when_another_owner_is_valid_without_waiting() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock)
    clock.advance(100)
    with pytest.raises(lock.LockError) as error:
        take(backend, "job-2-bbbb", clock)
    assert error.value.held and not error.value.lock_lost
    message = str(error.value)
    assert message.startswith("Hay otro despliegue en curso")
    assert "job-1-aaaa" in message and "vence en 800 s" in message
    assert api.calls.count("replace") == 0 and api.calls.count("create") == 1


def test_acquire_by_the_same_holder_is_rejected_while_valid() -> None:
    backend, _ = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock)
    with pytest.raises(lock.LockError) as error:
        take(backend, "job-1-aaaa", clock)
    assert "único por corrida" in str(error.value)


def test_acquire_takes_an_expired_lease_with_the_version_read() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock, duration=60)
    clock.advance(61)
    record, previous = lock.acquire(backend, "n", "job-2-bbbb", 900, clock)
    assert previous == "job-1-aaaa"
    assert record.holder == "job-2-bbbb"
    assert api.lease["spec"]["leaseTransitions"] == 1
    assert api.lease["spec"]["acquireTime"] == lock.format_time(clock.now)
    assert api.calls[-1] == "replace"


def test_expired_lease_is_still_valid_exactly_at_the_limit() -> None:
    backend, _ = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock, duration=60)
    clock.advance(60)
    with pytest.raises(lock.LockError):
        take(backend, "job-2-bbbb", clock)


def test_acquire_takes_a_released_lease() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock)
    api.lease["spec"]["holderIdentity"] = ""
    record = take(backend, "job-2-bbbb", clock)
    assert record.holder == "job-2-bbbb"


def test_two_concurrent_acquirers_on_a_missing_lease_only_one_wins() -> None:
    backend_a, api = lease_backend()
    backend_b, _ = lease_backend(api)
    clock = Clock()
    outcomes: dict[str, str] = {}

    def b_creates_first() -> None:
        api.before_write = None
        outcomes["b"] = take(backend_b, "job-b", clock).holder

    api.before_write = b_creates_first
    with pytest.raises(lock.LockError) as error:
        take(backend_a, "job-a", clock)
    assert error.value.held
    assert outcomes == {"b": "job-b"}
    assert api.lease["spec"]["holderIdentity"] == "job-b"


def test_two_concurrent_takeovers_of_an_expired_lease_only_one_wins() -> None:
    backend_a, api = lease_backend()
    backend_b, _ = lease_backend(api)
    clock = Clock()
    take(backend_a, "job-old", clock, duration=60)
    clock.advance(120)
    outcomes: dict[str, str] = {}

    def b_takes_first() -> None:
        api.before_write = None
        outcomes["b"] = take(backend_b, "job-b", clock).holder

    api.before_write = b_takes_first
    with pytest.raises(lock.LockError) as error:
        take(backend_a, "job-a", clock)
    assert error.value.held
    assert outcomes == {"b": "job-b"}
    assert api.lease["spec"]["holderIdentity"] == "job-b"
    assert api.lease["spec"]["leaseTransitions"] == 1


def test_takeover_never_overwrites_a_lease_renewed_after_it_was_read() -> None:
    backend_a, api = lease_backend()
    backend_o, _ = lease_backend(api)
    clock = Clock()
    take(backend_o, "job-old", clock, duration=60)
    clock.advance(120)

    def owner_renews() -> None:
        api.before_write = None
        lock.renew(backend_o, "n", "job-old", clock)

    api.before_write = owner_renews
    with pytest.raises(lock.LockError) as error:
        take(backend_a, "job-a", clock)
    assert error.value.held
    assert api.lease["spec"]["holderIdentity"] == "job-old"


def test_acquire_gives_up_after_repeated_conflicts() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-old", clock, duration=60)
    clock.advance(120)

    def always_conflict() -> None:
        api.version += 1
        api.lease["metadata"]["resourceVersion"] = str(api.version)

    api.before_write = always_conflict
    with pytest.raises(lock.LockError) as error:
        take(backend, "job-a", clock)
    assert "intentos seguidos" in str(error.value)


def test_acquire_in_check_mode_does_not_write() -> None:
    backend, api = lease_backend()
    lock.acquire(backend, "n", "job-1", 900, Clock(), dry_run=True)
    assert api.lease is None and api.calls == ["get"]


# --- lease: renew and release -----------------------------------------------------------------------


def test_renew_extends_the_lease_for_the_owner_only() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock, duration=60)
    clock.advance(50)
    record = lock.renew(backend, "n", "job-1-aaaa", clock)
    assert record.renew_time == clock.now
    assert api.lease["spec"]["renewTime"] == lock.format_time(clock.now)
    assert api.lease["spec"]["acquireTime"] == lock.format_time(T0)
    clock.advance(50)
    with pytest.raises(lock.LockError):
        take(backend, "job-2-bbbb", clock)


def test_renew_fails_when_the_lease_has_another_owner() -> None:
    backend, _ = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock, duration=60)
    clock.advance(61)
    take(backend, "job-2-bbbb", clock)
    with pytest.raises(lock.LockError) as error:
        lock.renew(backend, "app", "job-1-aaaa", clock)
    assert error.value.lock_lost and not error.value.held
    assert "Se perdió el lock del despliegue" in str(
        error.value
    ) and "job-2-bbbb" in str(error.value)


def test_renew_fails_when_the_lease_disappeared() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock)
    api.lease = None
    with pytest.raises(lock.LockError) as error:
        lock.renew(backend, "app", "job-1-aaaa", clock)
    assert error.value.lock_lost


def test_renew_retries_after_a_conflict_while_still_the_owner() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock)
    bumped = []

    def touch() -> None:
        if not bumped:
            bumped.append(1)
            api.version += 1
            api.lease["metadata"]["resourceVersion"] = str(api.version)

    api.before_write = touch
    record = lock.renew(backend, "app", "job-1-aaaa", clock)
    assert record.holder == "job-1-aaaa"
    assert api.calls.count("replace") == 2


def test_renew_in_check_mode_does_not_write() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1", clock)
    before = deepcopy(api.lease)
    clock.advance(10)
    lock.renew(backend, "n", "job-1", clock, dry_run=True)
    assert api.lease == before


def test_release_deletes_only_the_lease_of_the_owner() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock)
    assert lock.release(backend, "job-2-bbbb") is False
    assert api.lease is not None
    assert lock.release(backend, "job-1-aaaa") is True
    assert api.lease is None
    assert lock.release(backend, "job-1-aaaa") is False


def test_release_does_not_delete_a_lease_taken_over_meanwhile() -> None:
    backend, api = lease_backend()
    clock = Clock()
    take(backend, "job-1-aaaa", clock, duration=60)
    real_delete = api.delete

    def delete_after_takeover(resource_version: str) -> None:
        clock.advance(61)
        take(backend, "job-2-bbbb", clock)
        real_delete(resource_version)

    api.delete = delete_after_takeover  # type: ignore[method-assign]
    assert lock.release(backend, "job-1-aaaa") is False
    assert api.lease["spec"]["holderIdentity"] == "job-2-bbbb"


# --- lease: access check ----------------------------------------------------------------------------


def test_check_reports_missing_verbs() -> None:
    backend, api = lease_backend()
    assert backend.check() == []
    api.denied = {"update", "delete"}
    problems = backend.check()
    assert len(problems) == 1
    assert "update, delete" in problems[0] and "demo" in problems[0]


# --- kubernetes client adapter ----------------------------------------------------------------------


class ApiException(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"status {status}")
        self.status = status


class Result:
    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data

    def to_dict(self) -> dict[str, Any]:
        return self.data


class FakeDynamicClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.raises: dict[str, int] = {}
        self.review_allowed = True

    def resource(self, kind: str, api_version: str) -> tuple[str, str]:
        return (kind, api_version)

    def _maybe_raise(self, verb: str) -> None:
        if verb in self.raises:
            raise ApiException(self.raises[verb])

    def get(self, resource: Any, **params: Any) -> Result:
        self.calls.append(("get", params))
        self._maybe_raise("get")
        return Result(
            {"metadata": {"resourceVersion": "3"}, "spec": {"holderIdentity": "x"}}
        )

    def create(self, resource: Any, body: dict[str, Any], **params: Any) -> Result:
        self.calls.append(("create", {"resource": resource, **params}))
        self._maybe_raise("create")
        if resource[0] == "SelfSubjectAccessReview":
            return Result({"status": {"allowed": self.review_allowed}, "body": body})
        return Result(body)

    def replace(self, resource: Any, body: dict[str, Any], **params: Any) -> Result:
        self.calls.append(("replace", params))
        self._maybe_raise("replace")
        return Result(body)

    def delete(self, resource: Any, **params: Any) -> Result:
        self.calls.append(("delete", params))
        self._maybe_raise("delete")
        return Result({})


def test_kubernetes_adapter_maps_http_statuses() -> None:
    client = FakeDynamicClient()
    api = lock.KubernetesLeaseApi(client, "n", "demo")
    assert client.resource("Lease", "coordination.k8s.io/v1") == api.resource
    assert api.get()["metadata"]["resourceVersion"] == "3"
    client.raises["get"] = 404
    assert api.get() is None
    client.raises["get"] = 403
    with pytest.raises(lock.LockError, match="403.*permisos"):
        api.get()
    client.raises["create"] = 409
    with pytest.raises(lock.Conflict):
        api.create({"metadata": {}})
    client.raises["replace"] = 409
    with pytest.raises(lock.Conflict):
        api.replace({"metadata": {}})
    client.raises["delete"] = 404
    with pytest.raises(lock.Conflict):
        api.delete("3")
    client.raises["create"] = 500
    with pytest.raises(lock.LockError, match="500.*API"):
        api.create({"metadata": {}})


def test_kubernetes_adapter_sends_the_resource_version_precondition_and_namespace() -> (
    None
):
    client = FakeDynamicClient()
    api = lock.KubernetesLeaseApi(client, "n", "demo")
    api.delete("12")
    verb, params = client.calls[-1]
    assert verb == "delete"
    assert params["namespace"] == "demo" and params["name"] == "n"
    assert params["body"]["preconditions"] == {"resourceVersion": "12"}
    api.replace({"metadata": {"resourceVersion": "12"}})
    assert client.calls[-1][1]["namespace"] == "demo"


def test_kubernetes_adapter_access_review() -> None:
    client = FakeDynamicClient()
    api = lock.KubernetesLeaseApi(client, "n", "demo")
    assert api.allowed("leases", "update") is True
    client.review_allowed = False
    assert api.allowed("leases", "update") is False


# --- shared volume ----------------------------------------------------------------------------------


def file_backend(path: Path) -> Any:
    return lock.FileBackend(str(path), "app-demo-deploy")


def test_file_acquire_publishes_generation_one(tmp_path: Path) -> None:
    backend = file_backend(tmp_path)
    clock = Clock()
    record = take(backend, "job-1-aaaa", clock)
    assert record.version == "1"
    data = json.loads((tmp_path / "app-demo-deploy.lock.0000000001").read_text())
    assert data["holderIdentity"] == "job-1-aaaa"
    assert data["leaseDurationSeconds"] == 900
    assert data["leaseTransitions"] == 0
    assert [p.name for p in tmp_path.iterdir()] == ["app-demo-deploy.lock.0000000001"]


def test_file_conflict_and_expiry(tmp_path: Path) -> None:
    backend = file_backend(tmp_path)
    clock = Clock()
    take(backend, "job-1-aaaa", clock, duration=60)
    with pytest.raises(lock.LockError) as error:
        take(backend, "job-2-bbbb", clock)
    assert error.value.held and "Hay otro despliegue en curso" in str(error.value)
    clock.advance(61)
    record = take(backend, "job-2-bbbb", clock)
    assert record.version == "2" and record.transitions == 1
    assert backend.read().holder == "job-2-bbbb"


def test_file_renew_and_release_by_owner(tmp_path: Path) -> None:
    backend = file_backend(tmp_path)
    clock = Clock()
    take(backend, "job-1-aaaa", clock, duration=60)
    clock.advance(30)
    renewed = lock.renew(backend, "n", "job-1-aaaa", clock)
    assert renewed.version == "2" and renewed.renew_time == clock.now
    assert lock.release(backend, "job-2-bbbb") is False
    assert lock.release(backend, "job-1-aaaa") is True
    assert backend.read().holder == ""
    assert take(backend, "job-3-cccc", clock).version == "4"


def test_file_renew_fails_after_takeover(tmp_path: Path) -> None:
    backend = file_backend(tmp_path)
    clock = Clock()
    take(backend, "job-1-aaaa", clock, duration=60)
    clock.advance(61)
    take(backend, "job-2-bbbb", clock)
    with pytest.raises(lock.LockError) as error:
        lock.renew(backend, "n", "job-1-aaaa", clock)
    assert error.value.lock_lost


def test_file_publish_is_exclusive_per_generation(tmp_path: Path) -> None:
    backend = file_backend(tmp_path)
    record = lock.LockRecord("a", 60, T0, T0, 0)
    backend.publish(1, record)
    with pytest.raises(lock.Conflict):
        backend.publish(1, lock.LockRecord("b", 60, T0, T0, 0))
    assert backend.read().holder == "a"


def test_file_keeps_all_generations(tmp_path: Path) -> None:
    backend = file_backend(tmp_path)
    clock = Clock()
    take(backend, "job-0", clock, duration=60)
    for i in range(1, 7):
        clock.advance(1)
        lock.renew(backend, "n", "job-0", clock)
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == [f"app-demo-deploy.lock.{n:010d}" for n in range(1, 8)]


def test_file_concurrent_acquirers_only_one_wins(tmp_path: Path) -> None:
    clock = Clock()
    barrier = threading.Barrier(8)
    results: list[str] = []
    guard = threading.Lock()

    def worker(index: int) -> None:
        backend = file_backend(tmp_path)
        barrier.wait()
        try:
            take(backend, f"job-{index}", clock)
            outcome = f"won-{index}"
        except lock.LockError:
            outcome = "held"
        with guard:
            results.append(outcome)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    winners = [r for r in results if r.startswith("won")]
    assert len(winners) == 1 and results.count("held") == 7
    assert file_backend(tmp_path).read().holder == f"job-{winners[0].split('-')[1]}"


def test_file_concurrent_takeovers_of_an_expired_lock_only_one_wins(
    tmp_path: Path,
) -> None:
    clock = Clock()
    take(file_backend(tmp_path), "job-old", clock, duration=60)
    clock.advance(120)
    barrier = threading.Barrier(8)
    results: list[str] = []
    guard = threading.Lock()

    def worker(index: int) -> None:
        barrier.wait()
        try:
            take(file_backend(tmp_path), f"job-{index}", clock)
            outcome = "won"
        except lock.LockError:
            outcome = "held"
        with guard:
            results.append(outcome)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count("won") == 1 and results.count("held") == 7


def test_file_corrupt_lock_is_not_taken(tmp_path: Path) -> None:
    (tmp_path / "app-demo-deploy.lock.0000000001").write_text("{not json")
    with pytest.raises(lock.LockError) as error:
        take(file_backend(tmp_path), "job-1", Clock())
    assert "no se puede leer" in str(error.value)


def test_file_ignores_files_of_other_locks(tmp_path: Path) -> None:
    other = lock.FileBackend(str(tmp_path), "otra-app")
    take(other, "job-x", Clock())
    assert file_backend(tmp_path).read() is None


def test_file_check_requires_an_existing_writable_directory(tmp_path: Path) -> None:
    assert file_backend(tmp_path).check() == []
    assert list(tmp_path.iterdir()) == []
    problems = file_backend(tmp_path / "missing").check()
    assert problems and "no existe" in problems[0]


# --- parameters and run ----------------------------------------------------------------------------


def params(**changes: Any) -> dict[str, Any]:
    base = {
        "action": "acquire",
        "backend": "lease",
        "name": "app-demo-deploy",
        "namespace": "demo",
        "dir": None,
        "holder": "job-1-ab12cd34",
        "lease_duration_seconds": 900,
    }
    base.update(changes)
    return base


def test_validate_params() -> None:
    assert lock.validate_params(params()) == []
    assert lock.validate_params(params(name="Bad_Name"))
    assert lock.validate_params(params(namespace=None))
    assert lock.validate_params(params(backend="shared_volume", dir="relative"))
    assert lock.validate_params(params(backend="shared_volume", dir="/mnt/locks")) == []
    assert lock.validate_params(params(holder="mal holder"))
    assert lock.validate_params(params(lease_duration_seconds=10))
    assert (
        lock.validate_params(params(action="renew", lease_duration_seconds=None)) == []
    )
    assert (
        lock.validate_params(
            params(action="check", holder=None, lease_duration_seconds=None)
        )
        == []
    )


def test_run_acquire_renew_release_results() -> None:
    backend, api = lease_backend()
    clock = Clock()
    acquired = lock.run(params(), backend, now_fn=clock)
    assert acquired["acquired"] is True and acquired["changed"] is True
    assert (
        acquired["holder"] == "job-1-ab12cd34"
        and acquired["expires_at"] == "2030-01-01T12:15:00.000000Z"
    )
    clock.advance(10)
    renewed = lock.run(params(action="renew"), backend, now_fn=clock)
    assert (
        renewed["acquired"] is True
        and renewed["expires_at"] == "2030-01-01T12:15:10.000000Z"
    )
    released = lock.run(params(action="release"), backend, now_fn=clock)
    assert released == {"changed": True, "released": True, "holder": "job-1-ab12cd34"}
    assert api.lease is None
    again = lock.run(params(action="release"), backend, now_fn=clock)
    assert again["released"] is False and again["changed"] is False


def test_run_check_fails_with_the_problems() -> None:
    backend, api = lease_backend()
    assert lock.run(params(action="check"), backend)["problems"] == []
    api.denied = {"create"}
    with pytest.raises(lock.LockError) as error:
        lock.run(params(action="check"), backend)
    assert "create" in str(error.value)


def test_run_in_check_mode_reports_without_changing() -> None:
    backend, api = lease_backend()
    result = lock.run(params(), backend, check_mode=True, now_fn=Clock())
    assert result["changed"] is False and api.lease is None


def test_module_documentation_is_valid_yaml() -> None:
    import yaml

    doc = yaml.safe_load(lock.DOCUMENTATION)
    assert doc["module"] == "deploy_lock"
    assert set(doc["options"]["action"]["choices"]) == {
        "acquire",
        "renew",
        "release",
        "check",
    }
    yaml.safe_load(lock.EXAMPLES)
    yaml.safe_load(lock.RETURN)


@pytest.mark.parametrize("verb", ["get", "create", "replace", "delete"])
@pytest.mark.parametrize("status", [403, 500])
def test_api_errors_report_status_and_cause(verb: str, status: int) -> None:
    client = FakeDynamicClient()
    client.raises[verb] = status
    api = lock.KubernetesLeaseApi(client, "n", "demo")
    calls = {
        "get": lambda: api.get(),
        "create": lambda: api.create({}),
        "replace": lambda: api.replace({}),
        "delete": lambda: api.delete("1"),
    }
    with pytest.raises(
        lock.LockError, match=f"{status}.*{'permisos' if status == 403 else 'API'}"
    ):
        calls[verb]()


def test_file_link_retransmission_accepts_same_inode(
    tmp_path: Path, monkeypatch: Any
) -> None:
    backend = file_backend(tmp_path)
    original = os.link

    def retransmitted(source: str, target: str) -> None:
        original(source, target)
        raise FileExistsError()

    monkeypatch.setattr(os, "link", retransmitted)
    record = lock.new_record("job-1", 60, T0, None)
    assert backend.create(record).version == "1"
