# Lookup de secretos

El adaptador resuelve credenciales desde una bóveda para los playbooks de Ansible Core. Destino: control node; nivel: herramienta liviana; dueño: equipo de plataforma. Versión: 1.0.0.

`ansible.cfg` configura `lookup_plugins = ./plugins/lookup`. Ejecute Ansible desde `ansible-platform`. Elija el backend con `ACO_SECRET_BACKEND` o `backend` en el lookup.

| Backend | Variables de configuración |
| --- | --- |
| cyberark_ccp | `ACO_SECRET_CYBERARK_CCP_URL`, `ACO_SECRET_CYBERARK_APP_ID`, `ACO_SECRET_CYBERARK_CLIENT_CERT`, `ACO_SECRET_CYBERARK_CLIENT_KEY`, `ACO_SECRET_CYBERARK_CA_CERT`, `ACO_SECRET_CYBERARK_VERIFY_SSL`, `ACO_SECRET_CYBERARK_TIMEOUT` |
| openbao | `OPENBAO_ADDR`, `OPENBAO_TOKEN`, `OPENBAO_NAMESPACE`; respaldo `VAULT_ADDR`, `VAULT_TOKEN`, `VAULT_NAMESPACE` |
| hashicorp_vault | `VAULT_ADDR`, `VAULT_TOKEN`, `VAULT_NAMESPACE` |

KV v2 usa `ACO_SECRET_KV_MOUNT` (por defecto `secret`), `ACO_SECRET_KV_TIMEOUT` (30 segundos), `ACO_SECRET_KV_CA_CERT` y `ACO_SECRET_KV_VERIFY_SSL`. La verificación TLS está activa por defecto. Cada opción admite su equivalente como argumento de lookup: `ccp_url`, `app_id`, `client_cert`, `client_key`, `ca_cert`, `verify_ssl`, `timeout`, `addr`, `token`, `namespace`, `mount` y `field`. `ACO_SECRET_FIELD` también configura el campo.

En CCP el término es la consulta `Safe=...;Object=...`; se devuelve `Content` salvo que `field` indique otro campo. En KV v2 el término es la ruta bajo el mount; se devuelve la única clave o `value`, y se requiere `field` si hay varias sin `value`.

En ansible-core 2.19 o posterior se registra cada valor mediante `register_secret` cuando está disponible. En versiones anteriores no se registra; use `no_log` en tareas que manipulen credenciales y proteja su salida.

```yaml
access_credential: "{{ lookup('secret', 'Safe=OCP-DEV;Object=sa-deploy-app-demo') }}"
```

Desde `ansible-platform`, ejecute `pytest -q plugins/lookup/tests` y `ruff check plugins/lookup && ruff format --check plugins/lookup`.

El argumento `backend` puede elegirse independientemente en cada llamada para consultar varios gestores en una ejecución. Los adaptadores propios se registran mediante `register_adapter`.
