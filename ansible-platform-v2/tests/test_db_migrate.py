"""Exercise the reference migrator with fake Flyway and BTEQ executables."""

import importlib.util
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

spec = importlib.util.spec_from_file_location(
    "db_migrate",
    Path(__file__).resolve().parents[1] / "roles/db_migration_ops/files/db_migrate.py",
)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

CREDENTIAL = json.dumps({"username": "svc", "password": "s3cret"})


def fake(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env python3\nimport os, sys\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def scripts(tmp_path: Path, names: list[str], text: str = "SELECT 1;") -> list[str]:
    result = []
    for name in names:
        path = tmp_path / name
        path.write_text(text)
        result.append(str(path))
    return result


def request(engine: str, files: list[str]) -> dict[str, Any]:
    return {
        "engine": engine,
        "endpoint": "db.example.com",
        "port": 5432,
        "database": "orders",
        "credential": CREDENTIAL,
        "scripts": files,
    }


@pytest.fixture
def bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "bin"
    directory.mkdir()
    monkeypatch.setenv("PATH", f"{directory}:/usr/bin:/bin")
    monkeypatch.setenv("GP_FAKE_LOG", str(tmp_path / "calls.jsonl"))
    monkeypatch.setattr(module, "safe_environment", lambda: dict(os.environ))
    return directory


def calls(tmp_path: Path) -> list[dict[str, Any]]:
    log = tmp_path / "calls.jsonl"
    return (
        [json.loads(line) for line in log.read_text().splitlines()]
        if log.exists()
        else []
    )


def test_flyway_uses_environment_for_credentials(tmp_path: Path, bin_dir: Path) -> None:
    fake(
        bin_dir / "flyway",
        "import json\nfiles = sorted(os.listdir([a for a in sys.argv if a.startswith('-locations')][0].split(':', 1)[1]))\n"
        "open(os.environ['GP_FAKE_LOG'], 'a').write(json.dumps({'argv': sys.argv[1:], 'user': os.environ['FLYWAY_USER'], 'password': os.environ['FLYWAY_PASSWORD'], 'files': files}) + '\\n')\n",
    )
    files = scripts(tmp_path, ["V2__more.sql", "V1__create_orders.sql"])
    module.run_flyway(
        "hist",
        request("postgresql", files),
        module.validate("flyway", "hist", request("postgresql", files)),
    )
    [call] = calls(tmp_path)
    assert call["files"] == ["V1__create_orders.sql", "V2__more.sql"]
    assert "-url=jdbc:postgresql://db.example.com:5432/orders" in call["argv"]
    assert "-table=hist" in call["argv"] and "-cleanDisabled=true" in call["argv"]
    assert (call["user"], call["password"]) == ("svc", "s3cret")
    assert "s3cret" not in json.dumps(call["argv"])


def test_clients_do_not_inherit_other_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANSIBLE_SECRET_OTHER", "secret")
    monkeypatch.setenv("FLYWAY_CLEANONVALIDATIONERROR", "true")
    env = module.safe_environment()
    assert "ANSIBLE_SECRET_OTHER" not in env
    assert "FLYWAY_CLEANONVALIDATIONERROR" not in env


def test_client_processes_receive_only_allowed_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "bin"
    directory.mkdir()
    log = tmp_path / "env.jsonl"
    for program in ("flyway", "bteq"):
        fake(
            directory / program,
            f"import json\nopen({str(log)!r}, 'a').write(json.dumps(dict(os.environ)) + '\\n')\n",
        )
    monkeypatch.setenv("PATH", f"{directory}:/usr/bin:/bin")
    monkeypatch.setenv("ANSIBLE_SECRET_OTHER", "do-not-inherit")
    monkeypatch.setenv("FLYWAY_CLEANONVALIDATIONERROR", "true")
    monkeypatch.setenv("COPLIB", "/opt/teradata/lib")
    files = scripts(tmp_path, ["V1__a.sql"])
    data = request("postgresql", files)
    module.run_flyway("hist", data, module.validate("flyway", "hist", data))
    module.bteq(request("teradata", files), "SELECT 1;\n")
    environments = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(environments) == 2
    for env in environments:
        assert "ANSIBLE_SECRET_OTHER" not in env
        assert "FLYWAY_CLEANONVALIDATIONERROR" not in env
        assert env["COPLIB"] == "/opt/teradata/lib"
    assert environments[0]["FLYWAY_USER"] == "svc"
    assert "FLYWAY_PASSWORD" not in environments[1]


def test_mongodb_uses_native_url_and_javascript_suffix(
    tmp_path: Path, bin_dir: Path
) -> None:
    fake(
        bin_dir / "flyway",
        "import json\nopen(os.environ['GP_FAKE_LOG'], 'a').write(json.dumps({'argv': sys.argv[1:]}) + '\\n')\n",
    )
    files = scripts(tmp_path, ["V1__a.js"])
    data = request("mongodb", files)
    module.run_flyway("hist", data, module.validate("flyway", "hist", data))
    [call] = calls(tmp_path)
    assert "-url=mongodb://db.example.com:5432/orders" in call["argv"]
    assert "-sqlMigrationSuffixes=.js" in call["argv"]


def test_credentials_accept_mapping_and_json() -> None:
    assert module.credentials({"credential": CREDENTIAL}) == ("svc", "s3cret")
    assert module.credentials({"credential": json.loads(CREDENTIAL)}) == (
        "svc",
        "s3cret",
    )


def test_unlock_matches_lock_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    statements: list[str] = []
    monkeypatch.setattr(
        module, "bteq", lambda request, text, strict=False: statements.append(text)
    )
    module.lock_bteq("hist", {}, "owner123")
    module.unlock_bteq("hist", {}, "owner123")
    assert "'owner123'" in statements[0]
    assert "description = 'owner123'" in statements[1]
    assert "ACTIVITYCOUNT <> 1" in statements[1]


@pytest.mark.parametrize(
    ("tool", "engine", "name", "message"),
    [
        ("liquibase", "oracle", "V1__a.sql", "inválido"),
        ("bteq", "oracle", "V1__a.sql", "incompatible"),
        ("flyway", "teradata", "V1__a.sql", "incompatible"),
        ("flyway", "oracle", "V1__a.js", "Script inválido"),
        ("flyway", "mongodb", "V1__a.sql", "Script inválido"),
        ("flyway", "oracle", "001-create.sql", "Script inválido"),
    ],
)
def test_validate_rejects_invalid_contract(
    tmp_path: Path, tool: str, engine: str, name: str, message: str
) -> None:
    files = scripts(tmp_path, [name])
    with pytest.raises(ValueError, match=message):
        module.validate(tool, "hist", request(engine, files))


def test_validate_rejects_bad_connection_and_duplicates(tmp_path: Path) -> None:
    files = scripts(tmp_path, ["V1__a.sql"])
    for key, value in [
        ("endpoint", "a b"),
        ("port", 0),
        ("database", "a;b"),
        ("port", True),
    ]:
        bad = dict(request("oracle", files), **{key: value})
        with pytest.raises(ValueError):
            module.validate("flyway", "hist", bad)
    with pytest.raises(ValueError, match="Historial"):
        module.validate("flyway", "bad name", request("oracle", files))
    other = tmp_path / "x"
    other.mkdir()
    twin = scripts(other, ["V1__a.sql"])
    with pytest.raises(ValueError, match="duplicada"):
        module.validate("flyway", "hist", request("oracle", files + twin))
    equivalent = scripts(other, ["V1.0__same.sql"])
    with pytest.raises(ValueError, match="duplicada"):
        module.validate("flyway", "hist", request("oracle", files + equivalent))
    with pytest.raises(ValueError, match="al menos"):
        module.validate("flyway", "hist", request("oracle", []))


def test_versions_sort_numerically(tmp_path: Path) -> None:
    files = scripts(tmp_path, ["V10__c.sql", "V2__b.sql", "V1.5__a.sql"])
    ordered = module.validate("flyway", "hist", request("oracle", files))
    assert [path.name for path in ordered] == ["V1.5__a.sql", "V2__b.sql", "V10__c.sql"]


BTEQ = """import json, re
stdin = sys.stdin.read()
open(os.environ['GP_FAKE_LOG'], 'a').write(json.dumps({'stdin': stdin, 'argv': sys.argv[1:]}) + '\\n')
state = os.environ['GP_FAKE_LOG'] + '.state'
rows = json.load(open(state)) if os.path.exists(state) else {}
if not os.path.exists(state):
    for row in os.environ.get('GP_FAKE_APPLIED', '').split():
        _, v, c, s = row.split('|')
        rows[v] = [c, s]
lock = re.search(r"VALUES \\('__lock__'", stdin)
if lock:
    if '__lock__' in rows:
        sys.exit(8)
    rows['__lock__'] = ['0' * 64, 'locked']
if "DELETE FROM" in stdin and "__lock__" in stdin:
    rows.pop('__lock__', None)
for version, checksum in re.findall(r"VALUES \\('([^']+)', '[^']+', '([0-9a-f]+)', 'pending'\\)", stdin):
    rows[version] = [checksum, 'pending']
if not os.environ.get('GP_FAKE_NOUPDATE'):
    for version in re.findall(r"SET state = 'applied' WHERE version = '([^']+)'", stdin):
        rows[version][1] = 'applied'
json.dump(rows, open(state, 'w'))
if 'EXPORT REPORT FILE' in stdin:
    path = stdin.split('EXPORT REPORT FILE = ', 1)[1].split('\\n', 1)[0]
    lines = ''.join(f'V|{v}|{c}|{s}\\n' for v, (c, s) in rows.items())
    open(path, 'w').write(os.environ.get('GP_FAKE_RAW', lines))
"""


def teradata(tmp_path: Path, names: list[str]) -> tuple[dict[str, Any], list[Path]]:
    files = scripts(tmp_path, names, "CREATE TABLE t (id INT);")
    data: dict[str, Any] = {
        "engine": "teradata",
        "endpoint": "td.example.com",
        "credential": CREDENTIAL,
        "scripts": files,
    }
    return data, module.validate("bteq", "hist", data)


def test_bteq_creates_history_and_records_checksum(
    tmp_path: Path, bin_dir: Path
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql", "V2__b.sql"])
    module.run_bteq("hist", data, paths)
    texts = [call["stdin"] for call in calls(tmp_path)]
    assert "CREATE MULTISET TABLE hist" in texts[0]
    assert all(call["argv"] == [] for call in calls(tmp_path))
    inserts = [
        text for text in texts if "INSERT INTO hist" in text and "'pending'" in text
    ]
    assert len(inserts) == 2
    assert module.checksum(paths[0]) in inserts[0] and "'1'" in inserts[0]
    assert "'pending'" in inserts[0] and "SET state = 'applied'" in inserts[0]
    assert ".LOGON td.example.com/svc,s3cret" in texts[0]


def test_bteq_skips_applied_and_rejects_changed_checksum(
    tmp_path: Path, bin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql", "V2__b.sql"])
    monkeypatch.setenv("GP_FAKE_APPLIED", f"V|1|{module.checksum(paths[0])}|applied\n")
    module.run_bteq("hist", data, paths)
    inserts = [
        c["stdin"]
        for c in calls(tmp_path)
        if "INSERT INTO hist" in c["stdin"] and "'pending'" in c["stdin"]
    ]
    assert len(inserts) == 1 and "'2'" in inserts[0]
    (tmp_path / "calls.jsonl.state").unlink()
    monkeypatch.setenv("GP_FAKE_APPLIED", "V|1|" + "0" * 64 + "|applied\n")
    with pytest.raises(ValueError, match="Checksum modificado"):
        module.run_bteq("hist", data, paths)


def test_bteq_rejects_pending_before_applied(
    tmp_path: Path, bin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql", "V3__c.sql"])
    monkeypatch.setenv("GP_FAKE_APPLIED", f"V|3|{module.checksum(paths[1])}|applied\n")
    with pytest.raises(ValueError, match="anterior"):
        module.run_bteq("hist", data, paths)


def test_bteq_failure_stops_before_recording(tmp_path: Path, bin_dir: Path) -> None:
    fake(bin_dir / "bteq", BTEQ + "if 'CREATE TABLE t' in stdin:\n    sys.exit(8)\n")
    data, paths = teradata(tmp_path, ["V1__a.sql"])
    with pytest.raises(RuntimeError, match="código 8") as error:
        module.run_bteq("hist", data, paths)
    assert "s3cret" not in str(error.value)
    [call] = [c for c in calls(tmp_path) if "CREATE TABLE t" in c["stdin"]]
    text = call["stdin"]
    assert ".SET MAXERROR 1" in text
    script = text.index("CREATE TABLE t")
    assert text.index("'pending'") < script < text.index("SET state = 'applied'")
    assert text.index(".IF ERRORCODE <> 0 THEN .QUIT 8", script) < text.index(
        "SET state = 'applied'"
    )


def test_bteq_rejects_incomplete_and_missing_applied_versions(
    tmp_path: Path, bin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql", "V2__b.sql"])
    monkeypatch.setenv("GP_FAKE_APPLIED", f"V|1|{module.checksum(paths[0])}|pending\n")
    with pytest.raises(ValueError, match="incompleta"):
        module.run_bteq("hist", data, paths)
    (tmp_path / "calls.jsonl.state").unlink()
    monkeypatch.setenv("GP_FAKE_APPLIED", "V|0.9|" + "0" * 64 + "|applied\n")
    with pytest.raises(ValueError, match="ausente"):
        module.run_bteq("hist", data, paths)


@pytest.mark.parametrize(
    "credential",
    [
        {"username": "svc\n.OS rm -rf /", "password": "x"},
        {"username": "svc", "password": "pa\nss"},
        {"username": "svc", "password": "a,b"},
        {"username": "svc", "password": "a;b"},
        {"username": "svc", "password": 'a"b'},
        {"username": "svc", "password": "a b"},
    ],
)
def test_credentials_with_control_characters_are_rejected(
    credential: dict[str, str],
) -> None:
    with pytest.raises(ValueError, match="Credencial"):
        module.credentials({"credential": json.dumps(credential)})


def test_script_content_is_read_once(tmp_path: Path, bin_dir: Path) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql"])
    module.run_bteq("hist", data, paths)
    [insert] = [
        c["stdin"]
        for c in calls(tmp_path)
        if "INSERT INTO hist" in c["stdin"] and "'pending'" in c["stdin"]
    ]
    assert module.checksum(paths[0]) in insert


def test_flyway_failure_redacts_the_password(tmp_path: Path, bin_dir: Path) -> None:
    fake(
        bin_dir / "flyway",
        "print('login failed for ' + os.environ['FLYWAY_PASSWORD'], file=sys.stderr)\nsys.exit(1)\n",
    )
    files = scripts(tmp_path, ["V1__a.sql"])
    data = request("postgresql", files)
    with pytest.raises(RuntimeError, match="código 1") as error:
        module.run_flyway("hist", data, module.validate("flyway", "hist", data))
    assert "s3cret" not in str(error.value) and "***" in str(error.value)


def test_non_canonical_versions_are_rejected(tmp_path: Path) -> None:
    files = scripts(tmp_path, ["V01__a.sql"])
    with pytest.raises(ValueError, match="canónica"):
        module.validate("flyway", "hist", request("oracle", files))


def test_malformed_history_rows_fail_closed(
    tmp_path: Path, bin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql"])
    monkeypatch.setenv("GP_FAKE_RAW", "V|1|truncated\n")
    with pytest.raises(ValueError, match="ilegible"):
        module.run_bteq("hist", data, paths)


def test_bteq_session_mode_is_explicit(tmp_path: Path, bin_dir: Path) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql"])
    module.run_bteq("hist", data, paths)
    assert all(
        call["stdin"].startswith(".SET SESSION TRANSACTION BTET\n.LOGON")
        for call in calls(tmp_path)
    )


def test_history_creation_tolerates_existing_table_and_update_is_counted(
    tmp_path: Path, bin_dir: Path
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql"])
    module.run_bteq("hist", data, paths)
    texts = [call["stdin"] for call in calls(tmp_path)]
    assert "CREATE MULTISET TABLE hist" in texts[0] and "MAXERROR" not in texts[0]
    [update] = [text for text in texts if "SET state = 'applied'" in text]
    assert ".IF ACTIVITYCOUNT <> 1 THEN .QUIT 8" in update and "MAXERROR 1" in update


def test_script_cannot_reference_the_history_table(
    tmp_path: Path, bin_dir: Path
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    files = scripts(tmp_path, ["V1__a.sql"], "DELETE FROM Hist;")
    data = {
        "engine": "teradata",
        "endpoint": "td.example.com",
        "credential": CREDENTIAL,
    }
    paths = module.validate("bteq", "hist", dict(data, scripts=files))
    with pytest.raises(ValueError, match="historial"):
        module.run_bteq("hist", data, paths)


def test_undecodable_output_is_redacted_without_crashing(
    tmp_path: Path, bin_dir: Path
) -> None:
    fake(
        bin_dir / "flyway",
        "sys.stderr.buffer.write(b'\\xff\\xfe pw=' + os.environ['FLYWAY_PASSWORD'].encode())\nsys.exit(2)\n",
    )
    files = scripts(tmp_path, ["V1__a.sql"])
    data = request("postgresql", files)
    with pytest.raises(RuntimeError, match="código 2") as error:
        module.run_flyway("hist", data, module.validate("flyway", "hist", data))
    assert "s3cret" not in str(error.value)


@pytest.mark.parametrize("line", [".SET MAXERROR 0", "  .QUIT 0", ".OS id"])
def test_scripts_cannot_contain_bteq_commands(
    tmp_path: Path, bin_dir: Path, line: str
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    files = scripts(tmp_path, ["V1__a.sql"], f"SELECT 1;\n{line}\n")
    data = {
        "engine": "teradata",
        "endpoint": "td.example.com",
        "credential": CREDENTIAL,
    }
    paths = module.validate("bteq", "hist", dict(data, scripts=files))
    with pytest.raises(ValueError, match="comandos BTEQ"):
        module.run_bteq("hist", data, paths)


def test_version_must_be_recorded_as_applied_after_execution(
    tmp_path: Path, bin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql"])
    monkeypatch.setenv("GP_FAKE_NOUPDATE", "1")
    with pytest.raises(RuntimeError, match="historial no coincide"):
        module.run_bteq("hist", data, paths)


def test_history_rows_altered_by_a_script_are_detected(
    tmp_path: Path, bin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake(
        bin_dir / "bteq",
        BTEQ
        + "if 'CREATE TABLE t' in stdin:\n    rows.pop('1', None)\n    json.dump(rows, open(state, 'w'))\n",
    )
    data, paths = teradata(tmp_path, ["V1__a.sql", "V2__b.sql"])
    monkeypatch.setenv("GP_FAKE_APPLIED", f"V|1|{module.checksum(paths[0])}|applied")
    with pytest.raises(RuntimeError, match="historial no coincide"):
        module.run_bteq("hist", data, paths)


def test_concurrent_run_is_rejected_by_the_database_lock(
    tmp_path: Path, bin_dir: Path
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql"])
    (tmp_path / "calls.jsonl.state").write_text(
        json.dumps({"__lock__": ["0" * 64, "locked"]})
    )
    with pytest.raises(RuntimeError, match="bloqueo del historial"):
        module.run_bteq("hist", data, paths)
    assert not any("CREATE TABLE t" in call["stdin"] for call in calls(tmp_path))


def test_lock_is_released_after_success_and_after_failure(
    tmp_path: Path, bin_dir: Path
) -> None:
    fake(bin_dir / "bteq", BTEQ)
    data, paths = teradata(tmp_path, ["V1__a.sql"])
    module.run_bteq("hist", data, paths)
    state = tmp_path / "calls.jsonl.state"
    assert "__lock__" not in json.loads(state.read_text())
    state.unlink()
    fake(bin_dir / "bteq", BTEQ + "if 'CREATE TABLE t' in stdin:\n    sys.exit(8)\n")
    with pytest.raises(RuntimeError, match="código 8"):
        module.run_bteq("hist", data, paths)
    assert "__lock__" not in json.loads(state.read_text())
