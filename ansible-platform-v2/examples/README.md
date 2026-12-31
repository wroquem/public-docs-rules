# Ejemplos de ejecución del Golden Path v2

Esta carpeta reúne diez ejemplos de `.deploy/`, uno por variante, y explica cómo se ejecuta cada uno. Todos los valores son ilustrativos y genéricos.

> **Estado de la validación.** Los diez comandos se validaron únicamente con `--syntax-check` (ansible-core 2.18, sin Execution Environment, sin AAP). Esa comprobación solo analiza la sintaxis del playbook: no ejecuta tareas ni verifica valores, credenciales o destinos. La ejecución real requiere un laboratorio con los repositorios de aplicación, las credenciales y los destinos de cada familia; no se probó aquí.

## Cómo funciona el dispatcher

Hay un único playbook, `playbooks/golden-path.yml`, que solo llama al rol `strategy_gp_dispatcher`. La solicitud llega por variables, no por una ruta:

| Variable | Qué es | Regla |
| --- | --- | --- |
| `gp_project` | Proyecto autorizado en `gp_platform.projects` | Minúsculas, dígitos y guiones |
| `gp_ref` | Commit o tag que contiene `.deploy/` | SHA de 40 caracteres hexadecimales o `refs/tags/<etiqueta>` |
| `gp_environment` | Ambiente | `dev` en el inventario incluido |
| `gp_request_id` | Identificador único de la solicitud | UUID; también es el dueño del lock |
| `gp_family` | Familia | `k8s`, `linux`, `api` o `database` |
| `gp_adapter` | Adaptador | Obligatorio para `linux` y `database`; no debe enviarse para `api` ni `k8s` |

Con esas variables el dispatcher valida la solicitud, **descarga `.deploy/` de la raíz del repositorio de aplicación autorizado del proyecto** (sparse checkout del SHA o tag `gp_ref`), lee `golden-path.yaml` y el archivo nativo de la familia, toma un lock, registra el inicio y llama a la estrategia de la familia:

| Familia | Estrategia | Adaptador | Archivo nativo |
| --- | --- | --- | --- |
| `linux` | `strategy_gp_linux` | `linux_adapter_<adaptador>` | `linux.yaml` |
| `database` | `strategy_gp_database` | `database_adapter_<adaptador>` | `database.yaml` |
| `api` | `strategy_gp_api` | ninguno | `api.yaml` y `openapi.yaml` |
| `k8s` | `strategy_gp_k8s` | ninguno | `values.yaml` |

Por eso estos ejemplos no se pueden apuntar directamente a `examples/deployments/<variante>/`: el contenido de su carpeta `.deploy/` debe estar en la raíz de un repositorio de aplicación autorizado, publicado en el SHA o tag que se envía en `gp_ref`.

## Variantes

| Variante | `gp_family` | `gp_adapter` | Carpeta |
| --- | --- | --- | --- |
| Node.js en Linux | `linux` | `nodejs` | [`deployments/linux-nodejs`](deployments/linux-nodejs/README.md) |
| Python en Linux | `linux` | `python` | [`deployments/linux-python`](deployments/linux-python/README.md) |
| WebLogic en Linux | `linux` | `weblogic` | [`deployments/linux-weblogic`](deployments/linux-weblogic/README.md) |
| WebSphere en Linux | `linux` | `websphere` | [`deployments/linux-websphere`](deployments/linux-websphere/README.md) |
| PostgreSQL | `database` | `postgresql` | [`deployments/database-postgresql`](deployments/database-postgresql/README.md) |
| Oracle | `database` | `oracle` | [`deployments/database-oracle`](deployments/database-oracle/README.md) |
| MongoDB | `database` | `mongodb` | [`deployments/database-mongodb`](deployments/database-mongodb/README.md) |
| Teradata | `database` | `teradata` | [`deployments/database-teradata`](deployments/database-teradata/README.md) |
| API en el gateway | `api` | no se envía | [`deployments/api`](deployments/api/README.md) |
| Aplicación en Kubernetes u OpenShift | `k8s` | no se envía | [`deployments/k8s`](deployments/k8s/README.md) |

