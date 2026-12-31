"""Verify the execution environment image signature by digest before running.

The image reference comes from ``ansible-navigator.yml`` and must equal the one
in ``aap/container-group.yml``. Verification uses ``cosign verify --key`` on the
immutable reference and checks that the signed payload names the same digest.
With ``--run PLAYBOOK`` it then runs ``ansible-navigator`` itself, passing the
verified reference as the image, so no other image can be used.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = re.compile(r"^[A-Za-z0-9._:/-]+@(sha256:[0-9a-f]{64})$")
PLACEHOLDER = "sha256:" + "0" * 64
ALLOWED = {"--mode", "-m", "-i", "--inventory", "-e", "--extra-vars", "-l", "--limit"}


def navigator_image(root: Path = ROOT) -> str:
    data = yaml.safe_load((root / "ansible-navigator.yml").read_text())
    return str(data["ansible-navigator"]["execution-environment"]["image"])


def container_group_image(root: Path = ROOT) -> str:
    data = yaml.safe_load((root / "aap/container-group.yml").read_text())
    pod = yaml.safe_load(data["container_group"]["pod_spec_override"])
    return str(pod["spec"]["containers"][0]["image"])


def digest_of(reference: str) -> str:
    match = REFERENCE.fullmatch(reference)
    if match is None:
        raise ValueError("La imagen debe ser una referencia inmutable por digest")
    return match[1]


def validate(root: Path = ROOT, allow_placeholder: bool = False) -> str:
    reference = navigator_image(root)
    if container_group_image(root) != reference:
        raise ValueError("El navegador y el container group usan imágenes distintas")
    if digest_of(reference) == PLACEHOLDER and not allow_placeholder:
        raise ValueError("El digest es el de ejemplo: sustituirlo por el verificado")
    return reference


def signed_digests(output: str) -> set[str]:
    try:
        entries: list[dict[str, Any]] = json.loads(output)
        return {
            entry["critical"]["image"]["docker-manifest-digest"] for entry in entries
        }
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("Salida de cosign ilegible") from exc


def verify(reference: str, key: Path) -> None:
    if not key.is_absolute() or not key.is_file():
        raise ValueError("La clave pública debe ser una ruta absoluta existente")
    result = subprocess.run(
        ["cosign", "verify", "--key", str(key), reference],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"cosign rechazó la imagen:\n{result.stderr[-2000:]}")
    if signed_digests(result.stdout) != {digest_of(reference)}:
        raise RuntimeError("La firma no corresponde al digest solicitado")


def clean_environment(root: Path) -> dict[str, str]:
    """Use the trusted settings file and discard inherited navigator settings."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("ANSIBLE_NAVIGATOR")
    }
    env["ANSIBLE_NAVIGATOR_CONFIG"] = str((root / "ansible-navigator.yml").resolve())
    return env


def check_extra(extra: list[str]) -> None:
    """Accept only allow-listed navigator options so the image cannot change."""
    expect_value = False
    for argument in extra:
        if expect_value:
            if argument.startswith("-"):
                raise ValueError("Falta el valor de una opción del navegador")
            expect_value = False
        elif argument in {"--syntax-check", "--list-tasks", "--check"}:
            continue
        elif argument.split("=", 1)[0] in ALLOWED:
            expect_value = "=" not in argument
        else:
            raise ValueError(f"Argumento no permitido para el navegador: {argument}")
    if expect_value:
        raise ValueError("Falta el valor de la última opción")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--allow-placeholder", action="store_true")
    parser.add_argument("--run", metavar="PLAYBOOK", help="playbook to run")
    args, extra = parser.parse_known_args(argv)
    try:
        check_extra(extra)
        reference = validate(args.root, args.allow_placeholder)
        verify(reference, args.key)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Firma del EE no verificada: {exc}", file=sys.stderr)
        return 1
    print(f"Firma verificada: {reference}")
    if args.run:
        command = [
            "ansible-navigator",
            "run",
            args.run,
            "--eei",
            reference,
            "--execution-environment",
            "true",
            "--pull-policy",
            "missing",
            *extra,
        ]
        try:
            os.execvpe(command[0], command, clean_environment(args.root))
        except OSError as exc:
            print(f"No se pudo ejecutar el comando: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
