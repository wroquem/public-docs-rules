"""Keep connection variables inside inventories."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONNECTION = re.compile(
    r"\bansible_(?:host|user|password|connection|port|ssh_\w+|winrm_\w+|become_\w+)\s*:"
)


def validate(root: Path = ROOT) -> list[str]:
    errors = []
    for path in root.rglob("*"):
        if (
            path.is_file()
            and path.suffix in {".yml", ".yaml"}
            and "inventories" not in path.relative_to(root).parts
        ):
            for number, line in enumerate(path.read_text().splitlines(), 1):
                if CONNECTION.search(line.split("#", 1)[0]):
                    errors.append(
                        f"{path}:{number}: connection variable outside inventory"
                    )
    return errors


def main() -> int:
    errors = validate()
    print("\n".join(errors) if errors else "Connection variables: OK")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
