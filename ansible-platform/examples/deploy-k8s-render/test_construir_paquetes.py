"""Pruebas de construir_paquetes.py: verificación del repositorio y modo --resolver (sin dependencias externas)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import stat
import tarfile
import tempfile
import unittest
from pathlib import Path

import construir_paquetes as cp

CASO = "05-secret"
REF_DB = "secretref://gestor-secretos/pagos/dev/pagos-api#db_password"
REF_API = "secretref://gestor-secretos/pagos/dev/pagos-api#api_key_procesador"
VALOR_DB = 'valor-ficticio: "con comillas" y dos puntos'
VALOR_API = "otro-valor-ficticio"


def ejecutar(*argv: str) -> tuple[int, str, str]:
    salida, error = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(error):
        codigo = cp.main(list(argv))
    return codigo, salida.getvalue(), error.getvalue()


def leer_values(paquete: Path) -> str:
    with tarfile.open(paquete, "r:gz") as tar:
        miembro = tar.extractfile("values-dev.yaml")
        assert miembro is not None
        return miembro.read().decode("utf-8")


class PruebasRepositorio(unittest.TestCase):
    def test_verificar_coincide(self) -> None:
        codigo, salida, error = ejecutar("--verificar")
        self.assertEqual((codigo, error), (0, ""), salida)

    def test_construccion_determinista(self) -> None:
        values = cp.archivo_values(cp.RAIZ, CASO)
        self.assertEqual(cp.empaquetar(values), cp.empaquetar(values))


class PruebasResolver(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.resolver = self.dir / "valores.json"
        self.salida = self.dir / "paquetes"
        self.resolver.write_text(
            json.dumps({REF_DB: VALOR_DB, REF_API: VALOR_API}), encoding="utf-8"
        )

    def args(self, *extra: str) -> tuple[int, str, str]:
        return ejecutar(
            "--resolver",
            str(self.resolver),
            "--salida",
            str(self.salida),
            "--caso",
            CASO,
            *extra,
        )

    def test_sustituye_y_publica_sha(self) -> None:
        codigo, salida, error = self.args()
        self.assertEqual((codigo, error), (0, ""))
        paquete = self.salida / f"{CASO}.tar.gz"
        sha = hashlib.sha256(paquete.read_bytes()).hexdigest()
        self.assertIn(f"sha256={sha}", salida)
        self.assertEqual((self.salida / f"{CASO}.sha256").read_text().strip(), sha)
        contenido = leer_values(paquete)
        self.assertNotIn(
            "secretref://gestor-secretos", contenido.replace("secretref://...", "")
        )
        self.assertIn(json.dumps(VALOR_DB), contenido)
        self.assertNotIn(VALOR_DB, salida)

    def test_no_toca_el_repositorio(self) -> None:
        antes = (cp.RAIZ / "artefactos" / f"{CASO}.tar.gz").read_bytes()
        vars_antes = (cp.RAIZ / "vars" / f"{CASO}.yml").read_text(encoding="utf-8")
        self.args()
        self.assertEqual(
            (cp.RAIZ / "artefactos" / f"{CASO}.tar.gz").read_bytes(), antes
        )
        self.assertEqual(
            (cp.RAIZ / "vars" / f"{CASO}.yml").read_text(encoding="utf-8"), vars_antes
        )
        self.assertNotIn(
            VALOR_API, cp.archivo_values(cp.RAIZ, CASO).read_text(encoding="utf-8")
        )

    def test_referencia_sin_resolver_falla_sin_escribir(self) -> None:
        self.resolver.write_text(json.dumps({REF_DB: VALOR_DB}), encoding="utf-8")
        codigo, _, error = self.args()
        self.assertEqual(codigo, 1)
        self.assertIn(REF_API, error)
        self.assertNotIn(VALOR_DB, error)
        self.assertFalse((self.salida / f"{CASO}.tar.gz").exists())

    def test_rechaza_rutas_dentro_del_repositorio(self) -> None:
        codigo, _, error = ejecutar(
            "--resolver",
            str(cp.RAIZ / "valores.json"),
            "--salida",
            str(self.salida),
            "--caso",
            CASO,
        )
        self.assertEqual(codigo, 1)
        self.assertIn("fuera del repositorio", error)
        codigo, _, error = ejecutar(
            "--resolver",
            str(self.resolver),
            "--salida",
            str(cp.RAIZ / "salida"),
            "--caso",
            CASO,
        )
        self.assertEqual(codigo, 1)
        self.assertIn("fuera del repositorio", error)

    def test_exige_salida_y_excluye_verificar(self) -> None:
        self.assertEqual(ejecutar("--resolver", str(self.resolver))[0], 2)
        self.assertEqual(self.args("--verificar")[0], 2)

    def test_archivo_de_valores_invalido(self) -> None:
        self.resolver.write_text(json.dumps({"otra-clave": "x"}), encoding="utf-8")
        self.assertEqual(self.args()[0], 1)

    def test_comentarios_no_se_sustituyen(self) -> None:
        texto = "# ref secretref://x\nclave: secretref://a#b\n"
        self.assertEqual(
            cp.sustituir(texto, {"secretref://a#b": "v"}, "t"),
            '# ref secretref://x\nclave: "v"\n',
        )

    def test_permisos_0600_al_reemplazar_archivos_existentes(self) -> None:
        self.salida.mkdir()
        for nombre in (f"{CASO}.tar.gz", f"{CASO}.sha256"):
            existente = self.salida / nombre
            existente.write_text("previo", encoding="utf-8")
            existente.chmod(0o644)
        self.assertEqual(self.args()[0], 0)
        for nombre in (f"{CASO}.tar.gz", f"{CASO}.sha256"):
            modo = stat.S_IMODE((self.salida / nombre).stat().st_mode)
            self.assertEqual(modo, 0o600, nombre)
        self.assertNotEqual((self.salida / f"{CASO}.sha256").read_text(), "previo")

    def test_permisos_0600_al_crear(self) -> None:
        self.assertEqual(self.args()[0], 0)
        modo = stat.S_IMODE((self.salida / f"{CASO}.tar.gz").stat().st_mode)
        self.assertEqual(modo, 0o600)

    def test_rechaza_enlace_simbolico_en_destino(self) -> None:
        self.salida.mkdir()
        objetivo = self.dir / "objetivo.txt"
        objetivo.write_text("intacto", encoding="utf-8")
        for nombre in (f"{CASO}.sha256", f"{CASO}.tar.gz"):
            enlace = self.salida / nombre
            enlace.unlink(missing_ok=True)
            os.symlink(objetivo, enlace)
            codigo, _, error = self.args()
            self.assertEqual(codigo, 1, nombre)
            self.assertIn("enlace simbólico", error)
            self.assertEqual(objetivo.read_text(encoding="utf-8"), "intacto")
            enlace.unlink()


if __name__ == "__main__":
    unittest.main()


def test_renders_documentados_y_esquema(tmp_path: Path) -> None:
    """Los tres ejemplos documentados reproducen el chart y validan su esquema."""
    import re
    import subprocess

    import yaml

    raiz = Path(__file__).resolve().parents[3]
    guia = (raiz / "docs/ansible/golden-path-deploy-k8s/index.md").read_text(
        encoding="utf-8"
    )
    patron = re.compile(
        r"#### 1([ABC])\..*?Contenido completo de `values-dev.yaml`:\s*"
        r"```yaml\n(.*?)\n```.*?YAML renderizado por `helm template`:\s*"
        r"```yaml\n(.*?)\n```",
        re.DOTALL,
    )
    casos = patron.findall(guia)
    assert [caso[0] for caso in casos] == ["A", "B", "C"]
    chart = raiz / "ansible-platform/charts/k8s-app"
    for nombre, valores, esperado in casos:
        archivo = tmp_path / f"{nombre}.yaml"
        archivo.write_text(valores + "\n", encoding="utf-8")
        subprocess.run(["helm", "lint", str(chart), "-f", str(archivo)], check=True)
        render = subprocess.run(
            [
                "helm",
                "template",
                "app-demo",
                str(chart),
                "-f",
                str(archivo),
                "--namespace",
                "demo",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        assert list(yaml.safe_load_all(render.stdout)) == list(
            yaml.safe_load_all(esperado)
        )
    invalido = tmp_path / "invalido.yaml"
    invalido.write_text("replicaCount: -1\n", encoding="utf-8")
    resultado = subprocess.run(
        ["helm", "lint", str(chart), "-f", str(invalido)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert resultado.returncode != 0
    assert "schema" in (resultado.stdout + resultado.stderr).lower()
