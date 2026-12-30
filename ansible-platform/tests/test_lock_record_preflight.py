"""Run lock_ops, preflight and deploy_record for real (ansible-playbook) against a shared volume and a simulated API.

The tests that talk to Kubernetes use tests/fake_kube_api.py and the kubernetes Python client that the
Execution Environment image carries; they are skipped when that client is not installed.
"""

from __future__ import annotations

import datetime
import http.server
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent))
from fake_kube_api import FakeKubeApi

ROOT = Path(__file__).parents[1]
ANSIBLE = shutil.which(
    "ansible-playbook",
    path=str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""),
)

pytestmark = pytest.mark.skipif(
    ANSIBLE is None, reason="ansible-playbook no está instalado"
)
needs_kubernetes = pytest.mark.skipif(
    importlib.util.find_spec("kubernetes") is None,
    reason="el cliente Python kubernetes no está instalado",
)

LEASE = {
    "lock_ops_backend": "lease",
    "lock_ops_name": "app-demo-deploy",
    "lock_ops_namespace": "demo",
}


def run_tasks(
    tmp_path: Path, tasks: list[dict[str, Any]], extra: dict[str, Any] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run tasks in a play on localhost and return the process."""
    play = [{"hosts": "localhost", "gather_facts": False, "tasks": tasks}]
    playbook = tmp_path / f"play-{len(list(tmp_path.glob('play-*.yml')))}.yml"
    playbook.write_text(yaml.safe_dump(play))
    env = {
        **os.environ,
        "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_FORCE_COLOR": "0",
    }
    assert ANSIBLE
    command = [ANSIBLE, "-i", "localhost,", "-c", "local", str(playbook)]
    if extra:
        command += ["-e", json.dumps(extra)]
    return subprocess.run(
        command, cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )


def role(name: str, entry: str, **variables: Any) -> dict[str, Any]:
    return {
        "name": f"{name}.{entry}",
        "ansible.builtin.include_role": {"name": name, "tasks_from": entry},
        "vars": variables,
    }


def attempt(task: dict[str, Any], show: str = "") -> list[dict[str, Any]]:
    """Wrap a task in block/rescue so the play goes on and the failure message is printed."""
    return [
        {
            "block": [task],
            "rescue": [
                {
                    "ansible.builtin.debug": {
                        "msg": "FALLO: {{ ansible_failed_result.msg }}" + show
                    }
                }
            ],
        }
    ]


def conn(api: FakeKubeApi) -> dict[str, str]:
    return {"host": api.url, "api_key": "dummy-token-value"}


@pytest.fixture
def api() -> Any:
    server = FakeKubeApi().start()
    yield server
    server.stop()


# --- shared volume lock (real files, no cluster needed) -----------------------------------------------


def test_shared_volume_lock_flow(tmp_path: Path) -> None:
    base = {
        "lock_ops_backend": "shared_volume",
        "lock_ops_name": "app-demo-deploy",
        "lock_ops_dir": str(tmp_path),
    }
    a = {
        **base,
        "lock_ops_holder": "job-1-aaaaaaaa",
        "lock_ops_lease_duration_seconds": 60,
    }
    b = {
        **base,
        "lock_ops_holder": "job-2-bbbbbbbb",
        "lock_ops_lease_duration_seconds": 60,
    }
    tasks = [
        role("lock_ops", "acquire", **a),
        *attempt(role("lock_ops", "acquire", **b)),
        role(
            "lock_ops",
            "renew",
            **{k: v for k, v in a.items() if k != "lock_ops_lease_duration_seconds"},
        ),
        *attempt(
            role(
                "lock_ops",
                "renew",
                **{
                    k: v for k, v in b.items() if k != "lock_ops_lease_duration_seconds"
                },
            )
        ),
        role(
            "lock_ops",
            "release",
            **{k: v for k, v in b.items() if k != "lock_ops_lease_duration_seconds"},
        ),
        {"ansible.builtin.debug": {"msg": "b-released={{ lock_ops_released }}"}},
        role(
            "lock_ops",
            "release",
            **{k: v for k, v in a.items() if k != "lock_ops_lease_duration_seconds"},
        ),
        {"ansible.builtin.debug": {"msg": "a-released={{ lock_ops_released }}"}},
    ]
    result = run_tasks(tmp_path, tasks)
    assert result.returncode == 0, result.stdout
    out = result.stdout
    assert (
        "FALLO: Hay otro despliegue en curso: el lock app-demo-deploy lo tiene job-1-aaaaaaaa"
        in out
    )
    assert "FALLO: Se perdió el lock del despliegue" in out
    assert "b-released=False" in out and "a-released=True" in out
    newest = max(tmp_path.glob("app-demo-deploy.lock.*"))
    assert json.loads(newest.read_text())["holderIdentity"] == ""


def test_shared_volume_rejects_delayed_writer_after_many_generations(
    tmp_path: Path,
) -> None:
    spec = importlib.util.spec_from_file_location(
        "deploy_lock", ROOT / "plugins/modules/deploy_lock.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["deploy_lock"] = module
    spec.loader.exec_module(module)
    backend = module.FileBackend(str(tmp_path), "app")
    record = module.LockRecord("job-a", 60, None, None, 0)
    current = backend.create(record)
    stale_version = current.version
    for _ in range(5):
        current = backend.replace(record, current.version)
    with pytest.raises(module.Conflict):
        backend.replace(record, stale_version)
    assert backend.read().version == current.version


def test_shared_volume_expired_lock_is_taken_over(tmp_path: Path) -> None:
    seed = {
        "holderIdentity": "job-old",
        "leaseDurationSeconds": 60,
        "renewTime": "2020-01-01T00:00:00.000000Z",
        "acquireTime": "2020-01-01T00:00:00.000000Z",
        "leaseTransitions": 3,
    }
    (tmp_path / "app-demo-deploy.lock.0000000007").write_text(json.dumps(seed))
    task = role(
        "lock_ops",
        "acquire",
        lock_ops_backend="shared_volume",
        lock_ops_name="app-demo-deploy",
        lock_ops_dir=str(tmp_path),
        lock_ops_holder="job-new",
        lock_ops_lease_duration_seconds=60,
    )
    assert run_tasks(tmp_path, [task]).returncode == 0
    data = json.loads((tmp_path / "app-demo-deploy.lock.0000000008").read_text())
    assert data["holderIdentity"] == "job-new" and data["leaseTransitions"] == 4


def test_lock_ops_rejects_invalid_input(tmp_path: Path) -> None:
    task = role(
        "lock_ops",
        "acquire",
        lock_ops_backend="shared_volume",
        lock_ops_name="Nombre Malo",
        lock_ops_dir=str(tmp_path),
        lock_ops_holder="job-1",
        lock_ops_lease_duration_seconds=60,
    )
    result = run_tasks(tmp_path, [task])
    assert result.returncode != 0 and "lock_ops_name" in result.stdout
    task = role(
        "lock_ops",
        "acquire",
        lock_ops_backend="shared_volume",
        lock_ops_name="app",
        lock_ops_dir="relativo",
        lock_ops_holder="job-1",
        lock_ops_lease_duration_seconds=60,
    )
    assert run_tasks(tmp_path, [task]).returncode != 0
    task = role(
        "lock_ops",
        "acquire",
        lock_ops_backend="shared_volume",
        lock_ops_name="app",
        lock_ops_dir=str(tmp_path),
        lock_ops_holder="job-1",
        lock_ops_lease_duration_seconds=5,
    )
    assert run_tasks(tmp_path, [task]).returncode != 0


# --- preflight: volumes -------------------------------------------------------------------------------


def preflight_lock_volume(path: str) -> dict[str, Any]:
    return role(
        "preflight",
        "lock",
        preflight_lock_backend="shared_volume",
        preflight_lock_name="app-demo-deploy",
        preflight_lock_dir=path,
        preflight_lock_duration_seconds=900,
        preflight_lock_min_duration_seconds=600,
    )


@pytest.mark.parametrize(
    "path",
    ["/tmp", "/var/tmp", "/dev/shm", "/run", "/runner/project", "/home/runner/locks"],
)
def test_preflight_lock_rejects_ephemeral_paths(tmp_path: Path, path: str) -> None:
    if not Path(path).is_dir():
        pytest.skip(f"{path} no existe en este sistema")
    result = run_tasks(tmp_path, [preflight_lock_volume(path)])
    assert result.returncode != 0
    assert "efímera" in result.stdout


def test_preflight_lock_rejects_the_work_dir_and_missing_or_relative_paths(
    tmp_path: Path,
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    task = preflight_lock_volume(str(work))
    task["vars"]["preflight_ephemeral_paths"] = [str(work)]
    result = run_tasks(tmp_path, [task])
    assert result.returncode != 0 and "efímera" in result.stdout
    missing = run_tasks(tmp_path, [preflight_lock_volume(str(tmp_path / "no-existe"))])
    assert missing.returncode != 0 and "no existe" in missing.stdout
    relative = run_tasks(tmp_path, [preflight_lock_volume("relativo/dir")])
    assert relative.returncode != 0 and "absoluta" in relative.stdout


def real_persistent_mount() -> str | None:
    """A writable directory on a non-ephemeral mount of this machine, if there is one."""
    spec = importlib.util.spec_from_file_location(
        "storage_volume", ROOT / "roles/preflight/filter_plugins/storage_volume.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["storage_volume"] = module
    spec.loader.exec_module(module)
    ephemeral = ["/tmp", "/var/tmp", "/dev/shm", "/run", "/runner", "/home/runner"]
    for mount_point, fstype in module.parse_mountinfo(
        Path("/proc/self/mountinfo").read_text()
    ):
        if (
            mount_point == "/"
            or fstype in module.EPHEMERAL_FILESYSTEMS
            or not os.access(mount_point, os.W_OK)
        ):
            continue
        if (
            any(module.is_under(mount_point, base) for base in ephemeral)
            or not Path(mount_point).is_dir()
        ):
            continue
        try:
            with tempfile.TemporaryDirectory(
                prefix=".mount-probe-", dir=mount_point
            ) as probe:
                source = Path(probe) / "source"
                source.write_text("probe")
                os.link(source, Path(probe) / "link")
        except OSError:
            continue
        return str(mount_point)
    return None


def test_preflight_lock_accepts_a_real_persistent_mount(tmp_path: Path) -> None:
    mount = real_persistent_mount()
    if mount is None:
        pytest.skip(
            "esta máquina no tiene un montaje persistente escribible fuera de /"
        )
    task = preflight_lock_volume(mount)
    task["vars"]["preflight_lock_shared_confirmed"] = True
    result = run_tasks(tmp_path, [task])
    assert result.returncode == 0, result.stdout
    assert not list(Path(mount).glob(".app-demo-deploy.*")), (
        "el preflight no debe dejar archivos de prueba"
    )


def test_preflight_lock_checks_the_lease_duration(tmp_path: Path) -> None:
    base = {
        "preflight_lock_backend": "shared_volume",
        "preflight_lock_name": "app-demo-deploy",
        "preflight_lock_dir": "/tmp",
    }
    short = role(
        "preflight",
        "lock",
        **base,
        preflight_lock_duration_seconds=600,
        preflight_lock_min_duration_seconds=600,
    )
    result = run_tasks(tmp_path, [short])
    assert result.returncode != 0 and "preflight_lock_duration_seconds" in result.stdout
    tiny = role("preflight", "lock", **base, preflight_lock_duration_seconds=10)
    assert run_tasks(tmp_path, [tiny]).returncode != 0


def test_preflight_record_volume_rules(tmp_path: Path) -> None:
    facts = tmp_path / "facts"
    facts.mkdir()
    task = role(
        "preflight",
        "record",
        preflight_record_backend="volume",
        preflight_record_dirs=[str(facts)],
    )
    result = run_tasks(tmp_path, [task])
    assert result.returncode != 0 and "efímera" in result.stdout
    task = role(
        "preflight",
        "record",
        preflight_record_backend="volume",
        preflight_record_dirs=["/tmp"],
    )
    assert run_tasks(tmp_path, [task]).returncode != 0
    task = role(
        "preflight",
        "record",
        preflight_record_backend="volume",
        preflight_record_dirs=[str(tmp_path / "nada")],
    )
    missing = run_tasks(tmp_path, [task])
    assert missing.returncode != 0 and "no existe" in missing.stdout


def test_preflight_record_accepts_a_real_persistent_mount(tmp_path: Path) -> None:
    mount = real_persistent_mount()
    if mount is None:
        pytest.skip(
            "esta máquina no tiene un montaje persistente escribible fuera de /"
        )
    task = role(
        "preflight",
        "record",
        preflight_record_backend="volume",
        preflight_record_dirs=[mount, mount],
        preflight_record_shared_confirmed=True,
    )
    result = run_tasks(tmp_path, [task])
    assert result.returncode == 0, result.stdout
    assert not list(Path(mount).glob(".preflight-*"))


# --- deploy_record: volume --------------------------------------------------------------------------


def record_vars(**extra: Any) -> dict[str, Any]:
    return {
        "deploy_record_app": "app-demo",
        "deploy_record_stack": "deploy-k8s",
        "deploy_record_strategy": "rolling",
        "deploy_record_environment": "dev",
        "deploy_record_version": "1.4.2",
        "deploy_record_artifact_checksum": "a" * 64,
        **extra,
    }


def test_record_volume_writes_fact_and_log_and_is_idempotent(tmp_path: Path) -> None:
    facts, logs = tmp_path / "facts", tmp_path / "log"
    where = {
        "deploy_record_backend": "volume",
        "deploy_record_facts_dir": str(facts),
        "deploy_record_log_dir": str(logs),
    }
    tasks = [
        role("deploy_record", "start", **record_vars(**where)),
        role(
            "deploy_record", "finish", **record_vars(**where, deploy_record_result="ok")
        ),
    ]
    assert run_tasks(tmp_path, tasks).returncode == 0
    fact = json.loads((facts / "deploy_app-demo.fact").read_text())
    assert (
        fact["version"] == "1.4.2"
        and fact["resultado"] == "ok"
        and fact["estado_nodo"] == "consistente"
    )
    lines = (logs / "app-demo.log").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["app"] == "app-demo"
    again = run_tasks(tmp_path, tasks)
    assert again.returncode == 0
    assert len((logs / "app-demo.log").read_text().splitlines()) == 1, (
        "una corrida idéntica no escribe otra línea"
    )


def test_record_volume_requires_its_directories(tmp_path: Path) -> None:
    task = role("deploy_record", "start", **record_vars(deploy_record_backend="volume"))
    result = run_tasks(tmp_path, [task])
    assert result.returncode != 0 and "deploy_record_facts_dir" in result.stdout


def test_record_configmap_requires_namespace_and_session(tmp_path: Path) -> None:
    task = role(
        "deploy_record", "start", **record_vars(deploy_record_backend="configmap")
    )
    result = run_tasks(tmp_path, [task])
    assert result.returncode != 0 and "deploy_record_namespace" in result.stdout


# --- lock_ops: lease (simulated API) -----------------------------------------------------------------


@needs_kubernetes
def test_lease_lock_flow(tmp_path: Path, api: FakeKubeApi) -> None:
    base = {**LEASE, "lock_ops_connection": conn(api)}
    a = {**base, "lock_ops_holder": "job-1-aaaaaaaa"}
    b = {**base, "lock_ops_holder": "job-2-bbbbbbbb"}
    tasks = [
        role("lock_ops", "acquire", **a, lock_ops_lease_duration_seconds=60),
        *attempt(role("lock_ops", "acquire", **b, lock_ops_lease_duration_seconds=60)),
        role("lock_ops", "renew", **a),
        *attempt(role("lock_ops", "renew", **b)),
        role("lock_ops", "release", **b),
        {"ansible.builtin.debug": {"msg": "b-released={{ lock_ops_released }}"}},
    ]
    result = run_tasks(tmp_path, tasks)
    assert result.returncode == 0, result.stdout
    assert (
        "FALLO: Hay otro despliegue en curso: el lock app-demo-deploy lo tiene job-1-aaaaaaaa"
        in result.stdout
    )
    assert "FALLO: Se perdió el lock del despliegue" in result.stdout
    assert "b-released=False" in result.stdout
    lease = api.get("leases", "demo", "app-demo-deploy")
    assert lease and lease["spec"]["holderIdentity"] == "job-1-aaaaaaaa"
    assert (
        lease["spec"]["leaseDurationSeconds"] == 60
        and lease["spec"]["leaseTransitions"] == 0
    )
    assert lease["spec"]["acquireTime"] and lease["spec"]["renewTime"]
    assert lease["spec"]["renewTime"] >= lease["spec"]["acquireTime"]
    assert "dummy-token-value" not in result.stdout, "la sesión no se imprime"
    freed = run_tasks(
        tmp_path,
        [
            role("lock_ops", "release", **a),
            {"ansible.builtin.debug": {"msg": "a-released={{ lock_ops_released }}"}},
        ],
    )
    assert "a-released=True" in freed.stdout
    assert api.get("leases", "demo", "app-demo-deploy") is None


@needs_kubernetes
def test_lease_expired_is_taken_and_valid_is_respected(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    seed = {
        "apiVersion": "coordination.k8s.io/v1",
        "kind": "Lease",
        "metadata": {
            "name": "app-demo-deploy",
            "namespace": "demo",
            "resourceVersion": "1",
        },
        "spec": {
            "holderIdentity": "job-old",
            "leaseDurationSeconds": 60,
            "renewTime": "2020-01-01T00:00:00.000000Z",
            "acquireTime": "2020-01-01T00:00:00.000000Z",
            "leaseTransitions": 2,
        },
    }
    api.objects[("leases", "demo", "app-demo-deploy")] = seed
    task = role(
        "lock_ops",
        "acquire",
        **LEASE,
        lock_ops_connection=conn(api),
        lock_ops_holder="job-new-cccccccc",
        lock_ops_lease_duration_seconds=900,
    )
    assert run_tasks(tmp_path, [task]).returncode == 0
    lease = api.get("leases", "demo", "app-demo-deploy")
    assert (
        lease
        and lease["spec"]["holderIdentity"] == "job-new-cccccccc"
        and lease["spec"]["leaseTransitions"] == 3
    )
    other = role(
        "lock_ops",
        "acquire",
        **LEASE,
        lock_ops_connection=conn(api),
        lock_ops_holder="job-late-dddddddd",
        lock_ops_lease_duration_seconds=900,
    )
    result = run_tasks(tmp_path, [other])
    assert (
        result.returncode != 0
        and "Hay otro despliegue en curso" in result.stdout
        and "job-new-cccccccc" in result.stdout
    )
    assert (
        api.get("leases", "demo", "app-demo-deploy")["spec"]["holderIdentity"]
        == "job-new-cccccccc"
    )


@needs_kubernetes
def test_lease_concurrent_acquirers_only_one_wins(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    results: dict[str, subprocess.CompletedProcess[str]] = {}

    def worker(name: str) -> None:
        sub = tmp_path / name
        sub.mkdir()
        task = role(
            "lock_ops",
            "acquire",
            **LEASE,
            lock_ops_connection=conn(api),
            lock_ops_holder=f"job-{name}-eeeeeeee",
            lock_ops_lease_duration_seconds=900,
        )
        results[name] = run_tasks(sub, [task])

    threads = [threading.Thread(target=worker, args=(n,)) for n in ("a", "b", "c")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    winners = [n for n, r in results.items() if r.returncode == 0]
    assert len(winners) == 1, {n: r.stdout[-400:] for n, r in results.items()}
    lease = api.get("leases", "demo", "app-demo-deploy")
    assert lease and lease["spec"]["holderIdentity"] == f"job-{winners[0]}-eeeeeeee"
    for name, proc in results.items():
        if name not in winners:
            assert "Hay otro despliegue en curso" in proc.stdout


# --- preflight: lease y configmap ---------------------------------------------------------------------


def preflight_lease(api: FakeKubeApi, **extra: Any) -> dict[str, Any]:
    values = {
        "preflight_lock_backend": "lease",
        "preflight_lock_name": "app-demo-deploy",
        "preflight_lock_namespace": "demo",
        "preflight_lock_duration_seconds": 900,
        "preflight_lock_min_duration_seconds": 600,
        "preflight_lock_connection": conn(api),
        **extra,
    }
    return role("preflight", "lock", **values)


@needs_kubernetes
def test_preflight_lock_lease_needs_access_to_the_lease_resource(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    assert run_tasks(tmp_path, [preflight_lease(api)]).returncode == 0
    api.denied = {("leases", "update"), ("leases", "delete")}
    result = run_tasks(tmp_path, [preflight_lease(api)])
    assert result.returncode != 0
    assert "update, delete" in result.stdout and "leases" in result.stdout
    assert api.objects == {}, "el preflight no crea el Lease"


@needs_kubernetes
def test_preflight_lock_lease_duration_must_exceed_the_longest_step(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    result = run_tasks(
        tmp_path, [preflight_lease(api, preflight_lock_duration_seconds=500)]
    )
    assert result.returncode != 0 and "preflight_lock_duration_seconds" in result.stdout


@needs_kubernetes
def test_preflight_record_configmap_needs_permissions(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    task = role(
        "preflight",
        "record",
        preflight_record_backend="configmap",
        preflight_record_namespace="demo",
        preflight_record_connection=conn(api),
    )
    assert run_tasks(tmp_path, [task]).returncode == 0
    api.denied = {("configmaps", "patch")}
    result = run_tasks(tmp_path, [task])
    assert (
        result.returncode != 0
        and "patch" in result.stdout
        and "configmaps" in result.stdout
    )


# --- deploy_record: configmap -----------------------------------------------------------------------


def record_cm(api: FakeKubeApi, **extra: Any) -> dict[str, Any]:
    return record_vars(
        deploy_record_backend="configmap",
        deploy_record_namespace="demo",
        deploy_record_connection=conn(api),
        **extra,
    )


@needs_kubernetes
def test_record_configmap_persists_fact_and_log_and_is_idempotent(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    tasks = [
        role("deploy_record", "start", **record_cm(api)),
        role("deploy_record", "finish", **record_cm(api), deploy_record_result="ok"),
    ]
    assert run_tasks(tmp_path, tasks).returncode == 0
    cm = api.get("configmaps", "demo", "deploy-record-app-demo")
    assert cm
    fact = json.loads(cm["data"]["fact"])
    assert (
        fact["version"] == "1.4.2"
        and fact["artifact_checksum"] == "a" * 64
        and fact["estado_nodo"] == "consistente"
    )
    assert len(cm["data"]["log"].splitlines()) == 1
    assert cm["metadata"]["labels"]["app.kubernetes.io/managed-by"] == "deploy-record"
    writes = [
        r
        for r in api.requests
        if r[0] in ("POST", "PATCH", "PUT") and "configmaps" in r[1]
    ]
    again = run_tasks(tmp_path, tasks)
    assert again.returncode == 0
    assert [
        r
        for r in api.requests
        if r[0] in ("POST", "PATCH", "PUT") and "configmaps" in r[1]
    ] == writes, "no escribe en una corrida idéntica"
    # start reads the previous version from the ConfigMap
    show = [
        role("deploy_record", "start", **record_cm(api)),
        {
            "ansible.builtin.debug": {
                "msg": "previa={{ deploy_record_previous_version }} estado={{ deploy_record_previous_state }}"
            }
        },
    ]
    assert "previa=1.4.2 estado=consistente" in run_tasks(tmp_path, show).stdout


@needs_kubernetes
def test_record_configmap_failure_keeps_the_active_version_and_trims_the_log(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    ok = [
        role("deploy_record", "start", **record_cm(api)),
        role("deploy_record", "finish", **record_cm(api), deploy_record_result="ok"),
    ]
    assert run_tasks(tmp_path, ok).returncode == 0
    for _ in range(3):
        failed = [
            role(
                "deploy_record",
                "start",
                **record_cm(api, deploy_record_version="1.5.0"),
            ),
            role(
                "deploy_record",
                "finish",
                **record_cm(
                    api, deploy_record_version="1.5.0", deploy_record_log_max_entries=2
                ),
                deploy_record_result="fallido",
            ),
        ]
        assert run_tasks(tmp_path, failed).returncode == 0
    cm = api.get("configmaps", "demo", "deploy-record-app-demo")
    assert cm
    fact = json.loads(cm["data"]["fact"])
    assert (
        fact["version"] == "1.4.2"
        and fact["resultado"] == "fallido"
        and fact["estado_nodo"] == "incierto"
    )
    lines = [json.loads(x) for x in cm["data"]["log"].splitlines()]
    assert len(lines) == 2 and all(
        x["resultado"] == "fallido" and x["version"] == "1.5.0" for x in lines
    )


@needs_kubernetes
def test_record_configmap_never_stores_secrets(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    tasks = [
        role("deploy_record", "start", **record_cm(api)),
        role(
            "deploy_record",
            "finish",
            **record_cm(api),
            deploy_record_result="ok",
            deploy_record_secret_sources={"db_password": "central_provider"},
        ),
    ]
    result = run_tasks(tmp_path, tasks)
    assert result.returncode == 0
    cm = api.get("configmaps", "demo", "deploy-record-app-demo")
    assert cm
    stored = json.dumps(cm)
    assert (
        "dummy-token-value" not in stored and "dummy-token-value" not in result.stdout
    )
    assert json.loads(cm["data"]["fact"])["secretos_origen"] == {
        "db_password": "central_provider"
    }


@needs_kubernetes
def test_record_configmap_write_failure_is_reported(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    api.server.shutdown()  # the simulated API stops answering: the write must fail loudly
    api.server.server_close()
    tasks = [
        role("deploy_record", "finish", **record_cm(api), deploy_record_result="ok")
    ]
    result = run_tasks(tmp_path, tasks)
    assert result.returncode != 0


# --- strategy_deploy_k8s end to end (fails at the download on purpose) -----------------------------------------


def deploy_vars(api: FakeKubeApi, work: Path, **changes: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "deploy_k8s_app_name": "app-demo",
        "deploy_k8s_namespace": "demo",
        "deploy_k8s_environment": "dev",
        "deploy_k8s_stack": "deploy-k8s",
        "deploy_k8s_strategy": "rolling",
        "deploy_k8s_artifact_url": f"{api.url}/app-demo.tar.gz",
        "deploy_k8s_artifact_sha256": "0" * 64,
        "deploy_k8s_manifest_kinds": ["Deployment"],
        "deploy_k8s_render_manifests": False,
        "deploy_k8s_restart_after_config": False,
        "deploy_k8s_restart_targets": [],
        "deploy_k8s_work_dir": str(work),
        "deploy_k8s_wait_timeout": 60,
        "deploy_k8s_cluster": {
            "name": "demo",
            "flavor": "vanilla",
            "api_url": api.url,
            "auth": "token",
            "credential_ref": "cluster",
            "ca_path": api.ca_path,
        },
        "deploy_k8s_connectivity_timeout": 5,
        "deploy_k8s_credentials": {
            "cluster": {"type": "bearer", "token": "dummy-token-value"}
        },
        "deploy_k8s_lock": {
            "backend": "lease",
            "name": "app-demo-deploy",
            "namespace": "demo",
            "lease_duration_seconds": 120,
            "holder": "job-1234",
        },
        "deploy_k8s_record": {"backend": "configmap", "namespace": "demo"},
    }
    values.update(changes)
    return values


def run_deploy(
    tmp_path: Path, values: dict[str, Any]
) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
        "ANSIBLE_NOCOLOR": "1",
    }
    assert ANSIBLE
    varfile = tmp_path / "vars.json"
    connection = {
        key: values[key]
        for key in (
            "deploy_k8s_cluster",
            "deploy_k8s_namespace",
            "deploy_k8s_credentials",
        )
    }
    inventory = tmp_path / "inventory.yml"
    inventory.write_text(
        yaml.safe_dump(
            {
                "all": {
                    "children": {
                        "k8s_deploy_targets": {
                            "hosts": {
                                "k8s-dev": {
                                    "ansible_connection": "local",
                                    "k8s_inventory_environment": "dev",
                                    **connection,
                                }
                            }
                        }
                    }
                }
            }
        )
    )
    varfile.write_text(
        json.dumps(
            {key: value for key, value in values.items() if key not in connection}
        )
    )
    command = [
        ANSIBLE,
        "-i",
        str(inventory),
        "playbooks/deploy-k8s.yml",
        "-e",
        f"@{varfile}",
    ]
    return subprocess.run(
        command, cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )


@pytest.fixture
def tls_api() -> Any:
    server = FakeKubeApi(tls=True).start()
    yield server
    server.stop()


@needs_kubernetes
def test_deploy_k8s_takes_records_and_releases_around_a_failed_deployment(
    tmp_path: Path, tls_api: FakeKubeApi
) -> None:
    result = run_deploy(tmp_path, deploy_vars(tls_api, tmp_path / "work"))
    assert result.returncode != 0
    assert "Falló el despliegue en" in result.stdout
    cm = tls_api.get("configmaps", "demo", "deploy-record-app-demo")
    assert cm, "el registro queda en el ConfigMap aunque el despliegue falle"
    assert json.loads(cm["data"]["fact"])["resultado"] == "fallido"
    assert tls_api.get("leases", "demo", "app-demo-deploy") is None, (
        "el lease se suelta en el always"
    )
    assert (
        "dummy-token-value" not in result.stdout
        and "dummy-token-value" not in json.dumps(cm)
    )
    # the lock is free again: a second run gets as far as the download too
    again = run_deploy(tmp_path, deploy_vars(tls_api, tmp_path / "work"))
    assert (
        "Hay otro despliegue en curso" not in again.stdout
        and "Falló el despliegue en" in again.stdout
    )
    assert (
        len(
            tls_api.get("configmaps", "demo", "deploy-record-app-demo")["data"][
                "log"
            ].splitlines()
        )
        == 2
    )


@needs_kubernetes
def test_deploy_k8s_stops_when_another_deployment_holds_the_lease(
    tmp_path: Path, tls_api: FakeKubeApi
) -> None:
    now = "2999-01-01T00:00:00.000000Z"
    tls_api.objects[("leases", "demo", "app-demo-deploy")] = {
        "apiVersion": "coordination.k8s.io/v1",
        "kind": "Lease",
        "metadata": {
            "name": "app-demo-deploy",
            "namespace": "demo",
            "resourceVersion": "1",
        },
        "spec": {
            "holderIdentity": "job-9999-otrojob1",
            "leaseDurationSeconds": 900,
            "renewTime": now,
            "acquireTime": now,
            "leaseTransitions": 0,
        },
    }
    result = run_deploy(tmp_path, deploy_vars(tls_api, tmp_path / "work"))
    assert result.returncode != 0
    assert (
        "Hay otro despliegue en curso" in result.stdout
        and "job-9999-otrojob1" in result.stdout
    )
    assert tls_api.get("configmaps", "demo", "deploy-record-app-demo") is None, (
        "no se abrió el registro ni se tocó nada"
    )
    assert (
        tls_api.get("leases", "demo", "app-demo-deploy")["spec"]["holderIdentity"]
        == "job-9999-otrojob1"
    )


@needs_kubernetes
def test_deploy_k8s_preflight_refuses_a_lock_without_permissions(
    tmp_path: Path, tls_api: FakeKubeApi
) -> None:
    tls_api.denied = {("leases", "create")}
    result = run_deploy(tmp_path, deploy_vars(tls_api, tmp_path / "work"))
    assert (
        result.returncode != 0
        and "Sin permiso" in result.stdout
        and "create" in result.stdout
    )
    assert tls_api.get("leases", "demo", "app-demo-deploy") is None
    assert tls_api.get("configmaps", "demo", "deploy-record-app-demo") is None


def test_deploy_k8s_refuses_an_ephemeral_lock_directory(tmp_path: Path) -> None:
    server = FakeKubeApi(tls=True).start()
    try:
        values = deploy_vars(
            server,
            tmp_path / "work",
            deploy_k8s_lock={
                "backend": "shared_volume",
                "name": "app-demo-deploy",
                "dir": "/tmp",
                "lease_duration_seconds": 900,
                "holder": "job-1",
            },
            deploy_k8s_record={
                "backend": "volume",
                "facts_dir": "/tmp/facts",
                "log_dir": "/tmp/records",
            },
        )
        result = run_deploy(tmp_path, values)
    finally:
        server.stop()
    if importlib.util.find_spec("kubernetes") is None:
        pytest.skip(
            "el cliente Python kubernetes no está instalado: connect no puede abrir la sesión"
        )
    assert result.returncode != 0
    assert "efímera" in result.stdout
    assert not Path("/tmp/facts").exists() and not Path("/tmp/records").exists()


def test_examples_do_not_use_tmp_for_lock_or_record() -> None:
    files = sorted((ROOT / "vars/deploy-k8s").glob("*.yml")) + sorted(
        (ROOT / "examples/deploy-k8s-render/vars").glob("*.yml")
    )
    assert files
    for path in files:
        values = yaml.safe_load(path.read_text())
        lock, record = values["deploy_k8s_lock"], values["deploy_k8s_record"]
        assert lock["backend"] in ("lease", "shared_volume"), path
        assert record["backend"] in ("configmap", "volume"), path
        for item in (
            lock.get("dir", ""),
            record.get("facts_dir", ""),
            record.get("log_dir", ""),
        ):
            assert not str(item).startswith(
                ("/tmp", "/var/tmp", "/dev/shm", "/etc/ansible")
            ), (path, item)
        assert lock["lease_duration_seconds"] > values["deploy_k8s_wait_timeout"], path
        assert "host" not in lock and "stale_seconds" not in lock, path


@pytest.mark.parametrize("fstype", ["ext4", "xfs"])
def test_volume_requires_explicit_shared_confirmation(fstype: str) -> None:
    spec = importlib.util.spec_from_file_location(
        "storage_volume_test", ROOT / "roles/preflight/filter_plugins/storage_volume.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    mounts = f"1 0 0:1 / /data rw - {fstype} device rw\n"
    assert module.volume_problems("/data/locks", mounts, [])
    assert not module.volume_problems("/data/locks", mounts, [], True)


def test_volume_accepts_nfs() -> None:
    spec = importlib.util.spec_from_file_location(
        "storage_volume_nfs_test",
        ROOT / "roles/preflight/filter_plugins/storage_volume.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    mounts = "1 0 0:1 / /data rw - nfs server:/data rw\n"
    assert not module.volume_problems("/data/locks", mounts, [])


# --- the lease follows long waits: preflight rules and renewal by steps -------------------------------


@needs_kubernetes
def test_preflight_lock_renew_interval_and_steps_must_fit_the_lease(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    ok = preflight_lease(
        api,
        preflight_lock_renew_interval_seconds=300,
        preflight_lock_steps=[{"name": "la descarga", "seconds": 599}],
    )
    assert run_tasks(tmp_path, [ok]).returncode == 0
    too_long = preflight_lease(
        api,
        preflight_lock_renew_interval_seconds=300,
        preflight_lock_steps=[{"name": "la descarga", "seconds": 600}],
    )
    result = run_tasks(tmp_path, [too_long])
    assert result.returncode != 0
    assert "la descarga dura hasta 600 s" in result.stdout
    for interval in (0, 900, 1000):
        bad = preflight_lease(api, preflight_lock_renew_interval_seconds=interval)
        result = run_tasks(tmp_path, [bad])
        assert result.returncode != 0
        assert "preflight_lock_renew_interval_seconds" in result.stdout
    # the existing rule stays: the duration still has to exceed the longest configured step
    assert (
        run_tasks(
            tmp_path,
            [
                preflight_lease(
                    api,
                    preflight_lock_duration_seconds=500,
                    preflight_lock_renew_interval_seconds=100,
                )
            ],
        ).returncode
        != 0
    )


def ready_deployment() -> dict[str, Any]:
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "app-demo", "namespace": "demo", "generation": 1},
        "spec": {
            "replicas": 1,
            "selector": {"matchLabels": {"app": "app-demo"}},
            "template": {"spec": {"containers": [{"name": "app", "image": "img:1"}]}},
        },
        "status": {
            "replicas": 1,
            "availableReplicas": 1,
            "updatedReplicas": 1,
            "readyReplicas": 1,
            "observedGeneration": 1,
            "conditions": [
                {
                    "type": "Progressing",
                    "status": "True",
                    "reason": "NewReplicaSetAvailable",
                }
            ],
        },
    }


def unfinished_deployment() -> dict[str, Any]:
    pending = ready_deployment()
    pending["status"] = {
        "replicas": 1,
        "availableReplicas": 0,
        "unavailableReplicas": 1,
        "updatedReplicas": 1,
        "observedGeneration": 1,
        "conditions": [
            {"type": "Progressing", "status": "True", "reason": "ReplicaSetUpdated"}
        ],
    }
    return pending


def put_lease(
    api: FakeKubeApi,
    holder: str,
    duration: int,
    renewed: datetime.datetime | None = None,
) -> None:
    moment = (renewed or datetime.datetime.now(datetime.UTC)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    api.version += 1
    api.objects[("leases", "demo", "app-demo-deploy")] = {
        "apiVersion": "coordination.k8s.io/v1",
        "kind": "Lease",
        "metadata": {
            "name": "app-demo-deploy",
            "namespace": "demo",
            "resourceVersion": str(api.version),
        },
        "spec": {
            "holderIdentity": holder,
            "leaseDurationSeconds": duration,
            "renewTime": moment,
            "acquireTime": moment,
            "leaseTransitions": 0,
        },
    }


def deploy_facts(
    api: FakeKubeApi, holder: str, interval: int, **extra: Any
) -> dict[str, Any]:
    return {
        "ansible.builtin.set_fact": {
            "k8s_ops_session": conn(api),
            "deploy_k8s_lock": {"name": "app-demo-deploy"},
            "__deploy_k8s_lock_backend": "lease",
            "__deploy_k8s_lock_namespace": "demo",
            "__deploy_k8s_lock_dir": "",
            "__deploy_k8s_lock_holder": holder,
            "__deploy_k8s_lock_first": "localhost",
            "__deploy_k8s_lock_renew_interval": interval,
            "__workload": {
                "kind": "Deployment",
                "name": "app-demo",
                "namespace": "demo",
            },
            **extra,
        }
    }


def wait_in_steps(
    api: FakeKubeApi, holder: str, interval: int, wait_timeout: int
) -> list[dict[str, Any]]:
    return [
        deploy_facts(api, holder, interval, deploy_k8s_wait_timeout=wait_timeout),
        *attempt(
            role("strategy_deploy_k8s", "wait_workload"),
            " lost={{ lock_ops_lost | default(false) }}",
        ),
    ]


def finish_after(api: FakeKubeApi, seconds: float) -> threading.Thread:
    """Make the Deployment finish its rollout after some seconds, like a slow cluster."""

    def work() -> None:
        time.sleep(seconds)
        with api.lock:
            api.objects[("deployments", "demo", "app-demo")] = ready_deployment()

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


@needs_kubernetes
def test_rollout_wait_longer_than_the_lease_keeps_the_lease_with_step_renewals(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    """The rollout ends 20 s in, the lease lasts 12 s and nobody renews it between steps: only the renewals at the end
    of each step keep it, so another run still cannot take it afterwards."""
    api.objects[("deployments", "demo", "app-demo")] = unfinished_deployment()
    put_lease(api, "job-1-aaaaaaaa", 12)
    started = time.monotonic()
    ending = finish_after(api, 20)
    result = run_tasks(tmp_path, wait_in_steps(api, "job-1-aaaaaaaa", 2, 60))
    ending.join()
    assert result.returncode == 0, result.stdout
    assert "FALLO" not in result.stdout, result.stdout
    assert time.monotonic() - started > 12, "la espera duró más que la vigencia"
    renewals = [r for r in api.requests if r[0] == "PUT" and "leases" in r[1]]
    assert len(renewals) >= 4, "una renovación al empezar y otra al terminar cada tramo"
    reads = [
        r
        for r in api.requests
        if r[0] == "GET" and r[1].endswith("/deployments/app-demo")
    ]
    assert len(reads) < 14, "al terminar el rollout no se encadenan más tramos"
    lease = api.get("leases", "demo", "app-demo-deploy")
    assert lease and lease["spec"]["holderIdentity"] == "job-1-aaaaaaaa"
    other = role(
        "lock_ops",
        "acquire",
        **LEASE,
        lock_ops_holder="job-2-bbbbbbbb",
        lock_ops_connection=conn(api),
        lock_ops_lease_duration_seconds=30,
    )
    taken = run_tasks(tmp_path, attempt(other))
    assert (
        "FALLO: Hay otro despliegue en curso: el lock app-demo-deploy lo tiene job-1-aaaaaaaa"
        in taken.stdout
    ), taken.stdout


@needs_kubernetes
def test_rollout_wait_stops_without_reverting_when_the_lock_is_lost_during_it(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    api.objects[("deployments", "demo", "app-demo")] = unfinished_deployment()
    put_lease(api, "job-1-aaaaaaaa", 12)

    def steal() -> None:
        time.sleep(3)
        with api.lock:
            lease = api.objects[("leases", "demo", "app-demo-deploy")]
            lease["spec"]["holderIdentity"] = "job-9-otrojob1"
            api.version += 1
            lease["metadata"]["resourceVersion"] = str(api.version)

    thief = threading.Thread(target=steal, daemon=True)
    thief.start()
    result = run_tasks(tmp_path, wait_in_steps(api, "job-1-aaaaaaaa", 2, 60))
    thief.join()
    assert result.returncode == 0, result.stdout
    assert "FALLO: Se perdió el lock del despliegue" in result.stdout, result.stdout
    assert "lost=True" in result.stdout
    reads = [
        r
        for r in api.requests
        if r[0] == "GET" and r[1].endswith("/deployments/app-demo")
    ]
    assert 0 < len(reads) <= 6, (
        "la espera se detuvo en el primer tramo, no siguió hasta 60 s"
    )
    lease = api.get("leases", "demo", "app-demo-deploy")
    assert lease and lease["spec"]["holderIdentity"] == "job-9-otrojob1"


@needs_kubernetes
def test_rollout_wait_times_out_after_the_whole_wait_timeout(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    api.objects[("deployments", "demo", "app-demo")] = unfinished_deployment()
    put_lease(api, "job-1-aaaaaaaa", 60)
    result = run_tasks(tmp_path, wait_in_steps(api, "job-1-aaaaaaaa", 4, 6))
    assert result.returncode == 0, result.stdout
    assert (
        "FALLO: Failed to gather information about Deployment(s) even after waiting for"
        in result.stdout
    ), result.stdout
    assert "lost=False" in result.stdout


@needs_kubernetes
def test_rollout_status_reports_pending_only_when_asked(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    api.objects[("deployments", "demo", "app-demo")] = unfinished_deployment()
    status = {
        "k8s_ops_connection": conn(api),
        "k8s_ops_name": "app-demo",
        "k8s_ops_namespace": "demo",
        "k8s_ops_wait_timeout": 1,
    }
    show = {"ansible.builtin.debug": {"msg": "pending={{ k8s_ops_pending }}"}}
    tolerant = run_tasks(
        tmp_path,
        [role("k8s_ops", "rollout_status", **status, k8s_ops_allow_pending=True), show],
    )
    assert tolerant.returncode == 0, tolerant.stdout
    assert "pending=True" in tolerant.stdout
    strict = run_tasks(tmp_path, attempt(role("k8s_ops", "rollout_status", **status)))
    assert (
        "FALLO: Failed to gather information about Deployment(s) even after waiting for"
        in strict.stdout
    )
    assert "pending=" not in strict.stdout, (
        "sin k8s_ops_allow_pending no hay tramos: falla"
    )
    api.objects[("deployments", "demo", "app-demo")] = ready_deployment()
    done = run_tasks(
        tmp_path,
        [role("k8s_ops", "rollout_status", **status, k8s_ops_allow_pending=True), show],
    )
    assert done.returncode == 0 and "pending=False" in done.stdout, done.stdout


@needs_kubernetes
def test_health_retries_are_split_and_the_lock_is_renewed_between_steps(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    put_lease(api, "job-1-aaaaaaaa", 60)
    health = {
        "ansible.builtin.set_fact": {
            "deploy_k8s_health": {
                "url": "http://127.0.0.1:1/health",
                "retries": 4,
                "delay": 1,
            },
            "__deploy_k8s_health_timeout": 1,
            "__deploy_k8s_health_attempt_seconds": 2,
        }
    }
    tasks = [
        deploy_facts(api, "job-1-aaaaaaaa", 4),
        health,
        *attempt(role("strategy_deploy_k8s", "health")),
    ]
    result = run_tasks(tmp_path, tasks)
    assert result.returncode == 0, result.stdout
    assert "FALLO: http://127.0.0.1:1/health no devolvió lo esperado" in result.stdout
    renewals = [r for r in api.requests if r[0] == "PUT" and "leases" in r[1]]
    assert len(renewals) == 2, (
        "cinco peticiones: tres tramos y dos renovaciones entre ellos"
    )


class SlowDownload(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "100")
        self.end_headers()
        for _ in range(100):
            try:
                self.wfile.write(b"x")
                self.wfile.flush()
            except OSError:
                return
            time.sleep(0.2)

    def log_message(self, *args: Any) -> None:
        return


def test_download_total_timeout_stops_a_slow_download(tmp_path: Path) -> None:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowDownload)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        download = role(
            "file_ops",
            "download",
            file_ops_url=f"http://127.0.0.1:{server.server_address[1]}/pkg.tar.gz",
            file_ops_dest=str(tmp_path / "pkg.tar.gz"),
            file_ops_checksum="0" * 64,
            file_ops_total_timeout=2,
        )
        started = time.monotonic()
        result = run_tasks(tmp_path, attempt(download))
    finally:
        server.shutdown()
        server.server_close()
    assert result.returncode == 0, result.stdout
    assert "FALLO:" in result.stdout and "Timed out after 2 second" in result.stdout, (
        result.stdout
    )
    assert time.monotonic() - started < 15


@needs_kubernetes
def test_health_that_answers_in_the_first_step_skips_the_rest(
    tmp_path: Path, api: FakeKubeApi
) -> None:
    put_lease(api, "job-1-aaaaaaaa", 60)
    health = {
        "ansible.builtin.set_fact": {
            "deploy_k8s_health": {
                "url": f"{api.url}/version",
                "retries": 4,
                "delay": 1,
            },
            "__deploy_k8s_health_timeout": 1,
            "__deploy_k8s_health_attempt_seconds": 2,
        }
    }
    result = run_tasks(
        tmp_path,
        [
            deploy_facts(api, "job-1-aaaaaaaa", 4),
            health,
            role("strategy_deploy_k8s", "health"),
        ],
    )
    assert result.returncode == 0, result.stdout
    assert result.stdout.count("TASK [flow_ops : Flow_ops | Consultar la URL]") == 1
    assert "Renovar el lock al terminar el tramo de salud" not in result.stdout


@needs_kubernetes
@pytest.mark.parametrize(
    ("retries", "timeout", "interval", "expected_renewals"),
    [(0, 1, 10, 0), (1, 19, 10, 1), (4, 1, 2, 2)],
)
def test_health_counts_actual_requests(
    tmp_path: Path,
    api: FakeKubeApi,
    retries: int,
    timeout: int,
    interval: int,
    expected_renewals: int,
) -> None:
    put_lease(api, "job-1-aaaaaaaa", 60)
    health = {
        "ansible.builtin.set_fact": {
            "deploy_k8s_health": {
                "url": f"{api.url}/missing-health",
                "retries": retries,
                "delay": 0,
            },
            "__deploy_k8s_health_timeout": timeout,
            "__deploy_k8s_health_attempt_seconds": timeout,
        }
    }
    result = run_tasks(
        tmp_path,
        [
            deploy_facts(api, "job-1-aaaaaaaa", interval),
            health,
            *attempt(role("strategy_deploy_k8s", "health")),
        ],
    )
    assert result.returncode == 0 and "FALLO:" in result.stdout, result.stdout
    assert (
        sum(
            method == "GET" and path == "/missing-health"
            for method, path in api.requests
        )
        == retries + 1
    )
    assert (
        sum(method == "PUT" and "leases" in path for method, path in api.requests)
        == expected_renewals
    )


@pytest.mark.parametrize(
    "case", ["owned", "lost", "lost_on_renew", "unacquired", "error"]
)
def test_close_checks_lock_before_record(tmp_path: Path, case: str) -> None:
    main = yaml.safe_load(
        (ROOT / "roles/strategy_deploy_k8s/tasks/main.yml").read_text()
    )
    protected = next(
        task
        for group in main
        for task in group.get("always", [])
        if task.get("name") == "Deploy_k8s | Proteger el cierre"
    )
    close = protected["block"][-1]
    close.pop("ansible.builtin.include_role")
    close.pop("vars")
    close["ansible.builtin.debug"] = {"msg": "RECORD_WRITTEN"}
    role_dir = tmp_path / "roles" / "close_test" / "tasks"
    role_dir.mkdir(parents=True)
    for name in ("renew_lock.yml", "release_lock.yml"):
        shutil.copy(ROOT / "roles/strategy_deploy_k8s/tasks" / name, role_dir / name)
    (role_dir / "main.yml").write_text(
        yaml.safe_dump(
            [protected, {"ansible.builtin.include_tasks": "release_lock.yml"}]
        )
    )
    lock_dir = tmp_path / "locks"
    lock_dir.mkdir()
    lock = {
        "lock_ops_backend": "shared_volume",
        "lock_ops_name": "app-demo-deploy",
        "lock_ops_dir": str(lock_dir),
        "lock_ops_holder": "job-1-aaaaaaaa",
        "lock_ops_lease_duration_seconds": 60,
    }
    setup = [] if case == "unacquired" else [role("lock_ops", "acquire", **lock)]
    facts = {
        "__deploy_k8s_lock_first": "localhost",
        "__deploy_k8s_lock_backend": "invalid" if case == "error" else "shared_volume",
        "__deploy_k8s_lock_dir": str(lock_dir),
        "__deploy_k8s_lock_namespace": "demo",
        "__deploy_k8s_lock_holder": (
            "job-2-bbbbbbbb" if case == "lost_on_renew" else lock["lock_ops_holder"]
        ),
        "__deploy_k8s_result": "ok" if case == "lost_on_renew" else "fallido",
        "deploy_k8s_lock": {
            "name": lock["lock_ops_name"],
            "lease_duration_seconds": 60,
        },
        "k8s_ops_session": {},
    }
    if case == "lost":
        facts["lock_ops_lost"] = True
    tasks = setup + [{"ansible.builtin.set_fact": facts}]
    tasks += attempt(role(str(role_dir.parent), "main"))
    result = run_tasks(tmp_path, tasks)
    assert result.returncode == 0, result.stdout
    assert ("RECORD_WRITTEN" in result.stdout) == (case == "owned"), result.stdout
    assert ("FALLO:" in result.stdout) == (case in ("error", "lost_on_renew")), (
        result.stdout
    )


@needs_kubernetes
@pytest.mark.parametrize(("timeout", "accepted"), [(19, True), (20, False)])
def test_health_preflight_checks_full_step(
    tmp_path: Path, api: FakeKubeApi, timeout: int, accepted: bool
) -> None:
    main = yaml.safe_load(
        (ROOT / "roles/strategy_deploy_k8s/tasks/main.yml").read_text()
    )
    task = next(
        item
        for item in main
        if item.get("name") == "Deploy_k8s | Exigir un lock compartido y persistente"
    )
    facts = {
        "__deploy_k8s_lock_first": "localhost",
        "__deploy_k8s_lock_backend": "lease",
        "__deploy_k8s_lock_namespace": "demo",
        "__deploy_k8s_lock_dir": "",
        "__deploy_k8s_lock_renew_interval": 10,
        "__deploy_k8s_download_timeout": 1,
        "__deploy_k8s_health_attempt_seconds": timeout,
        "deploy_k8s_lock": {"name": "app-demo-deploy", "lease_duration_seconds": 30},
        "deploy_k8s_health": {"url": "http://example.test/health", "retries": 1},
        "deploy_k8s_wait_timeout": 10,
        "deploy_k8s_work_dir": str(tmp_path),
        "k8s_ops_session": conn(api),
    }
    result = run_tasks(tmp_path, [{"ansible.builtin.set_fact": facts}, task])
    assert (result.returncode == 0) == accepted, result.stdout
    if not accepted:
        assert "un tramo de salud dura hasta 20 s" in result.stdout


@pytest.mark.parametrize("hosts", [[], ["uno", "dos"]])
def test_inventory_requires_exactly_one_host(tmp_path: Path, hosts: list[str]) -> None:
    assert ANSIBLE is not None
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(
        yaml.safe_dump(
            {
                "all": {
                    "children": {
                        "k8s_deploy_targets": {
                            "hosts": {h: {"ansible_connection": "local"} for h in hosts}
                        }
                    }
                }
            }
        )
    )
    result = subprocess.run(
        [ANSIBLE, "-i", str(inventory), "playbooks/deploy-k8s.yml"],
        cwd=ROOT,
        env={**os.environ, "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "debe tener exactamente un host" in result.stdout + result.stderr


@pytest.mark.parametrize("environment", [None, "qa"])
def test_inventory_environment_is_checked_before_connectivity(
    tmp_path: Path, environment: str | None, api: FakeKubeApi
) -> None:
    assert ANSIBLE is not None
    inventory = tmp_path / "hosts.yml"
    host: dict[str, Any] = {"ansible_connection": "local"}
    if environment is not None:
        host["k8s_inventory_environment"] = environment
    inventory.write_text(
        yaml.safe_dump(
            {"all": {"children": {"k8s_deploy_targets": {"hosts": {"test": host}}}}}
        )
    )
    varfile = tmp_path / "vars.json"
    values = deploy_vars(api, tmp_path)
    for key in ("deploy_k8s_cluster", "deploy_k8s_namespace", "deploy_k8s_credentials"):
        values.pop(key)
    varfile.write_text(json.dumps(values))
    result = subprocess.run(
        [
            ANSIBLE,
            "-i",
            str(inventory),
            "playbooks/deploy-k8s.yml",
            "-e",
            f"@{varfile}",
        ],
        cwd=ROOT,
        env={**os.environ, "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert (
        "inventario por ambiente" if environment is None else "distinto del despliegue"
    ) in result.stdout + result.stderr
    assert "Comprobar conectividad" not in result.stdout


def test_dev_inventory_passes_preflight(tmp_path: Path, api: FakeKubeApi) -> None:
    result = run_deploy(tmp_path, deploy_vars(api, tmp_path))
    assert (
        "TASK [inventory_guard_ops : Inventory guard | Comparar ambientes antes de resolver credenciales]"
        in result.stdout
    )
    comparison = result.stdout.split(
        "TASK [inventory_guard_ops : Inventory guard | Comparar ambientes antes de resolver credenciales]",
        1,
    )[1].split("TASK [", 1)[0]
    assert "ok: [k8s-dev]" in comparison
    assert "Deploy_k8s | Comprobar conectividad" in result.stdout, (
        result.stdout + result.stderr
    )
    assert "[DEPRECATION WARNING]" not in result.stdout + result.stderr


@pytest.mark.parametrize("playbook", ["deploy-k8s", "secrets-lifecycle"])
@pytest.mark.parametrize(
    "case", ["absent", "legacy", "empty", "two", "limited", "other"]
)
def test_inventory_guards_limits_and_legacy(
    tmp_path: Path, playbook: str, case: str
) -> None:
    assert ANSIBLE is not None
    inventory = tmp_path / "hosts.yml"
    children: dict[str, Any] = {}
    if case == "legacy":
        children = {
            "linux": {"children": {"controllers": {"hosts": {"control-node": {}}}}}
        }
    elif case != "absent":
        hosts: dict[str, Any] = {}
        if case != "empty":
            hosts["uno"] = {
                "ansible_connection": "local",
                "k8s_inventory_environment": "dev",
            }
        if case in {"two", "limited"}:
            hosts["dos"] = {"ansible_connection": "local"}
        children["k8s_deploy_targets"] = {"hosts": hosts}
        if case == "other":
            children["other"] = {"hosts": {"otro": {"ansible_connection": "local"}}}
    inventory.write_text(yaml.safe_dump({"all": {"children": children}}))
    command = [ANSIBLE, "-i", str(inventory), f"playbooks/{playbook}.yml"]
    if case in {"limited", "other"}:
        command += ["--limit", "uno" if case == "limited" else "otro"]
    result = subprocess.run(
        command,
        cwd=ROOT,
        env={**os.environ, "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, result.stdout
    assert (
        "límite debe incluir" if case == "other" else "debe tener exactamente un host"
    ) in result.stdout + result.stderr


def test_wrong_environment_precedes_secret_lookup(tmp_path: Path) -> None:
    assert ANSIBLE is not None
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(
        yaml.safe_dump(
            {
                "all": {
                    "children": {
                        "k8s_deploy_targets": {
                            "hosts": {
                                "test": {
                                    "ansible_connection": "local",
                                    "k8s_inventory_environment": "qa",
                                    "deploy_k8s_credentials": "{{ lookup('secret', 'example') }}",
                                }
                            }
                        }
                    }
                }
            }
        )
    )
    variables = tmp_path / "vars.yml"
    variables.write_text("deploy_k8s_environment: dev\n")
    env = {**os.environ, "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg")}
    env.pop("ANSIBLE_SECRET_BACKEND", None)
    result = subprocess.run(
        [
            ANSIBLE,
            "-i",
            str(inventory),
            "playbooks/deploy-k8s.yml",
            "-e",
            f"@{variables}",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "distinto del despliegue" in result.stdout + result.stderr
    assert "ANSIBLE_SECRET_BACKEND" not in result.stdout + result.stderr


def test_runner_mounts_allow_persistent_descendants_only() -> None:
    spec = importlib.util.spec_from_file_location(
        "storage_volume", ROOT / "roles/preflight/filter_plugins/storage_volume.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    mounts = "1 0 0:1 / / rw - overlay overlay rw\n2 1 0:2 / /runner/data rw - nfs server rw\n3 1 0:3 / /home/runner/data rw - nfs server rw"
    ephemeral = ["/runner", "/home/runner", "/tmp"]
    for base in ("/runner", "/home/runner"):
        assert module.volume_problems(base, mounts, ephemeral)
        assert module.volume_problems(base + "/other", mounts, ephemeral)
        assert not module.volume_problems(base + "/data/locks", mounts, ephemeral)
    assert module.volume_problems(
        "/runner/data/locks", mounts, ephemeral + ["/runner/data"]
    )
    assert module.volume_problems("/runner/data/locks", mounts, ephemeral + ["/runner"])
