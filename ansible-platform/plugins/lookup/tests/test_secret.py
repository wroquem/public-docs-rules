"""Tests for the secret lookup adapters without network access."""

import importlib.util
import io
import json
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import pytest
from ansible.errors import AnsibleLookupError

spec = importlib.util.spec_from_file_location(
    "ansible_secret", Path(__file__).parents[1] / "secret.py"
)
secret = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secret)


class Response:
    def __init__(self, value):
        self.value = json.dumps(value).encode()

    def __enter__(self):
        return io.BytesIO(self.value)

    def __exit__(self, *args):
        return False


@pytest.mark.parametrize("backend", ["invalid", ""])
def test_invalid_backend(backend):
    with pytest.raises(AnsibleLookupError, match="Backend ausente o no soportado"):
        secret.LookupModule().run(["test"], backend=backend)


@pytest.mark.parametrize(
    "field,expected", [(None, "sample-secret"), ("UserName", "sample-user")]
)
def test_ccp(field, expected):
    with patch.object(
        secret,
        "urlopen",
        return_value=Response({"Content": "sample-secret", "UserName": "sample-user"}),
    ):
        assert secret.LookupModule().run(
            ["Safe=X;Object=Y"],
            backend="cyberark_ccp",
            ccp_url="https://example.com",
            app_id="app",
            field=field,
        ) == [expected]


@pytest.mark.parametrize("backend", ["openbao", "hashicorp_vault"])
def test_kv(backend):
    with patch.object(
        secret,
        "urlopen",
        return_value=Response(
            {"data": {"data": {"value": "sample-secret", "other": "x"}}}
        ),
    ) as request:
        assert secret.LookupModule().run(
            ["app/key"],
            backend=backend,
            addr="https://example.com",
            token="auth",
            namespace="team",
        ) == ["sample-secret"]
        assert request.call_args.args[0].get_header("X-vault-namespace") == "team"


def test_multiple_keys_no_values_in_error():
    with patch.object(
        secret,
        "urlopen",
        return_value=Response({"data": {"data": {"a": "sample-secret", "b": "other"}}}),
    ):
        with pytest.raises(
            AnsibleLookupError, match="claves disponibles: a, b"
        ) as error:
            secret.LookupModule().run(
                ["app"], backend="openbao", addr="https://example.com", token="auth"
            )
        assert "sample-secret" not in str(error.value)


def test_http_error_and_timeout():
    for failure, expected in [
        (
            HTTPError(
                "https://example.com",
                404,
                "error",
                {},
                io.BytesIO(b'{"ErrorCode":"APP123","Content":"sample-secret"}'),
            ),
            "404",
        ),
        (URLError("sample-secret"), "conexión"),
    ]:
        with patch.object(secret, "urlopen", side_effect=failure):
            with pytest.raises(AnsibleLookupError, match=expected) as error:
                secret.LookupModule().run(
                    ["Safe=X"],
                    backend="cyberark_ccp",
                    ccp_url="https://example.com",
                    app_id="app",
                )
            assert "sample-secret" not in str(error.value)


@pytest.mark.parametrize("register", [None, lambda value: None])
def test_masking(register):
    with (
        patch.object(secret, "register_secret", register),
        patch.object(
            secret, "urlopen", return_value=Response({"Content": "sample-secret"})
        ),
    ):
        assert secret.LookupModule().run(
            ["Safe=X"],
            backend="cyberark_ccp",
            ccp_url="https://example.com",
            app_id="app",
        ) == ["sample-secret"]


def test_loader_passes_lookup_keywords(monkeypatch):
    from ansible.parsing.dataloader import DataLoader
    from ansible.plugins.loader import lookup_loader
    from ansible.template import Templar

    lookup_loader.add_directory(str(Path(__file__).parents[1]))
    plugin = lookup_loader.get("secret", loader=DataLoader(), templar=None)
    with patch("urllib.request.urlopen"):
        # Patch the loaded module itself, as Ansible loads it under its own name.
        module = __import__(plugin.__class__.__module__, fromlist=["request"])
        monkeypatch.setattr(
            module, "request", lambda *args: {"data": {"data": {"y": "chosen"}}}
        )
        templar = Templar(loader=DataLoader(), variables={})
        assert (
            templar.template(
                "{{ lookup('secret', 'x', backend='openbao', field='y', addr='https://example.com', token='auth') }}"
            )
            == "chosen"
        )


