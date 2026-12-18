# secrets_ops

Lee y escribe secretos por nombre estándar mediante adaptadores de gestores, sin imprimir sus valores. La escritura es genérica y sirve a cualquier aplicación.

**Manejo de errores:** rol primitivo y atómico. Falla rápido y no lleva `block`/`rescue`: el error sube a la estrategia que lo incluyó. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

**Colecciones:** usa módulos de `ansible.builtin` y un action plugin propio que usa `yaml` y `VaultLib` de `ansible-core`. OpenBao e Infisical se leen por su API HTTP, sin `community.hashi_vault` ni `infisical.vault` (ver el ADR-001 en `docs/adr/`).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | Sí: un solo recurso; no llama a otros atómicos |
| Idempotente | `read` sí; `write` puede informar cambios al actualizar el gestor |
| Vuelta atrás | `read` no aplica; `write` requiere restaurar el valor anterior desde el gestor. |


## Entry points

| Operación | Descripción |
|---|---|
| `read` | Resuelve nombres con una cadena de gestores y publica el fact y el origen. |
| `write` | Escribe valores en un gestor y publica `secrets_ops_write_result` sin valores. |

`write` usa el mismo mapa y opciones de gestor que `read`, sin cadena de respaldo. Ansible Vault conserva las demás claves y escribe el archivo cifrado conservando el modo y propietario originales; OpenBao conserva las claves vecinas de KV v2 e Infisical crea o actualiza el secreto. Los fallos detienen la operación. CyberArk sigue sin integrar.

Las opciones, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`.

## Patrón: adaptador + resolver

Los playbooks y las estrategias no conocen la fuente de los datos: piden **nombres estándar** y
consumen siempre el mismo fact. Tres piezas:

1. **Contrato declarativo** (`secrets_ops_map`): nombre estándar -> ubicación. Cada entrada lleva
   `path` (`ruta#clave`, común a todos los gestores) y, si un gestor guarda el secreto en otro
   sitio, `backends` (gestor -> `ruta#clave`). La estrategia pide solo nombres
   (`secrets_ops_names`); cambiar dónde vive un secreto es cambiar el mapa en el YAML de ejecución.
2. **Adaptadores** (`tasks/backends/<gestor>.yml`): cada uno recibe los pendientes
   (`__secrets_ops_requests`, nombre -> `ruta#clave` de ese gestor) y devuelve
   `__secrets_ops_found` (nombre -> valor, solo lo que encontró) y un estado sin valores. Exigen
   sus opciones con un `assert`, y todo lo que toca valores o credenciales va con `no_log: true`.
3. **Resolver** (`tasks/read.yml` y `tasks/resolve.yml`): recorre `secrets_ops_backend` y después
   `secrets_ops_fallback`, en ese orden, pidiendo a cada gestor solo lo que sigue pendiente.

| Situación del gestor | Qué hace el resolver |
|---|---|
| Responde y tiene la clave | La resuelve; los siguientes gestores ya no la piden |
| Caído (sin conexión, timeout, status -1, 5xx o archivo inexistente) | Lo anota como "no disponible" y pasa al siguiente |
| Infisical sin las variables de entorno `INFISICAL_*` que declaran sus opciones | Lo anota como "no configurado" (cuenta como no disponible), nombra las variables que faltan (nunca valores) y pasa al siguiente |
| No tiene la ruta o la clave (404) | La deja pendiente para el siguiente |
| Credencial o petición inválida, o permiso denegado (OpenBao: cualquier 4xx salvo 404; Infisical: 400/401/403; Vault que no descifra) | **Falla en el acto**: nunca pasa al respaldo, para no esconder un token vencido o un permiso mal dado |

Si al final falta algún nombre, el rol falla nombrando los secretos y el estado de cada gestor de
la cadena (nunca valores); si Infisical no estaba configurado, la traza lo dice con las variables que faltan. Sin fallback (`secrets_ops_fallback: []`) un gestor caído falla igual.

Salida:

