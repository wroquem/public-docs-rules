"""Check that distributed variable files do not define inventory connection keys."""

import json
import re
import sys
import tarfile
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
        found = {
            key
            for key in value
            if isinstance(key, str) and (key in FORBIDDEN or key.startswith("ansible_"))
        }
        for child in value.values():
            found.update(find_forbidden(child))
        return found
    if isinstance(value, list):
        found = set()
        for child in value:
            found.update(find_forbidden(child))
        return found
    return set()


def parse_content(content: str, name: str) -> set[str]:
    """Parse JSON strictly or all YAML documents and inspect their keys."""
    if name.endswith(".json"):
        return find_forbidden(json.loads(content))
    return set().union(*(find_forbidden(doc) for doc in yaml.safe_load_all(content)))


def check_markdown(path: Path) -> set[str]:
    """Inspect fenced YAML and JSON examples, excluding labeled inventory examples."""
    content = path.read_text(encoding="utf-8")
    blocks = re.finditer(
        r"(?m)^```(?:yaml|yml|json)\s*\n(.*?)^```\s*$", content, re.DOTALL
    )
    found: set[str] = set()
    for block in blocks:
        preceding = content[: block.start()].rstrip().splitlines()
        if preceding and preceding[-1] in {
            "<!-- checker: inventory -->",
            "<!-- checker: configuration -->",
        }:
            continue
        for line in block.group(1).splitlines():
            match = re.match(r'^\s*["\']?([a-zA-Z_][a-zA-Z_0-9]*)["\']?\s*:', line)
            if match:
                key = match.group(1)
                if key in FORBIDDEN or (key.startswith("ansible_")):
                    found.add(key)
        # JSON commonly places several keys on one line.
        try:
            found.update(find_forbidden(json.loads(block.group(1))))
        except json.JSONDecodeError:
            try:
                found.update(parse_content(block.group(1), "example.yml"))
            except yaml.YAMLError:
                # Some documentation blocks are intentionally incomplete fragments.
                pass
    return found


def check(root: Path) -> list[str]:
    """Check YAML under vars directories and examples, failing closed on parse errors."""
    paths: set[Path] = set()
    for pattern in (
        "**/vars/**/*.yml",
        "**/vars/**/*.yaml",
        "examples/**/*.yml",
        "examples/**/*.yaml",
        "**/vars/**/*.json",
        "examples/**/*.json",
        "examples/**/*.tar.gz",
        "examples/**/*.md",
    ):
        paths.update(root.glob(pattern))
    guide = root.parent / "docs/ansible/golden-path-deploy-k8s/index.md"
    if guide.is_file():
        paths.add(guide)
    errors = []
    for path in sorted(paths):
        if path.is_relative_to(root / "inventories"):
            continue
        try:
            if path.suffix == ".md":
                keys = check_markdown(path)
            elif path.name.endswith(".tar.gz"):
                keys = set()
                with tarfile.open(path, "r:gz") as archive:
                    for member in archive:
                        if member.isfile() and member.name.endswith(
                            (".yml", ".yaml", ".json")
                        ):
                            member_stream = archive.extractfile(member)
                            if member_stream is not None:
                                keys.update(
                                    parse_content(
                                        member_stream.read().decode("utf-8"),
                                        member.name,
                                    )
                                )
            else:
                keys = parse_content(path.read_text(encoding="utf-8"), path.name)
            if keys:
                errors.append(
                    f"{path}: variables de conexión: {', '.join(sorted(keys))}"
                )
        except (
            OSError,
            UnicodeError,
            yaml.YAMLError,
            json.JSONDecodeError,
            tarfile.TarError,
        ) as exc:
            errors.append(f"{path}: {exc}")
    return errors


def main() -> int:
    errors = check(ROOT)
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
