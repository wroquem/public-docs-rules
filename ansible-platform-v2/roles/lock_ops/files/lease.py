"""Manage a local, persistent file lease and request registry."""

import fcntl
import hashlib
import json
import os
import sys
import time
from pathlib import Path

p = json.load(sys.stdin)
backend = p["backend"]
if (
    backend.get("type") != "file_lease"
    or not isinstance(p["key"], str)
    or not p["key"]
    or not isinstance(p["owner"], str)
    or not p["owner"]
):
    raise ValueError("Backend, clave o propietario inválido")
root = Path(backend["path"])
if not root.is_absolute():
    raise ValueError("La ruta del backend debe ser absoluta")
root.mkdir(mode=0o700, parents=True, exist_ok=True)
lease = root / (hashlib.sha256(p["key"].encode()).hexdigest() + ".json")
registry = root / "requests"
registry.mkdir(mode=0o700, exist_ok=True)
owner = registry / hashlib.sha256(p["owner"].encode()).hexdigest()
operation = sys.argv[1]
if operation == "acquire":
    ttl = backend.get("ttl", 3600)
    timeout = p["wait_timeout"]
    interval = p["retry_interval"]
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0
        for value in (ttl, timeout, interval)
    ):
        raise ValueError("TTL, timeout o intervalo inválido")
    deadline = time.monotonic() + timeout
    while True:
        with (root / ".guard").open("a", encoding="utf-8") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            if owner.exists():
                raise ValueError("Solicitud ya registrada")
            if lease.exists():
                current = json.loads(lease.read_text(encoding="utf-8"))
                if current["expires_at"] <= time.time():
                    lease.unlink()
            if not lease.exists():
                fd = os.open(lease, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as stream:
                        json.dump(
                            {
                                "key": p["key"],
                                "owner": p["owner"],
                                "expires_at": time.time() + ttl,
                            },
                            stream,
                        )
                    regfd = os.open(owner, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(regfd, "w", encoding="utf-8") as stream:
                        json.dump({"owner": p["owner"], "key": p["key"]}, stream)
                except Exception:
                    lease.unlink(missing_ok=True)
                    raise
                print("changed")
                break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Tiempo de espera agotado para adquirir el lock")
        time.sleep(min(interval, remaining))
elif operation == "release":
    with (root / ".guard").open("a", encoding="utf-8") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if (
            lease.exists()
            and json.loads(lease.read_text(encoding="utf-8"))["owner"] == p["owner"]
        ):
            lease.unlink()
            print("changed")
        else:
            print("unchanged")
else:
    raise ValueError("Operación desconocida")