- el fact `secrets_ops_fact`: `{nombre estándar: valor}` con todos los secretos pedidos;
- el fact `secrets_ops_sources`: `{nombre estándar: gestor}` (sin valores). Las estrategias lo pasan
  a `deploy_record` (`secretos_origen` en el fact local y en el registro), y el rol lo informa en
  una tarea `secrets_ops origen: ...` que queda en el log de Ansible y en la traza de Jaeger.

| Gestor | De dónde lee | Opciones (`secrets_ops_backend_options.<gestor>`) |
|---|---|---|
| `openbao` | API HTTP de OpenBao, motor KV v2 (`GET /v1/<mount>/data/<ruta>`), desde el control node. Sirve igual para HashiCorp Vault | `url`, `token_file`, `mount`, `validate_certs`, `timeout` |
| `ansible_vault` | YAML cifrado con ansible-vault: bajo la clave `secrets`, cada ruta y dentro clave -> valor | `file` (la contraseña llega con `--vault-password-file`: un script como `tools/vault-pass-env.sh` que la toma de una variable de entorno, nunca un archivo del repo) |
| `infisical` | API REST de Infisical (cloud o self-hosted): login de Universal Auth con la Machine Identity y `GET /api/v4/secrets/<clave>?secretPath=/<ruta>` del ambiente | `url`, `environment`, `project_id_env`, `client_id_env`, `client_secret_env` (nombres de variables de entorno del control node, no valores), `validate_certs`, `timeout` |

`validate_certs` es obligatorio en los gestores HTTP: no hay valor por defecto escondido.

Formato del archivo de Ansible Vault (antes de cifrarlo; ver
`vars/secrets/lab-secrets.example.yml`):

```yaml
secrets:
  lab/python-api/db:
    password: "..."
```

En Infisical, `lab/python-api/db#password` es el secreto `password` de la carpeta
`/lab/python-api/db` del ambiente elegido.

### Agregar un gestor nuevo

1. Crear `tasks/backends/<gestor>.yml`: exige sus opciones
   (`secrets_ops_backend_options.<gestor>.*`) con un `assert`, lee cada entrada de
   `__secrets_ops_requests` y deja `__secrets_ops_found` (`{nombre: valor}`, solo lo encontrado) y
   `__secrets_ops_status`. Caído: estado "no disponible" y sigue; no configurado: estado "no configurado" con los nombres de las variables que faltan y sigue; credencial o petición inválida: `assert` que
   falla con "no pasa al gestor de respaldo". Todo con `no_log: true`.
2. Agregar `<gestor>` a `choices` de `secrets_ops_backend` y de `secrets_ops_fallback`, y describir
   sus opciones en `secrets_ops_backend_options` (`meta/argument_specs.yml`).
3. Sumarlo a las pruebas del lab (`tests/lab/strategies/contract.yml`, `secrets-failures.yml` y la
   lista de gestores de `tests/lab/run-lab-tests.sh`): la misma batería debe dar la misma salida.

Ninguna estrategia cambia.

## Ejemplo

```yaml
- name: Leer los secretos de la aplicación
  ansible.builtin.include_role:
    name: secrets_ops
    tasks_from: read
  vars:
    secrets_ops_backend: "{{ strategy_x_secrets_backend }}"
    secrets_ops_fallback: "{{ strategy_x_secrets_fallback }}"
    secrets_ops_backend_options: "{{ strategy_x_secrets_backend_options }}"
    secrets_ops_map: "{{ strategy_x_secrets_map }}"
    secrets_ops_names: "{{ strategy_x_secrets }}"
    secrets_ops_fact: __strategy_x_secrets
```

Y en el YAML de ejecución; cambiar de gestor es cambiar solo `strategy_x_secrets_backend`, y el
respaldo es una lista en orden:

