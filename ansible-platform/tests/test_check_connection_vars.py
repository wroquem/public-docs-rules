"""Tests for the repository connection-variable check."""

import importlib.util
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "tools/check_connection_vars.py"
spec = importlib.util.spec_from_file_location("check_connection_vars", MODULE)
assert spec and spec.loader
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def test_detects_nested_and_multidocument_keys(tmp_path: Path) -> None:
    path = tmp_path / "examples/render/vars/case.yml"
    path.parent.mkdir(parents=True)
    path.write_text("app: demo\n---\nnested:\n  - deploy_k8s_cluster: {}\n")
    assert "deploy_k8s_cluster" in checker.check(tmp_path)[0]


def test_inventory_excluded_and_application_allowed(tmp_path: Path) -> None:
    inventory = tmp_path / "inventories/dev/group_vars/target.yml"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("deploy_k8s_namespace: demo\n")
    variables = tmp_path / "vars/app.yml"
    variables.parent.mkdir()
    variables.write_text("deploy_k8s_app_name: demo\n")
    assert checker.check(tmp_path) == []


def test_invalid_yaml_fails(tmp_path: Path) -> None:
    path = tmp_path / "vars/bad.yaml"
    path.parent.mkdir()
    path.write_text("broken: [\n")
    assert checker.check(tmp_path)


def test_repository_smoke() -> None:
    assert checker.check(checker.ROOT) == []


def test_json_yaml_and_archive(tmp_path: Path) -> None:
    import io
    import tarfile

    examples = tmp_path / "examples"
    examples.mkdir()
    (examples / "case.json").write_text('{"ansible_host": "example"}')
    (examples / "case.yaml").write_text("deploy_k8s_credentials: {}\n")
    with tarfile.open(examples / "case.tar.gz", "w:gz") as archive:
        data = b"deploy_k8s_cluster: {}\n"
        info = tarfile.TarInfo("values.yml")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    errors = checker.check(tmp_path)
    assert len(errors) == 3


def test_invalid_json_fails(tmp_path: Path) -> None:
    path = tmp_path / "examples/bad.json"
    path.parent.mkdir()
    path.write_text("not-json: true\n", encoding="utf-8")
    assert checker.check(tmp_path)


def test_markdown_and_inventory_scope(tmp_path: Path) -> None:
    examples = tmp_path / "examples/inventories"
    examples.mkdir(parents=True)
    (examples / "bad.yml").write_text("deploy_k8s_cluster: {}\n")
    (examples / "case.md").write_text(
        "Menciona deploy_k8s_cluster sin definirlo.\n\n"
        "<!-- checker: inventory -->\n\n```yaml\ndeploy_k8s_cluster: {}\n```\n\n"
        "```yaml\nansible_host: example\n```\n"
    )
    errors = checker.check(tmp_path)
    assert len(errors) == 2
    assert any("ansible_host" in error for error in errors)
    assert any("deploy_k8s_cluster" in error for error in errors)


def test_markdown_inline_mapping_and_guide(tmp_path: Path) -> None:
    root = tmp_path / "ansible-platform"
    root.mkdir()
    guide = tmp_path / "docs/ansible/golden-path-deploy-k8s/index.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("```yaml\napp: {deploy_k8s_credentials: {}}\n```\n")
    assert "deploy_k8s_credentials" in checker.check(root)[0]


def template_project(tmp_path: Path) -> tuple[Path, Path]:
    """Create a self-contained copy of the template and its allowed inputs."""
    import shutil

    root = tmp_path / "ansible-platform"
    (root / "aap").mkdir(parents=True)
    variables = root / "vars/deploy-k8s"
    variables.mkdir(parents=True)
    shutil.copy(checker.ROOT / "aap/job-template.yml", root / "aap/job-template.yml")
    for name in ("dev.yml", "example-aap.yml"):
        (variables / name).write_text("deploy_k8s_app_name: demo\n", encoding="utf-8")
    return root, variables


def test_template_allowed_files_checked(tmp_path: Path) -> None:
    root, variables = template_project(tmp_path)
    assert checker.check(root) == []
    (variables / "example-aap.yml").write_text("ansible_host: example\n")
    assert any("ansible_host" in error for error in checker.check(root))


def test_template_rejects_unchecked_path_and_guard_changes(tmp_path: Path) -> None:
    root, _ = template_project(tmp_path)
    path = root / "aap/job-template.yml"
    original = path.read_text()
    path.write_text(original.replace("'dev.yml'", "'../../inventories/dev.yml'"))
    assert checker.check(root)
    path.write_text(
        original.replace(
            "playbook_dir ~ '/../vars/deploy-k8s/' ~ controller_vars_file",
            "controller_vars_file",
        )
    )
    assert checker.check(root)
    path.write_text(
        original.replace(
            "ansible.builtin.assert:", "when: false\n      ansible.builtin.assert:"
        )
    )
    assert checker.check(root)


