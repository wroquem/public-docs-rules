# Lookup de secretos

El adaptador resuelve credenciales desde un gestor de secretos para los playbooks de Ansible Core. Destino: control node y contenedor del Execution Environment; nivel: herramienta liviana; dueño: equipo de plataforma. Versión: 1.0.0.

`ansible.cfg` configura `lookup_plugins = ./plugins/lookup`. Ejecute Ansible desde `ansible-platform`. Elija el backend con `ANSIBLE_SECRET_BACKEND` o `backend` en el lookup.

## Rutas genéricas

El término del lookup es siempre una ruta genérica: `<ámbito>/<objeto>` o `<ámbito>/<entorno>/<nombre>`, en minúsculas, con segmentos no vacíos formados por letras, dígitos y los separadores `.`, `_` y `-`, y sin espacios ni `;`, `+`, `&` o `%`. Ejemplos: `cluster/ocp-dev/sa-deploy-app-demo`, `artifacts/repo-user`, `artifacts/repo-password`. Cada adaptador traduce la ruta a su sintaxis nativa por dentro; el lookup rechaza los términos que ya vengan en sintaxis nativa. La excepción es el backend `env`, cuyo término es el nombre de la variable de entorno.

## Backends

| Backend | Qué consulta | Variables de configuración |
| --- | --- | --- |
| `central_provider` | Proveedor central de credenciales | `ANSIBLE_SECRET_CENTRAL_URL`, `ANSIBLE_SECRET_CENTRAL_APP_ID` (identidad de la aplicación), `ANSIBLE_SECRET_CENTRAL_REASON` (opcional), `ANSIBLE_SECRET_CENTRAL_CLIENT_CERT`, `ANSIBLE_SECRET_CENTRAL_CLIENT_KEY`, `ANSIBLE_SECRET_CENTRAL_CA_CERT`, `ANSIBLE_SECRET_CENTRAL_VERIFY_SSL`, `ANSIBLE_SECRET_CENTRAL_TIMEOUT` |
| `kv_v2` | Gestor de secretos compatible con KV v2 | `ANSIBLE_SECRET_KV_ADDR`, `ANSIBLE_SECRET_KV_TOKEN`, `ANSIBLE_SECRET_KV_NAMESPACE`, `ANSIBLE_SECRET_KV_MOUNT` (por defecto `secret`), `ANSIBLE_SECRET_KV_CA_CERT`, `ANSIBLE_SECRET_KV_VERIFY_SSL`, `ANSIBLE_SECRET_KV_TIMEOUT` (30 segundos) |
| `env` | Variables de entorno | Ninguna: el término es el nombre de la variable |

La verificación TLS está activa por defecto. Cada opción admite su equivalente como argumento de lookup: `url`, `app_id`, `reason`, `client_cert`, `client_key`, `ca_cert`, `verify_ssl`, `timeout`, `addr`, `token`, `namespace`, `mount` y `field`. Los argumentos explícitos prevalecen sobre las variables de entorno. `ANSIBLE_SECRET_FIELD` también configura el campo. Todas llegan al contenedor del Execution Environment por `environment-variables.pass` de `ansible-navigator.yml`.

## Traducción de la ruta en el proveedor central

El adaptador `central_provider` arma su consulta nativa con una regla determinista:

- El último segmento es el objeto y se usa tal cual.
- El penúltimo segmento es el contenedor y se pasa a mayúsculas.
- Un primer segmento adicional (el ámbito, en las rutas de tres segmentos) solo clasifica la ruta y no forma parte de la consulta.
- Se admiten dos o tres segmentos; cualquier otra cantidad se rechaza.

`cluster/ocp-dev/sa-deploy-app-demo` consulta el contenedor `OCP-DEV` y el objeto `sa-deploy-app-demo`; `artifacts/repo-user` consulta `ARTIFACTS` y `repo-user`. Se devuelve el campo de contenido salvo que `field` indique otro.

## Traducción de la ruta en KV v2

La ruta se usa relativa al mount (`/v1/<mount>/data/<ruta>`). Se devuelve la única clave o `value`; se requiere `field` si hay varias sin `value`.

## Mascarado

En ansible-core 2.19 o posterior se registra cada valor mediante `register_secret` cuando está disponible. En versiones anteriores no se registra; use `no_log` en tareas que manipulen credenciales y proteja su salida.

```yaml
access_credential: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
repo_password: "{{ lookup('secret', 'artifacts/repo-password', backend='kv_v2') }}"
```

## Pruebas

Desde `ansible-platform`, ejecute `pytest -q plugins/lookup/tests` y `ruff check plugins/lookup && ruff format --check plugins/lookup`.

El argumento `backend` puede elegirse independientemente en cada llamada para consultar varios gestores en una ejecución. Los adaptadores propios se registran mediante `register_adapter` y reciben la ruta genérica y las opciones.

El lookup `connection_origin` comprueba las claves de extra-vars antes del despliegue. Rechaza las variables de conexión y las variables internas de los roles; si no puede consultar el contexto del controlador, falla de forma cerrada. El inventario contiene las referencias a secretos y la CA; los valores secretos se resuelven en tiempo de ejecución.

La estrategia `guarded_linear`, configurada en `ansible.cfg` y en el playbook de despliegue, consulta este lookup antes de ejecutar tareas, incluso con selección por tags o por nombre. Los playbooks que incluyan el rol deben conservar esa estrategia; no se admite sustituirla. El rol también comprueba el origen al comenzar sus tareas. La validación automática de argumentos precede a esas tareas y puede resolver credenciales, por lo que esta comprobación adicional no sustituye la estrategia.
