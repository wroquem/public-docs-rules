"""Exercise the source role's sparse checkout and revision arguments with Git."""

import re
import subprocess
from pathlib import Path

import pytest
import yaml
from conftest import ROOT
from jinja2 import Environment


@pytest.mark.parametrize("ref_kind", ["tag", "sha", "branch"])
def test_sparse_checkout_requires_tag_or_sha(tmp_path: Path, ref_kind: str) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    def git(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(directory), *args],
            text=True,
            capture_output=True,
            check=False,
        )

    for args in [
        ("init", "-b", "main"),
        ("config", "user.name", "Test"),
        ("config", "user.email", "test@example.invalid"),
    ]:
        assert git(repository, *args).returncode == 0
    (repository / ".deploy").mkdir()
    (repository / ".deploy/golden-path.yaml").write_text("example: true\n")
    (repository / "outside.txt").write_text("outside\n")
    assert git(repository, "add", ".").returncode == 0
    assert git(repository, "commit", "-m", "test").returncode == 0
    commit = git(repository, "rev-parse", "HEAD").stdout.strip()
    assert git(repository, "tag", "v1").returncode == 0
    tasks = yaml.safe_load(
        (ROOT / "roles/deploy_source_ops/tasks/fetch.yml").read_text()
    )
    sparse = next(
        task for task in tasks if task["name"] == "Fuente | Seleccionar .deploy"
    )
    checkout = next(task for task in tasks if task["name"] == "Fuente | Fijar revisión")
    clone = tmp_path / "clone"
    assert (
        subprocess.run(
            ["git", "clone", "--no-checkout", "--sparse", str(repository), str(clone)],
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )
    sparse_argv = sparse["ansible.builtin.command"]["argv"]
    assert git(clone, *sparse_argv[1:]).returncode == 0
    ref = {"tag": "refs/tags/v1", "sha": commit, "branch": "main"}[ref_kind]
    environment = Environment()
    environment.tests["match"] = lambda value, pattern: (
        re.match(pattern, value) is not None
    )
    argv = checkout["ansible.builtin.command"]["argv"]
    resolved = environment.from_string(argv[-1]).render(deploy_source_ops_ref=ref)
    result = git(clone, *argv[1:-1], resolved)
    if ref_kind == "branch":
        assert result.returncode != 0
        assert resolved == "refs/tags/main"
    else:
        assert result.returncode == 0, result.stderr
        assert (clone / ".deploy/golden-path.yaml").is_file()
        assert not (clone / "outside.txt").exists()
        assert git(clone, "rev-parse", "HEAD").stdout.strip() == commit
