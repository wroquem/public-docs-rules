"""Check that distributed variable files do not define inventory connection keys."""

import sys
from pathlib import Path
from typing import Any

import yaml

FORBIDDEN = frozenset(
    {"deploy_k8s_namespace", "deploy_k8s_cluster", "deploy_k8s_credentials"}
)
ROOT = Path(__file__).resolve().parents[1]


def find_forbidden(value: Any) -> set[str]:
    """Find forbidden mapping keys recursively, including nested lists."""
    if isinstance(value, dict):
        found = {key for key in value if isinstance(key, str) and key in FORBIDDEN}
        for child in value.values():
            found.update(find_forbidden(child))
        return found
    if isinstance(value, list):
        found = set()
        for child in value:
            found.update(find_forbidden(child))
        return found
    return set()


def check(root: Path) -> list[str]:
    """Check YAML under vars directories and examples, failing closed on parse errors."""
    paths: set[Path] = set()
    for pattern in (
        "**/vars/**/*.yml",
        "**/vars/**/*.yaml",
        "examples/**/*.yml",
        "examples/**/*.yaml",
    ):
        paths.update(root.glob(pattern))
    errors = []
    for path in sorted(paths):
        if "inventories" in path.relative_to(root).parts:
            continue
        try:
            with path.open(encoding="utf-8") as stream:
                keys = set().union(
                    *(find_forbidden(doc) for doc in yaml.safe_load_all(stream))
                )
            if keys:
                errors.append(
                    f"{path}: variables de conexión: {', '.join(sorted(keys))}"
                )
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            errors.append(f"{path}: {exc}")
    return errors


def main() -> int:
    errors = check(ROOT)
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