Cada README de variante trae el comando exacto, el equivalente dentro del EE, los valores del survey de AAP, la validación con `--syntax-check` y los requisitos.

## Comando común con ansible-navigator

Desde `ansible-platform-v2/`, con el EE definido en `ansible-navigator.yml` (sustituye su digest de ejemplo por el verificado):

```bash
ansible-navigator run playbooks/golden-path.yml \
  --inventory inventories/dev/hosts.yml \
  --extra-vars '<solicitud-json>' \
  --extra-vars @gp-credentials.yml \
  --extra-vars awx_job_id=local-1
```

Donde `<solicitud-json>` es el objeto de la tabla de la variante, por ejemplo:

```json
{"gp_project": "orders", "gp_ref": "<sha-de-40-hex-o-refs/tags/etiqueta>", "gp_environment": "dev", "gp_request_id": "<uuid-v4-unico-por-solicitud>", "gp_family": "linux", "gp_adapter": "nodejs"}
```

El equivalente `ansible-playbook` dentro del EE usa los mismos argumentos:

```bash
ansible-navigator exec -- ansible-playbook playbooks/golden-path.yml \
  --inventory inventories/dev/hosts.yml \
  --extra-vars '<solicitud-json>' \
  --extra-vars @gp-credentials.yml \
  --extra-vars awx_job_id=local-1
```

`awx_job_id` lo exige el dispatcher para el registro: AAP lo inyecta; en una ejecución local se pasa a mano. `ansible-navigator exec` requiere el EE habilitado y un motor de contenedores; no se ejercitó en este repositorio. El mismo `ansible-playbook` sí se validó fuera del EE con `--syntax-check`.

### Credenciales locales

En AAP los valores llegan por los tipos de credencial de `aap/credential-types.yml`. En una ejecución local, crea `gp-credentials.yml` **fuera de Git** (cífralo con `ansible-vault`) con la forma siguiente y valores obtenidos del gestor de secretos; nunca los escribas en este repositorio:

```yaml
gp_credentials:
  git_token: <valor-desde-el-gestor-de-secretos>
  deployment: <valor-desde-el-gestor-de-secretos>
  orders/k8s: <valor-desde-el-gestor-de-secretos>
  orders/linux: <valor-desde-el-gestor-de-secretos>
  orders/api: <valor-desde-el-gestor-de-secretos>
  orders/database: <valor-desde-el-gestor-de-secretos>
gp_record_credentials:
  access_key: <valor-desde-el-gestor-de-secretos>
  secret_key: <valor-desde-el-gestor-de-secretos>
```

Las variables `ANSIBLE_SECRET_*` que `ansible-navigator.yml` lista en `environment-variables.pass` deben estar definidas en el entorno del que lanza el comando. Los servidores WebLogic y WebSphere añaden sus usuarios y contraseñas administrativos (`weblogic_username`, `weblogic_password`, `websphere_username`, `websphere_password`).

## Lanzamiento en AAP

El job template `golden-path-platform` (`aap/job-template-platform.yml`) tiene `ask_variables_on_launch: false` y survey habilitado: las seis variables de la solicitud se suministran por el survey y las credenciales por los tipos de credencial asociados. No se admiten variables libres. Cada README de variante lista los valores del survey.

## Qué falta para una ejecución real

- Un repositorio de aplicación autorizado con `.deploy/` en la raíz, publicado en un SHA o tag.
- Un EE accesible (digest verificado) y un motor de contenedores, o un controlador AAP con el job template aprovisionado.
- Credenciales, destinos, lock (`k8s_lease` o `file_lease`) y registro de eventos S3 del laboratorio.
- Para `database`, el migrador y `flyway` o `bteq` en la imagen del EE.