```yaml
strategy_x_secrets: [db_password]
strategy_x_secrets_map:
  db_password:
    path: lab/python-api/db#password
strategy_x_secrets_backend: openbao
strategy_x_secrets_fallback: [infisical]
strategy_x_secrets_backend_options:
  openbao:
    url: http://172.28.0.40:8200
    token_file: /opt/lab-secrets/openbao-dev-token
    mount: secret
    validate_certs: true
    timeout: 10
  ansible_vault:
    file: /opt/lab-secrets/lab-secrets.vault.yml
  infisical:
    url: https://app.infisical.com
    environment: dev
    project_id_env: INFISICAL_LAB_PROJECT_ID
    client_id_env: INFISICAL_LAB_CLIENT_ID
    client_secret_env: INFISICAL_LAB_CLIENT_SECRET
    validate_certs: true
    timeout: 20
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `read`

Resuelve secretos por nombre estándar con una cadena ordenada de gestores (adaptador y resolver) y publica un fact normalizado (nombre -> valor) más el gestor que resolvió cada uno, sin imprimir valores.

**Cuándo usarla:** Antes de escribir configuración con credenciales, para leer los secretos de la aplicación sin ponerlos en el YAML de valores.

**Salida:** El fact nombrado en secrets_ops_fact (nombre -> valor, nunca se imprime) y secrets_ops_sources (nombre -> gestor que lo resolvió).

```yaml
- name: Pagos | Leer los secretos de la aplicación
  ansible.builtin.include_role:
    name: secrets_ops
    tasks_from: read
  vars:
    secrets_ops_backend: ansible_vault
    secrets_ops_fallback: []
    secrets_ops_names:
      - db_password
    secrets_ops_map:
      db_password:
        path: dev/pagos-api/db#password
    secrets_ops_fact: pagos_secrets
    secrets_ops_backend_options:
      ansible_vault:
        file: /srv/ansible/secretos/dev.vault.yml
```

### `write`

Escribe secretos por nombre estándar en un gestor sin mostrar valores.

**Cuándo usarla:** Para actualizar un secreto de una aplicación en el gestor elegido.

**Salida:** secrets_ops_write_result (nombre -> booleano, sin valores).

```yaml
- name: Pagos | Escribir el secreto de la aplicación
  ansible.builtin.include_role:
    name: secrets_ops
    tasks_from: write
  vars:
    secrets_ops_backend: ansible_vault
    secrets_ops_backend_options:
      ansible_vault:
        file: /srv/ansible/secretos/dev.vault.yml
    secrets_ops_map:
      db_password:
        path: dev/pagos-api/db#password
    secrets_ops_names:
      - db_password
    secrets_ops_values:
      db_password: '{{ app_secrets.db_password }}'
```

## CyberArk

El backend `cyberark` es un adaptador genérico sin integrar: falla con un mensaje explícito y no contacta ningún endpoint. TODO: integrar el proveedor y su autenticación antes de usarlo.

## Prueba en el laboratorio

`tests/lab/run-lab-tests.sh secrets` (también dentro de `strategies` y `full`):

- `tests/lab/strategies/contract.yml`: la misma batería contra cada gestor (lectura completa por
  nombres estándar con su origen, y un secreto inexistente que debe fallar nombrándolo); las
  salidas se comparan por hash y deben ser idénticas en los tres.
- `tests/lab/strategies/secrets-failures.yml`, por gestor: caído sin fallback, credencial
  inválida con los demás gestores de respaldo (debe fallar igual) y clave faltante en toda la cadena.
- `tests/lab/strategies/secrets-fallback.yml`: OpenBao caído resuelto por el siguiente gestor, una
  clave que solo tiene Ansible Vault resuelta por él, Ansible Vault caído resuelto por OpenBao, OpenBao
  respondiendo 400 (un servidor local de prueba, `tests/lab/http-status-server.py`) que falla sin usar
  el respaldo, e Infisical sin variables de entorno, como principal con OpenBao de respaldo (resuelve
  OpenBao y la traza dice "no configurado") y como único gestor (falla nombrando el gestor, las variables y
  los secretos). Estos dos últimos no necesitan red ni credenciales de Infisical.

Infisical se prueba si el control node recibe `INFISICAL_LAB_*` (lab.sh las pasa desde
`LAB_INFISICAL_ENV_FILE`); si no, se omite y lo dice. `LAB_REQUIRE_INFISICAL=true` lo hace obligatorio.

CyberArk CCP usa la API REST Accounts, equivalente a `cyberark.pas.cyberark_credential` de `cyberark.pas` 1.0.40. Se requiere AppID y se admite mTLS opcional.
