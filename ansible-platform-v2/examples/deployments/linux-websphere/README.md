# Ejemplo: WebSphere en Linux

Despliega el artefacto `war` (por digest) del servicio `orders` en `/opt/orders/websphere` de los hosts `linux-01` (destino `orders-websphere`), con el adaptador `linux_adapter_websphere`, y comprueba `https://websphere-dev.example.com/health`.

Los valores son ilustrativos y genéricos. Antes de seguir, lee [examples/README.md](../../README.md): explica la solicitud, el dispatcher y las credenciales, que son comunes a los diez ejemplos.

## Qué hace el dispatcher con este ejemplo

1. Valida la solicitud (`deploy_config_ops/request`) y la guardia del inventario.
2. Descarga solo `.deploy/` con sparse checkout del SHA o tag `gp_ref` desde el repositorio autorizado del proyecto.
3. Lee `golden-path.yaml` y el archivo nativo de la familia, y valida sus esquemas.
4. Toma el lock y registra el inicio.
5. Llama a `strategy_gp_linux`:
   - `strategy_gp_linux` valida el adaptador y el host, verifica conectividad, guarda la versión actual y ejecuta `linux_adapter_websphere`.
   - `healthcheck_ops` comprueba la salud; si falla, el mismo adaptador restaura la versión guardada y la ejecución termina con error.
   - Se limpian los archivos temporales del host.
6. En el cierre publica el resultado, libera el lock y elimina los temporales, aunque un paso falle.

## Archivos de la solicitud

| Archivo | Propósito |
| --- | --- |
| `.deploy/golden-path.yaml` | Índice de la solicitud. `metadata.name` debe ser igual a `gp_project`, y `spec.family` y `spec.adapter` a `gp_family` y `gp_adapter`. |
| `.deploy/linux.yaml` | Configuración nativa de Linux: artefacto con digest, destino, servicio, puerto, ruta de despliegue, verificación de salud y parámetros del adaptador. |

## Solicitud

Familia `linux`, adaptador `websphere`. El dispatcher no recibe la ruta de esta carpeta: recibe las variables `gp_*` y descarga `.deploy/` de la **raíz** del repositorio autorizado del proyecto. Para ejecutar este ejemplo, publica el contenido de `.deploy/` de esta carpeta en la raíz de un repositorio de aplicación autorizado y usa el SHA o tag resultante en `gp_ref`.

Todos los comandos se ejecutan desde `ansible-platform-v2/`.

### ansible-navigator (Execution Environment)

```bash
ansible-navigator run playbooks/golden-path.yml \
  --inventory inventories/dev/hosts.yml \
  --extra-vars '{"gp_project": "orders", "gp_ref": "<sha-de-40-hex-o-refs/tags/etiqueta>", "gp_environment": "dev", "gp_request_id": "<uuid-v4-unico-por-solicitud>", "gp_family": "linux", "gp_adapter": "websphere"}' \
  --extra-vars @gp-credentials.yml \
  --extra-vars awx_job_id=local-1
```

### ansible-playbook dentro del EE

```bash
ansible-navigator exec -- ansible-playbook playbooks/golden-path.yml \
  --inventory inventories/dev/hosts.yml \
  --extra-vars '{"gp_project": "orders", "gp_ref": "<sha-de-40-hex-o-refs/tags/etiqueta>", "gp_environment": "dev", "gp_request_id": "<uuid-v4-unico-por-solicitud>", "gp_family": "linux", "gp_adapter": "websphere"}' \
  --extra-vars @gp-credentials.yml \
  --extra-vars awx_job_id=local-1
```

### AAP

Lanza el job template `golden-path-platform` y responde el survey con estos valores; las credenciales llegan por los tipos de credencial asociados al job template, nunca por el survey.

| Pregunta del survey | Variable | Valor |
| --- | --- | --- |
| Familia | `gp_family` | `linux` |
| Adaptador (solo Linux y database) | `gp_adapter` | `websphere` |
| Proyecto | `gp_project` | `orders` |
| Commit o tag | `gp_ref` | SHA de 40 caracteres hexadecimales o `refs/tags/<etiqueta>` que contiene `.deploy/` |
| Ambiente | `gp_environment` | `dev` |
| ID de solicitud | `gp_request_id` | UUID de 36 caracteres, único por solicitud |

## Validación

Esta solicitud se validó únicamente con `--syntax-check` (ansible-core 2.18, sin EE), con `gp_project=orders`, `gp_ref=refs/tags/v1`, `gp_environment=dev` y un UUID de ejemplo:

```bash
ansible-playbook playbooks/golden-path.yml \
  --inventory inventories/dev/hosts.yml \
  --extra-vars '{"gp_project": "orders", "gp_ref": "refs/tags/v1", "gp_environment": "dev", "gp_request_id": "11111111-1111-4111-8111-111111111111", "gp_family": "linux", "gp_adapter": "websphere"}' \
  --syntax-check
```

`--syntax-check` no ejecuta tareas: no comprueba valores, credenciales ni destinos. El destino debe estar autorizado en `gp_platform.targets.linux.websphere` (`inventories/dev/group_vars/all.yml`): hosts, comandos, rutas, URL de salud, usuario y servicio permitidos.

## Requisitos

- Un repositorio de aplicación autorizado en `gp_platform.projects.orders.repository`, con la carpeta `.deploy/` de este ejemplo en su **raíz**, publicada en el SHA o tag que se pasa en `gp_ref`.
- La referencia `orders/git` y el token de lectura Git (`git_token`) resueltos por la plataforma; el token nunca se escribe en la solicitud ni en el repositorio.
- `gp_credentials` y `gp_record_credentials` entregados por AAP o, en una ejecución local, por un archivo `gp-credentials.yml` fuera de Git (ver [examples/README.md](../../README.md)).
- Lock compartido (`k8s_lease` o `file_lease`) y registro de eventos S3 accesibles desde el EE.
- Hosts del destino `orders-websphere` accesibles por SSH desde el EE, con `host_key_checking` activo (`inventories/dev/hosts.yml` los define como ejemplo).
- Comando autorizado en el destino: `/usr/local/bin/websphere-deploy`.
- Referencia de credencial `orders/linux` (`ANSIBLE_SECRET_LINUX`).
- Usuario y contraseña administrativos de Websphere (`websphere_username` y `websphere_password` en `gp_credentials`).

## Salida esperada (resumen)

No se observó una ejecución real en este repositorio. Si el laboratorio cumple los requisitos, se espera: el resumen del play sin tareas fallidas (`failed=0`), el evento de inicio y el de fin en el registro con el `gp_request_id`, el lock liberado y los temporales eliminados. Una solicitud repetida con el mismo `gp_request_id` ya exitoso termina como duplicada sin volver a desplegar.
