#!/usr/bin/env python3
"""Construye los paquetes .tar.gz de los ejemplos deploy-k8s-render y sincroniza su SHA-256.

Destino: estación de trabajo o runner de CI; nivel: herramienta liviana; dueño: equipo de plataforma. Versión: 1.0.0.

Cada caso tiene package/<caso>/values-<env>.yaml. El paquete contiene ese archivo en la raíz, sin directorio
contenedor, que es lo que espera strategy_deploy_k8s al extraer. La construcción es determinista (fechas, propietarios y
compresión fijos), así que el SHA-256 solo cambia si cambia el contenido.

Uso:
    python3 examples/deploy-k8s-render/construir_paquetes.py              # construye artefactos/ y actualiza vars/
    python3 examples/deploy-k8s-render/construir_paquetes.py --verificar  # falla si artefactos/ o vars/ no coinciden
    python3 examples/deploy-k8s-render/construir_paquetes.py --caso 11-completo
    python3 examples/deploy-k8s-render/construir_paquetes.py --resolver /ruta/privada/valores.json --salida /ruta/privada/paquetes

Con --resolver (o la variable DEPLOY_K8S_RESOLVER) se sustituyen las referencias secretref:// de secret.data por los
valores de un archivo JSON {"secretref://...": "valor"} que vive fuera del repositorio. La sustitución ocurre en una copia
temporal; el paquete definitivo y su SHA-256 se escriben en --salida (o DEPLOY_K8S_SALIDA), también fuera del repositorio.
Nunca se modifican artefactos/ ni vars/, y falla si alguna referencia queda sin resolver.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import sys
import tarfile
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
PATRON_SHA = re.compile(r"^(deploy_k8s_artifact_sha256: )'[0-9a-f]{64}'$", re.MULTILINE)
PATRON_SHA_ANY = re.compile(r"^(deploy_k8s_artifact_sha256: )'[^']*'$", re.MULTILINE)
PATRON_REFERENCIA = re.compile(r"""secretref://[^\s'",]+""")
ENV_RESOLVER = "DEPLOY_K8S_RESOLVER"
ENV_SALIDA = "DEPLOY_K8S_SALIDA"


def casos(raiz: Path = RAIZ) -> list[str]:
    """Nombres de caso: un directorio por caso bajo package/."""
    return sorted(p.name for p in (raiz / "package").iterdir() if p.is_dir())


def archivo_values(raiz: Path, caso: str) -> Path:
    """Único values-<env>.yaml del caso."""
    encontrados = sorted((raiz / "package" / caso).glob("values-*.yaml"))
    if len(encontrados) != 1:
        raise ValueError(
            f"{caso}: se esperaba un único values-<env>.yaml y hay {len(encontrados)}"
        )
    return encontrados[0]


def empaquetar(values: Path) -> bytes:
    """tar.gz determinista con el archivo de valores en la raíz."""
    buffer = io.BytesIO()
    with (
        gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0, compresslevel=9) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar,
    ):
        datos = values.read_bytes()
        info = tarfile.TarInfo(values.name)
        info.size = len(datos)
        info.mtime = 0
        info.mode = 0o644
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        tar.addfile(info, io.BytesIO(datos))
    return buffer.getvalue()


def construir(raiz: Path, caso: str, verificar: bool) -> list[str]:
    """Construye un caso; con verificar solo compara. Devuelve los problemas encontrados."""
    paquete = empaquetar(archivo_values(raiz, caso))
    sha = hashlib.sha256(paquete).hexdigest()
    destino = raiz / "artefactos" / f"{caso}.tar.gz"
    vars_caso = raiz / "vars" / f"{caso}.yml"
    texto = vars_caso.read_text(encoding="utf-8")
    problemas: list[str] = []
    if verificar:
        if not destino.is_file() or destino.read_bytes() != paquete:
            problemas.append(
                f"{caso}: artefactos/{destino.name} no coincide con package/{caso}"
            )
        if f"deploy_k8s_artifact_sha256: '{sha}'" not in texto:
            problemas.append(f"{caso}: deploy_k8s_artifact_sha256 no es {sha}")
        return problemas
    if not PATRON_SHA_ANY.search(texto):
        return [f"{caso}: vars sin deploy_k8s_artifact_sha256 entre comillas simples"]
    destino.parent.mkdir(exist_ok=True)
    destino.write_bytes(paquete)
    vars_caso.write_text(PATRON_SHA_ANY.sub(rf"\g<1>'{sha}'", texto), encoding="utf-8")
    print(f"{caso}: artefactos/{destino.name} sha256={sha}")
    return problemas


def raiz_repositorio(inicio: Path) -> Path | None:
    """Directorio del repositorio Git que contiene a inicio, si existe."""
    for candidato in (inicio, *inicio.parents):
        if (candidato / ".git").exists():
            return candidato
    return None


def exigir_fuera_del_repositorio(ruta: Path, raiz: Path, etiqueta: str) -> None:
    """Falla si la ruta cae dentro del repositorio que contiene a raiz."""
    repo = raiz_repositorio(raiz.resolve())
    destino = ruta.resolve()
    if repo is not None and (destino == repo or repo in destino.parents):
        raise ValueError(
            f"{etiqueta} debe estar fuera del repositorio ({repo}): {destino}"
        )


