"""Tests for the secret lookup adapters without network access."""

import importlib.util
import io
import json
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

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
            ["cluster/ocp-dev/sample-account"],
            backend="central_provider",
            url="https://example.com",
            app_id="app",
            field=field,
        ) == [expected]


@pytest.mark.parametrize("backend", ["kv_v2"])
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
                ["apps/demo"], backend="kv_v2", addr="https://example.com", token="auth"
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
                    ["team/sample-account"],
                    backend="central_provider",
                    url="https://example.com",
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
            ["team/sample-account"],
            backend="central_provider",
            url="https://example.com",
            app_id="app",
        ) == ["sample-secret"]


def test_loader_passes_lookup_keywords(monkeypatch):
    from ansible.parsing.dataloader import DataLoader
    from ansible.plugins.loader import lookup_loader
    from ansible.template import Templar

    try:
        from ansible.template import trust_as_template
    except (
        ImportError
    ):  # ansible-core anterior a 2.19: las plantillas no requieren confianza.

        def trust_as_template(value):
            return value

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
                trust_as_template(
                    "{{ lookup('secret', 'apps/demo', backend='kv_v2', field='y', addr='https://example.com', token='auth') }}"
                )
            )
            == "chosen"
        )


def test_mtls_certificate_loaded():
    with patch.object(secret.ssl, "create_default_context") as factory:
        secret.context("", "true", "/cert", "/key")
        factory.return_value.load_cert_chain.assert_called_once_with("/cert", "/key")


def test_kv_reads_generic_environment(monkeypatch):
    monkeypatch.setenv("ANSIBLE_SECRET_KV_ADDR", "https://example.com")
    monkeypatch.setenv("ANSIBLE_SECRET_KV_TOKEN", "auth")
    monkeypatch.setenv("ANSIBLE_SECRET_KV_NAMESPACE", "team")
    with patch.object(
        secret,
        "urlopen",
        return_value=Response({"data": {"data": {"key": "sample-secret"}}}),
    ) as call:
        assert secret.LookupModule().run(
            ["apps/demo"], backend="kv_v2", field="key"
        ) == ["sample-secret"]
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
                ["apps/demo"],
                backend="kv_v2",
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
            ["team/sample-account"],
            backend="central_provider",
            url="https://example.com",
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


def test_central_json_content():
    with patch.object(
        secret, "request", return_value={"Content": '{"key": "example"}'}
    ):
        assert secret.LookupModule().run(
            ["cluster/ocp-dev/sample-account"],
            backend="central_provider",
            url="https://example.com",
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
            ["cluster/ocp-dev/sample-account"],
            backend="central_provider",
            url="https://example.com",
            app_id="app",
        ) == ["cluster"]
        assert lookup.run(
            ["apps/demo"], backend="kv_v2", addr="https://example.com", token="auth"
        ) == ["artifact"]


@pytest.mark.parametrize("addr", ["http://remote.example", "file:///tmp/example"])
@pytest.mark.parametrize("backend", ["central_provider", "kv_v2"])
def test_reject_unsafe_urls(addr, backend):
    with pytest.raises(AnsibleLookupError, match="URL inválidos"):
        secret.LookupModule().run(
            ["apps/demo"],
            backend=backend,
            url=addr,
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


@pytest.mark.parametrize(
    "path,query",
    [
        (
            "cluster/ocp-dev/sa-deploy-app-demo",
            {"Safe": "OCP-DEV", "Object": "sa-deploy-app-demo"},
        ),
        ("artifacts/repo-user", {"Safe": "ARTIFACTS", "Object": "repo-user"}),
        ("apps/demo/deploy", {"Safe": "DEMO", "Object": "deploy"}),
    ],
)
def test_central_query_translation(path, query):
    native = secret.central_query(path)
    assert dict(pair.split("=", 1) for pair in native.split(";")) == query
    assert list(query) == [pair.split("=", 1)[0] for pair in native.split(";")]


def test_central_provider_sends_translated_query():
    with patch.object(
        secret, "urlopen", return_value=Response({"Content": "sample-secret"})
    ) as call:
        secret.LookupModule().run(
            ["cluster/ocp-dev/sa-deploy-app-demo"],
            backend="central_provider",
            url="https://example.com",
            app_id="app",
        )
    sent = parse_qs(urlsplit(call.call_args.args[0].full_url).query)
    assert dict(pair.split("=", 1) for pair in sent["Query"][0].split(";")) == {
        "Safe": "OCP-DEV",
        "Object": "sa-deploy-app-demo",
    }


@pytest.mark.parametrize(
    "term",
    [
        "single",
        "a/b/c/d",
        "Upper/case",
        "has space/object",
        "team/obj+ect",
        "team/obj&ect",
        "team/obj%ect",
        "team//object",
        "/team/object",
        "team/object/",
        "team/../object",
    ],
)
@pytest.mark.parametrize("backend", ["central_provider", "kv_v2"])
def test_reject_invalid_generic_paths(backend, term):
    with pytest.raises(AnsibleLookupError, match="Ruta de secreto inválida"):
        secret.LookupModule().run(
            [term],
            backend=backend,
            url="https://example.com",
            app_id="app",
            addr="https://example.com",
            token="auth",
        )


def secret_native_term():
    """Build a provider-native query without hard-coding it in the source."""
    return ";".join(f"{key}={value}" for key, value in (("Safe", "x"), ("Object", "y")))


@pytest.mark.parametrize("backend", ["central_provider", "kv_v2"])
@pytest.mark.parametrize("term", [secret_native_term(), "team/obj;ect"])
def test_reject_native_syntax(backend, term):
    with pytest.raises(AnsibleLookupError, match="sintaxis nativa"):
        secret.LookupModule().run(
            [term],
            backend=backend,
            url="https://example.com",
            app_id="app",
            addr="https://example.com",
            token="auth",
        )


def test_only_generic_backends_are_registered():
    assert set(secret.ADAPTERS) == {"central_provider", "kv_v2", "env"}


def test_central_provider_reads_generic_environment(monkeypatch):
    monkeypatch.setenv("ANSIBLE_SECRET_CENTRAL_URL", "https://example.com")
    monkeypatch.setenv("ANSIBLE_SECRET_CENTRAL_APP_ID", "app")
    monkeypatch.setenv("ANSIBLE_SECRET_CENTRAL_REASON", "deploy")
    with patch.object(
        secret, "urlopen", return_value=Response({"Content": "sample-secret"})
    ) as call:
        assert secret.LookupModule().run(
            ["artifacts/repo-user"], backend="central_provider"
        ) == ["sample-secret"]
    sent = parse_qs(urlsplit(call.call_args.args[0].full_url).query)
    assert sent["AppID"] == ["app"] and sent["Reason"] == ["deploy"]
