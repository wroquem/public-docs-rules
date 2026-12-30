"""Reference migrator: Flyway Community or BTEQ with an own version table.

Usage: db_migrate.py <flyway|bteq> <history>; JSON on stdin with ``engine``,
``endpoint``, ``port``, ``database``, ``credential`` and ``scripts``.
Credentials never travel in argv.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

SCRIPT = re.compile(r"V(\d+(?:\.\d+)*)__([A-Za-z0-9_]+)\.(sql|js)")
HISTORY = re.compile(r"[a-zA-Z0-9_]+")
HOST = re.compile(r"[A-Za-z0-9.-]+")
NAME = re.compile(r"[A-Za-z0-9_]+")
URLS = {
    "oracle": "jdbc:oracle:thin:@//{host}:{port}/{database}",
    "postgresql": "jdbc:postgresql://{host}:{port}/{database}",
    "mongodb": "mongodb://{host}:{port}/{database}",
}
EXTENSION = {"oracle": "sql", "postgresql": "sql", "teradata": "sql", "mongodb": "js"}


def parse(path: Path) -> re.Match[str]:
    match = SCRIPT.fullmatch(path.name)
    if match is None:
        raise ValueError(f"Script inválido: {path.name}")
    return match


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(tool: str, history: str, request: dict[str, Any]) -> list[Path]:
    engine = request.get("engine")
    if engine not in EXTENSION or tool not in {"flyway", "bteq"}:
        raise ValueError("Herramienta o motor inválido")
    if (tool == "bteq") != (engine == "teradata"):
        raise ValueError("Herramienta incompatible con el motor")
    if not HISTORY.fullmatch(history):
        raise ValueError("Historial inválido")
    if not HOST.fullmatch(str(request.get("endpoint", ""))):
        raise ValueError("Endpoint inválido")
    if engine != "teradata":
        port = request.get("port")
        if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
            raise ValueError("Puerto inválido")
        if not NAME.fullmatch(str(request.get("database", ""))):
            raise ValueError("Base de datos inválida")
    paths = [Path(item) for item in request.get("scripts", [])]
    if not paths:
        raise ValueError("Se requiere al menos un script")
    versions: set[tuple[int, ...]] = set()
    for path in paths:
        match = parse(path)
        if match[3] != EXTENSION[engine] or not path.is_file():
            raise ValueError(f"Script inválido: {path.name}")
        if ".".join(map(str, version_key(match[1]))) != match[1]:
            raise ValueError(f"Versión no canónica: {match[1]}")
        version = version_key(match[1])
        while len(version) > 1 and version[-1] == 0:
            version = version[:-1]
        if version in versions:
            raise ValueError(f"Versión duplicada: {match[1]}")
        versions.add(version)
    return sorted(paths, key=lambda path: version_key(parse(path)[1]))


LOCK = "__lock__"
USER = re.compile(r"[A-Za-z0-9_.$#@-]{1,128}")
PASSWORD = re.compile(r"[A-Za-z0-9_.@#$%^&*+=!~-]{1,256}")


def credentials(request: dict[str, Any]) -> tuple[str, str]:
    value = request["credential"]
    if isinstance(value, str):
        value = json.loads(value)
    user, password = str(value["username"]), str(value["password"])
    if not USER.fullmatch(user) or not PASSWORD.fullmatch(password):
        raise ValueError("Credencial con caracteres no admitidos")
    return user, password


def safe_environment() -> dict[str, str]:
    """Do not expose other job credentials or ambient Flyway settings to clients."""
    return {
        key: os.environ[key]
        for key in (
            "PATH",
            "LANG",
            "LC_ALL",
            "JAVA_HOME",
            "LD_LIBRARY_PATH",
            "COPLIB",
            "COPERR",
            "NLSPATH",
        )
        if key in os.environ
    }


def execute(
    program: list[str],
    password: str,
    env: dict[str, str],
    stdin: str | None,
    cwd: str | None = None,
) -> None:
    """Run a client capturing bytes; redact the password before reporting."""
    result = subprocess.run(
        program,
        input=stdin.encode() if stdin is not None else None,
        capture_output=True,
        check=False,
        env=env,
        cwd=cwd,
    )
    if result.returncode:
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        raise RuntimeError(
            f"{program[0]} terminó con código {result.returncode}\n"
            + output.replace(password, "***")[-2000:]
        )


def run_flyway(history: str, request: dict[str, Any], scripts: list[Path]) -> None:
    user, password = credentials(request)
    with tempfile.TemporaryDirectory(prefix="gp-flyway-") as directory:
        for path in scripts:
            shutil.copy2(path, directory)
        url = URLS[request["engine"]].format(
            host=request["endpoint"],
            port=request["port"],
            database=request["database"],
        )
        env = dict(
            safe_environment(),
            HOME=directory,
            FLYWAY_USER=user,
            FLYWAY_PASSWORD=password,
        )
        execute(
            [
                "flyway",
                f"-url={url}",
                f"-locations=filesystem:{directory}",
                f"-table={history}",
                "-validateOnMigrate=true",
                "-cleanDisabled=true",
                "-outOfOrder=false",
                *(
                    ["-sqlMigrationSuffixes=.js"]
                    if request["engine"] == "mongodb"
                    else []
                ),
                "migrate",
            ],
            password,
            env,
            None,
            directory,
        )


def bteq(request: dict[str, Any], text: str, strict: bool = False) -> None:
    user, password = credentials(request)
    logon = f".LOGON {request['endpoint']}/{user},{password}\n"
    mode = ".SET MAXERROR 1\n" if strict else ""
    execute(
        ["bteq"],
        password,
        safe_environment(),
        ".SET SESSION TRANSACTION BTET\n" + logon + mode + text + ".LOGOFF\n.QUIT 0\n",
    )


def applied_versions(
    history: str, request: dict[str, Any]
) -> dict[str, tuple[str, str]]:
    with tempfile.TemporaryDirectory(prefix="gp-bteq-") as directory:
        report = Path(directory) / "applied.txt"
        bteq(
            request,
            f".SET WIDTH 400\n.SET TITLEDASHES OFF\n.EXPORT REPORT FILE = {report}\n"
            "SELECT 'V|' || version || '|' || checksum || '|' || state "
            f"(TITLE '') FROM {history};\n"
            ".EXPORT RESET\n.IF ERRORCODE <> 0 THEN .QUIT 8\n",
        )
        rows = [line.strip().split("|") for line in report.read_text().splitlines()]
    rows = [row for row in rows if row != [""]]
    if any(len(row) != 4 or row[0] != "V" for row in rows):
        raise ValueError("Historial ilegible: fila con formato inesperado")
    return {row[1]: (row[2], row[3]) for row in rows if row[1] != LOCK}


def lock_bteq(history: str, request: dict[str, Any], token: str) -> None:
    """Take a database-side lock: the unique version key admits one holder."""
    try:
        bteq(
            request,
            f"INSERT INTO {history} (version, description, checksum, state) VALUES "
            f"('{LOCK}', '{token}', '{'0' * 64}', 'locked');\n"
            ".IF ERRORCODE <> 0 THEN .QUIT 8\n",
        )
    except RuntimeError as exc:
        raise RuntimeError(
            "No se obtuvo el bloqueo del historial: ejecución concurrente o "
            "bloqueo huérfano que requiere revisión manual"
        ) from exc


def unlock_bteq(history: str, request: dict[str, Any], token: str) -> None:
    bteq(
        request,
        f"DELETE FROM {history} WHERE version = '{LOCK}' AND state = 'locked' AND description = '{token}';\n"
        ".IF ERRORCODE <> 0 THEN .QUIT 8\n.IF ACTIVITYCOUNT <> 1 THEN .QUIT 8\n",
    )


def run_bteq(history: str, request: dict[str, Any], scripts: list[Path]) -> None:
    bteq(
        request,
        f"CREATE MULTISET TABLE {history} (version VARCHAR(64) NOT NULL, "
        "description VARCHAR(200), checksum CHAR(64) NOT NULL, "
        "state VARCHAR(10) NOT NULL, "
        "installed_on TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP(0)) "
        "UNIQUE PRIMARY INDEX (version);\n"
        ".IF ERRORCODE = 0 THEN .GOTO ready\n.IF ERRORCODE = 3803 THEN .GOTO ready\n"
        ".QUIT 8\n.LABEL ready\n",
    )
    token = uuid.uuid4().hex
    lock_bteq(history, request, token)
    try:
        apply_bteq(history, request, scripts)
    except BaseException as original:
        try:
            unlock_bteq(history, request, token)
        except (RuntimeError, OSError, ValueError) as unlock_error:
            original.add_note(
                f"También falló la liberación del bloqueo: {unlock_error}"
            )
        raise
    else:
        unlock_bteq(history, request, token)


def apply_bteq(history: str, request: dict[str, Any], scripts: list[Path]) -> None:
    contents = {path: path.read_bytes() for path in scripts}
    digests = {
        path: hashlib.sha256(data).hexdigest() for path, data in contents.items()
    }
    known = {parse(path)[1]: path for path in scripts}
    applied = applied_versions(history, request)
    for version, (digest, state) in applied.items():
        if version not in known:
            raise ValueError(f"Versión aplicada ausente de los scripts: {version}")
        if state != "applied":
            raise ValueError(f"Migración incompleta en la versión {version}")
        if digests[known[version]] != digest:
            raise ValueError(f"Checksum modificado en la versión {version}")
    pending = [path for path in scripts if parse(path)[1] not in applied]
    if applied and pending:
        newest = max(version_key(version) for version in applied)
        if version_key(parse(pending[0])[1]) < newest:
            raise ValueError("Migración pendiente anterior a una versión aplicada")
    for path in pending:
        match = parse(path)
        body = contents[path].decode("utf-8").rstrip() + "\n"
        if any(line.lstrip().startswith(".") for line in body.splitlines()):
            raise ValueError(f"El script {path.name} contiene comandos BTEQ")
        if re.search(re.escape(history), body, re.IGNORECASE):
            raise ValueError(f"El script {path.name} referencia la tabla de historial")
        bteq(
            request,
            f"INSERT INTO {history} (version, description, checksum, state) VALUES "
            f"('{match[1]}', '{match[2]}', '{digests[path]}', 'pending');\n"
            f".IF ERRORCODE <> 0 THEN .QUIT 8\n{body}"
            ".IF ERRORCODE <> 0 THEN .QUIT 8\n"
            f"UPDATE {history} SET state = 'applied' WHERE version = '{match[1]}' "
            "AND state = 'pending';\n"
            ".IF ERRORCODE <> 0 THEN .QUIT 8\n.IF ACTIVITYCOUNT <> 1 THEN .QUIT 8\n",
            strict=True,
        )
        applied[match[1]] = (digests[path], "applied")
        if applied_versions(history, request) != applied:
            raise RuntimeError(
                f"El historial no coincide tras la versión {match[1]}: "
                "falta o cambió alguna fila"
            )


def main(argv: list[str]) -> int:
    tool, history = argv
    request = json.load(sys.stdin)
    scripts = validate(tool, history, request)
    (run_flyway if tool == "flyway" else run_bteq)(history, request, scripts)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