def cargar_resueltos(ruta: Path) -> dict[str, str]:
    """Lee el JSON {referencia: valor}; todas las claves son secretref:// y los valores, cadenas."""
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(
            f"no se pudo leer el archivo de valores resueltos: {error}"
        ) from error
    if not isinstance(datos, dict) or not all(
        isinstance(k, str) and k.startswith("secretref://") and isinstance(v, str)
        for k, v in datos.items()
    ):
        raise ValueError(
            "el archivo de valores resueltos debe ser un objeto JSON {'secretref://...': 'valor'}"
        )
    return datos


def sustituir(texto: str, resueltos: dict[str, str], origen: str) -> str:
    """Sustituye cada referencia secretref:// fuera de comentarios por su valor como escalar entre comillas.

    Falla, sin mostrar valores, si alguna referencia no tiene valor resuelto.
    """
    sin_resolver: list[str] = []

    def reemplazo(coincidencia: re.Match[str]) -> str:
        referencia = coincidencia.group(0)
        if referencia not in resueltos:
            sin_resolver.append(referencia)
            return referencia
        return json.dumps(resueltos[referencia], ensure_ascii=False)

    lineas = [
        linea
        if linea.lstrip().startswith("#")
        else PATRON_REFERENCIA.sub(reemplazo, linea)
        for linea in texto.splitlines(keepends=True)
    ]
    if sin_resolver:
        raise ValueError(
            f"{origen}: referencias sin resolver: {', '.join(sorted(set(sin_resolver)))}"
        )
    return "".join(lineas)


def construir_resuelto(
    raiz: Path, caso: str, resueltos: dict[str, str], salida: Path
) -> str:
    """Empaqueta el caso con las referencias sustituidas en una copia temporal; devuelve el SHA-256.

    Escribe <salida>/<caso>.tar.gz y <salida>/<caso>.sha256 con permisos 0600. El repositorio no se toca.
    """
    original = archivo_values(raiz, caso)
    with tempfile.TemporaryDirectory(prefix="resolver-") as tmp:
        copia = Path(tmp) / original.name
        copia.write_text(
            sustituir(original.read_text(encoding="utf-8"), resueltos, caso),
            encoding="utf-8",
        )
        copia.chmod(0o600)
        paquete = empaquetar(copia)
    sha = hashlib.sha256(paquete).hexdigest()
    salida.mkdir(parents=True, exist_ok=True)
    archivos = (
        (salida / f"{caso}.tar.gz", paquete),
        (salida / f"{caso}.sha256", f"{sha}\n".encode()),
    )
    for destino, _ in archivos:
        if destino.is_symlink():
            raise ValueError(f"el destino es un enlace simbólico: {destino}")
    for destino, contenido in archivos:
        escribir_privado(destino, contenido)
    return sha


def escribir_privado(destino: Path, contenido: bytes) -> None:
    """Escribe el archivo con permisos 0600, también si ya existía, y sin seguir enlaces simbólicos."""
    if destino.is_symlink():
        raise ValueError(f"el destino es un enlace simbólico: {destino}")
    # O_NOFOLLOW cubre la carrera entre la comprobación y la apertura; O_TRUNC va después de abrir sin seguir enlaces.
    try:
        descriptor = os.open(
            destino, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_TRUNC, 0o600
        )
    except OSError as error:
        raise ValueError(f"no se pudo escribir {destino}: {error}") from error
    with os.fdopen(descriptor, "wb") as archivo:
        os.fchmod(archivo.fileno(), 0o600)
        archivo.write(contenido)


def main_resolver(args: argparse.Namespace, seleccion: list[str]) -> int:
    """Modo --resolver: construye los paquetes definitivos en --salida y muestra su SHA-256."""
    if args.verificar or args.salida is None:
        print("--resolver excluye --verificar y exige --salida", file=sys.stderr)
        return 2
    try:
        exigir_fuera_del_repositorio(args.resolver, args.raiz, "--resolver")
        exigir_fuera_del_repositorio(args.salida, args.raiz, "--salida")
        resueltos = cargar_resueltos(args.resolver)
        for caso in seleccion:
            sha = construir_resuelto(args.raiz, caso, resueltos, args.salida)
            print(f"{caso}: {args.salida / (caso + '.tar.gz')} sha256={sha}")
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--verificar", action="store_true", help="no escribe; falla si algo no coincide"
    )
    parser.add_argument(
        "--caso", action="append", help="caso a procesar (repetible); por defecto todos"
    )
    parser.add_argument(
        "--raiz",
        type=Path,
        default=RAIZ,
        help="directorio de ejemplos (por defecto, el del script)",
    )
    parser.add_argument(
        "--resolver",
        type=Path,
        default=os.environ.get(ENV_RESOLVER) or None,
        help=f"JSON con los valores de las referencias secretref:// (fuera del repositorio; o {ENV_RESOLVER})",
    )
    parser.add_argument(
        "--salida",
        type=Path,
        default=os.environ.get(ENV_SALIDA) or None,
        help=f"directorio de salida del paquete resuelto, fuera del repositorio (o {ENV_SALIDA})",
    )
    args = parser.parse_args(argv)
    seleccion = args.caso or casos(args.raiz)
    desconocidos = sorted(set(seleccion) - set(casos(args.raiz)))
    if desconocidos:
        print(f"Casos desconocidos: {', '.join(desconocidos)}", file=sys.stderr)
        return 2
    if args.resolver is not None:
        return main_resolver(args, seleccion)
    problemas = [
        p for caso in seleccion for p in construir(args.raiz, caso, args.verificar)
    ]
    for problema in problemas:
        print(problema, file=sys.stderr)
    if args.verificar and not problemas:
        print(f"Verificados {len(seleccion)} paquetes")
    return 1 if problemas else 0


if __name__ == "__main__":
    raise SystemExit(main())
