"""Dispatch tables point to supported roles."""

from conftest import ROOT
from validate_v2_contracts import dispatch_tables, leaves


def test_dispatch_tables() -> None:
    tables = dispatch_tables()
    assert set(tables) == {
        f"strategy_gp_{name}_dispatch"
        for name in ("linux", "windows", "api", "database", "k8s")
    } | {"strategy_golden_path_dispatch"}
    for table in tables.values():
        assert "mobile" not in str(table).lower()
        assert "php" not in str(table).lower()
        assert all((ROOT / "roles" / role).is_dir() for role in leaves(table))