def test_mtls_certificate_loaded():
    with patch.object(secret.ssl, "create_default_context") as factory:
        secret.context("", "true", "/cert", "/key")
        factory.return_value.load_cert_chain.assert_called_once_with("/cert", "/key")


def test_openbao_falls_back_to_vault_environment(monkeypatch):
    for name in ("OPENBAO_ADDR", "OPENBAO_TOKEN", "OPENBAO_NAMESPACE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VAULT_ADDR", "https://example.com")
    monkeypatch.setenv("VAULT_TOKEN", "auth")
    monkeypatch.setenv("VAULT_NAMESPACE", "team")
    with patch.object(
        secret,
        "urlopen",
        return_value=Response({"data": {"data": {"key": "sample-secret"}}}),
    ) as call:
        assert secret.LookupModule().run(["path"], backend="openbao", field="key") == [
            "sample-secret"
        ]
        assert call.call_args.args[0].get_header("X-vault-namespace") == "team"


def test_http_403_does_not_expose_response():
    failure = HTTPError(
        "https://example.com",
        403,
        "sample-secret",
        {},
        io.BytesIO(b'{"message":"sample-secret"}'),
    )
    with patch.object(secret, "urlopen", side_effect=failure):
        with pytest.raises(AnsibleLookupError, match="403") as error:
            secret.LookupModule().run(
                ["path"],
                backend="hashicorp_vault",
                addr="https://example.com",
                token="auth",
            )
        assert "sample-secret" not in str(error.value)


def test_register_secret_receives_value():
    with (
        patch.object(secret, "register_secret") as register,
        patch.object(
            secret, "urlopen", return_value=Response({"Content": "sample-secret"})
        ),
    ):
        secret.LookupModule().run(
            ["Safe=X"],
            backend="cyberark_ccp",
            ccp_url="https://example.com",
            app_id="app",
        )
        register.assert_called_once_with("sample-secret")


def test_custom_adapter():
    try:
        secret.register_adapter("custom", lambda term, options: term + "-resolved")
        assert secret.LookupModule().run(["item"], backend="custom") == [
            "item-resolved"
        ]
    finally:
        secret.ADAPTERS.pop("custom", None)


def test_env_adapter(monkeypatch):
    monkeypatch.setenv("TEST_SECRET", "example")
    assert secret.LookupModule().run(["TEST_SECRET"], backend="env") == ["example"]
    with pytest.raises(AnsibleLookupError):
        secret.LookupModule().run(["invalid-name"], backend="env")


def test_ccp_json_content():
    with patch.object(
        secret, "request", return_value={"Content": '{"key": "example"}'}
    ):
        assert secret.LookupModule().run(
            ["Safe=X;Object=Y"],
            backend="cyberark_ccp",
            ccp_url="https://example.com",
            app_id="app",
            field="key",
        ) == ["example"]


def test_multiple_backends_in_one_execution():
    with patch.object(
        secret,
        "urlopen",
        side_effect=[
            Response({"Content": "cluster"}),
            Response({"data": {"data": {"value": "artifact"}}}),
        ],
    ):
        lookup = secret.LookupModule()
        assert lookup.run(
            ["Safe=X;Object=Y"],
            backend="cyberark_ccp",
            ccp_url="https://example.com",
            app_id="app",
        ) == ["cluster"]
        assert lookup.run(
            ["app"], backend="openbao", addr="https://example.com", token="auth"
        ) == ["artifact"]


@pytest.mark.parametrize("addr", ["http://remote.example", "file:///tmp/example"])
@pytest.mark.parametrize("backend", ["cyberark_ccp", "openbao", "hashicorp_vault"])
def test_reject_unsafe_urls(addr, backend):
    with pytest.raises(AnsibleLookupError, match="URL inválidos"):
        secret.LookupModule().run(
            ["path"],
            backend=backend,
            ccp_url=addr,
            app_id="app",
            addr=addr,
            token="token",
        )


@pytest.mark.parametrize(
    "name,handler", [("Invalid", lambda term, opts: term), ("ok", None)]
)
def test_register_adapter_rejects_invalid(name, handler):
    with pytest.raises(ValueError):
        secret.register_adapter(name, handler)
