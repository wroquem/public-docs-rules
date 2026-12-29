"""Exercise waiting on the local laboratory lease across processes."""

import json
import subprocess
import sys
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "roles/lock_ops/files/lease.py"


def call(
    root: Path, operation: str, owner: str, timeout: float = 1
) -> subprocess.CompletedProcess[str]:
    payload = {
        "backend": {"type": "file_lease", "path": str(root), "ttl": 30},
        "key": "example",
        "owner": owner,
        "wait_timeout": timeout,
        "retry_interval": 0.02,
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT), operation],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )


def test_waits_until_other_owner_releases(tmp_path: Path) -> None:
    assert call(tmp_path, "acquire", "first").returncode == 0
    payload = {
        "backend": {"type": "file_lease", "path": str(tmp_path), "ttl": 30},
        "key": "example",
        "owner": "second",
        "wait_timeout": 2,
        "retry_interval": 0.02,
    }
    process = subprocess.Popen(
        [sys.executable, str(SCRIPT), "acquire"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stdin is not None
    process.stdin.write(json.dumps(payload))
    process.stdin.close()
    time.sleep(0.1)
    assert process.poll() is None
    assert call(tmp_path, "release", "first").returncode == 0
    assert process.wait(timeout=3) == 0
    assert process.stdout is not None
    assert process.stderr is not None
    process.stdout.close()
    process.stderr.close()


def test_wait_timeout_is_explicit(tmp_path: Path) -> None:
    assert call(tmp_path, "acquire", "first").returncode == 0
    result = call(tmp_path, "acquire", "second", timeout=0.1)
    assert result.returncode != 0
    assert "Tiempo de espera agotado" in result.stderr
