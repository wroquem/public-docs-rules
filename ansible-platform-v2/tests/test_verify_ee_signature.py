"""Exercise EE signature verification with a fake cosign executable."""

import json
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ROOT
from verify_ee_signature import (
    PLACEHOLDER,
    digest_of,
    main,
    navigator_image,
    signed_digests,
    validate,
)

DIGEST = "sha256:" + "a" * 64
IMAGE = f"registry.example.com/platform/ee@{DIGEST}"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    root = tmp_path / "v2"
    (root / "aap").mkdir(parents=True)
    shutil.copy(ROOT / "ansible-navigator.yml", root)
    shutil.copy(ROOT / "aap/container-group.yml", root / "aap")
    for path in (root / "ansible-navigator.yml", root / "aap/container-group.yml"):
        path.write_text(path.read_text().replace("sha256:" + "0" * 64, DIGEST))
    return root


@pytest.fixture
def cosign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "bin"
    directory.mkdir()
    log = tmp_path / "cosign.log"
    script = directory / "cosign"
    script.write_text(
        "#!/usr/bin/env python3\nimport os, sys, json\n"
        f"open({str(log)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if os.environ.get('FAKE_FAIL'):\n    print('no signatures found', file=sys.stderr); sys.exit(1)\n"
        "digest = os.environ.get('FAKE_DIGEST', sys.argv[-1].split('@')[1])\n"
        "print(json.dumps([{'critical': {'image': {'docker-manifest-digest': digest}}}]))\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{directory}:/usr/bin:/bin")
    return log


def key(tmp_path: Path) -> Path:
    path = tmp_path / "cosign.pub"
    path.write_text("public key")
    return path


def test_repository_files_use_the_same_immutable_reference() -> None:
    reference = validate(allow_placeholder=True)
    assert digest_of(reference).startswith("sha256:")
    with pytest.raises(ValueError, match="ejemplo"):
        validate()


def test_verified_signature_runs_cosign_with_the_digest_reference(
    tree: Path, tmp_path: Path, cosign: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--root", str(tree), "--key", str(key(tmp_path))]) == 0
    assert "Firma verificada" in capsys.readouterr().out
    [call] = [json.loads(line) for line in cosign.read_text().splitlines()]
    assert call == ["verify", "--key", str(key(tmp_path)), IMAGE]


def test_unsigned_image_is_rejected_and_command_does_not_run(
    tree: Path, tmp_path: Path, cosign: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_FAIL", "1")
    marker = tmp_path / "ran"
    code = main(
        [
            "--root",
            str(tree),
            "--key",
            str(key(tmp_path)),
            "--exec",
            "touch",
            str(marker),
        ]
    )
    assert code == 1 and not marker.exists()


def test_signature_for_another_digest_is_rejected(
    tree: Path, tmp_path: Path, cosign: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_DIGEST", "sha256:" + "b" * 64)
    assert main(["--root", str(tree), "--key", str(key(tmp_path))]) == 1


def test_mutable_tag_and_mismatched_images_are_rejected(
    tree: Path, tmp_path: Path, cosign: Path
) -> None:
    navigator = tree / "ansible-navigator.yml"
    original = navigator.read_text()
    navigator.write_text(original.replace(f"@{DIGEST}", ":latest"))
    assert main(["--root", str(tree), "--key", str(key(tmp_path))]) == 1
    navigator.write_text(original.replace("a" * 64, "c" * 64))
    assert main(["--root", str(tree), "--key", str(key(tmp_path))]) == 1
    assert not cosign.exists()


def test_placeholder_digest_and_bad_key_are_rejected(
    tmp_path: Path, cosign: Path
) -> None:
    assert main(["--key", str(key(tmp_path))]) == 1
    assert main(["--allow-placeholder", "--key", "relative.pub"]) == 1
    assert main(["--allow-placeholder", "--key", str(tmp_path / "missing.pub")]) == 1
    assert not cosign.exists()


def test_exec_runs_only_after_verification(
    tree: Path, tmp_path: Path, cosign: Path
) -> None:
    marker = tmp_path / "ran"
    script = ROOT / "tools/verify_ee_signature.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--root",
            str(tree),
            "--key",
            str(key(tmp_path)),
            "--exec",
            "sh",
            "-c",
            f"echo $0 > {marker}",
            "{image}",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0 and marker.exists()


def test_unreadable_cosign_output_fails() -> None:
    with pytest.raises(ValueError, match="ilegible"):
        signed_digests("not json")
    assert signed_digests("[]") == set()
    assert navigator_image().endswith(PLACEHOLDER)


def test_exec_requires_the_image_marker_and_receives_the_verified_reference(
    tree: Path, tmp_path: Path, cosign: Path
) -> None:
    arguments = ["--root", str(tree), "--key", str(key(tmp_path))]
    assert main([*arguments, "--exec", "true"]) == 1
    assert not cosign.exists()
    assert main([*arguments, "--exec", "/nonexistent/binary", "{image}"]) == 1