def test_template_rejects_symlink_outside_project(tmp_path: Path) -> None:
    root, variables = template_project(tmp_path)
    target = tmp_path / "outside.yml"
    target.write_text("app: demo\n")
    (variables / "dev.yml").unlink()
    (variables / "dev.yml").symlink_to(target)
    assert checker.check(root)


def test_variants_and_invalid_markers(tmp_path: Path) -> None:
    path = tmp_path / "README.md"
    path.write_text(
        "- ejemplo:\n\n  ~~~text\n  ansible_host: demo\n  ~~~\n\n"
        "<!-- checker: inventory -->\n\n```yaml\napp: demo\n```\n"
        "<!-- checker: configuration -->\n\n```yaml\nansible_host: demo\n```\n"
    )
    errors = checker.check(tmp_path)
    assert "ansible_host" in errors[0]
    assert "marcador inventory inválido" in errors[0]
    assert "marcador configuration inválido" in errors[0]


def test_inventory_identity_and_application_timeout() -> None:
    assert checker.find_forbidden({"k8s_inventory_environment": "dev"})
    assert not checker.find_forbidden({"deploy_k8s_connectivity_timeout": 10})


def test_generated_packages_are_checked(tmp_path: Path) -> None:
    import importlib.util
    import io
    import tarfile

    source = checker.ROOT / "examples/deploy-k8s-render/construir_paquetes.py"
    spec = importlib.util.spec_from_file_location("constructor", source)
    assert spec and spec.loader
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    packages = tmp_path / "examples"
    packages.mkdir()
    values = list((source.parent / "values").glob("*.yaml"))
    if not values:
        values = list(source.parent.rglob("values-dev.yaml"))
    assert values
    for number, value in enumerate(values):
        (packages / f"{number}.tar.gz").write_bytes(generator.empaquetar(value))
    assert checker.check(tmp_path) == []
    data = b"k8s_inventory_environment: dev\n"
    with tarfile.open(packages / "bad.tar.gz", "w:gz") as archive:
        member = tarfile.TarInfo("values.yaml")
        member.size = len(data)
        archive.addfile(member, io.BytesIO(data))
    assert any(
        "k8s_inventory_environment" in error for error in checker.check(tmp_path)
    )


def test_guide_variable_examples_match_html() -> None:
    import html
    import re

    guide = checker.ROOT.parent / "docs/ansible/golden-path-deploy-k8s"
    markdown = guide.joinpath("index.md").read_text(encoding="utf-8")
    rendered = html.unescape(
        re.sub(r"<[^>]+>", "", guide.joinpath("index.html").read_text(encoding="utf-8"))
    )
    examples = re.findall(r"(?ms)^```(?:yaml|yml|json)\s*\n(.*?)^```", markdown)
    assert examples
    for example in examples:
        assert example.strip() in rendered


def test_template_rejects_launch_override(tmp_path: Path) -> None:
    root, _ = template_project(tmp_path)
    path = root / "aap/job-template.yml"
    original = path.read_text(encoding="utf-8")
    path.write_text(
        original.replace(
            "ask_inventory_on_launch: false", "ask_inventory_on_launch: true"
        ),
        encoding="utf-8",
    )
    assert any("opciones de lanzamiento" in error for error in checker.check(root))
    path.write_text(
        original.replace(
            "survey_enabled: true",
            "ask_future_on_launch: true\n        survey_enabled: true",
        ),
        encoding="utf-8",
    )
    assert any("opción de lanzamiento" in error for error in checker.check(root))


def test_nested_readme_and_indented_code(tmp_path: Path) -> None:
    path = tmp_path / "aap/README.md"
    path.parent.mkdir()
    path.write_text("Ejemplo:\n\n    ansible_host: ejemplo\n", encoding="utf-8")
    assert any("ansible_host" in error for error in checker.check(tmp_path))


def test_template_rejects_forbidden_survey_variable(tmp_path: Path) -> None:
    root, _ = template_project(tmp_path)
    path = root / "aap/job-template.yml"
    original = path.read_text(encoding="utf-8")
    for variable in ("ansible_host", "k8s_inventory_environment", "__private"):
        path.write_text(
            original.replace("variable: deploy_k8s_app_name", f"variable: {variable}"),
            encoding="utf-8",
        )
        assert any("encuesta" in error for error in checker.check(root))
