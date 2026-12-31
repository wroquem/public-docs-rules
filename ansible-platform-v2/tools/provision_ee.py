"""Verificar la firma y aprovisionar el EE y el grupo en el controlador."""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import yaml
from verify_ee_signature import ROOT, validate, verify


def apply(url: str, token: str, collection: str, payload: dict[str, Any]) -> None:
    """Crear o actualizar por nombre, rechazando nombres ambiguos."""
    endpoint = f"{url}/api/v2/{collection}/"

    def request(target: str, method: str, data: dict[str, Any] | None = None) -> Any:
        body = json.dumps(data).encode() if data is not None else None
        req = Request(
            target,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )
        with urlopen(req, timeout=30) as response:  # nosec: HTTPS validated below
            return json.load(response)

    result = request(endpoint + "?" + urlencode({"name": payload["name"]}), "GET")
    matches = [item for item in result["results"] if item["name"] == payload["name"]]
    if result["next"] or len(matches) > 1:
        raise ValueError("La búsqueda de recursos es ambigua")
    if matches:
        request(f"{endpoint}{int(matches[0]['id'])}/", "PATCH", payload)
    else:
        request(endpoint, "POST", payload)


def provision(
    root: Path, key: Path, url: str, token: str, ee_name: str, credential_id: int
) -> None:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("El controlador debe ser una URL HTTPS de origen")
    if not token or not ee_name.strip() or credential_id <= 0:
        raise ValueError("Se requieren token y nombre del EE")
    reference = validate(root)
    verify(reference, key)
    group = yaml.safe_load((root / "aap/container-group.yml").read_text())[
        "container_group"
    ]
    pod = yaml.safe_load(group["pod_spec_override"])
    containers = pod["spec"]["containers"]
    if len(containers) != 1 or containers[0]["image"] != reference:
        raise ValueError("El grupo debe usar únicamente la imagen verificada")
    group["credential"] = credential_id
    apply(
        url.rstrip("/"),
        token,
        "execution_environments",
        {"name": ee_name, "image": reference},
    )
    apply(url.rstrip("/"), token, "instance_groups", group)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--controller", required=True)
    parser.add_argument("--ee-name", required=True)
    parser.add_argument("--credential-id", type=int, required=True)
    args = parser.parse_args()
    try:
        provision(
            ROOT,
            args.key,
            args.controller,
            os.environ.get("CONTROLLER_TOKEN", ""),
            args.ee_name,
            args.credential_id,
        )
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"Aprovisionamiento fallido: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
