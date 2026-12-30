# Golden Path v2 para principiantes

[Golden Path v2](index.md) · [Inicio](../../../index.html) · [Versión HTML](guia-principiantes.html)

Esta guía explica la v2 con palabras sencillas. Cada idea trae una analogía y un ejemplo tomado del repositorio. Todo lo que se describe existe en `ansible-platform-v2/`. Lo que aún no está hecho se marca como **pendiente**. Los datos de los ejemplos son ficticios.

## 1. Qué es, en una frase

El Golden Path v2 es una sola puerta de entrada en Ansible Automation Platform (AAP) que recibe una solicitud de despliegue, comprueba que sea válida y segura, y la ejecuta de la misma forma para cuatro familias: `k8s`, `linux`, `api` y `database`.

**Analogía:** es la ventanilla única de un banco. Llegas con un formulario, siempre la misma ventanilla, y detrás de ella cada trámite sigue su propio procedimiento.

## 2. Las piezas

| Pieza | Qué hace | Analogía |
| --- | --- | --- |
| IDP (plataforma de desarrolladores) | Pide el despliegue. Solo habla con la API de AAP. | El cliente que llena el formulario. |
| Job template (JT) | Plantilla de AAP `golden-path-platform`. Define qué playbook corre y qué preguntas (survey) se hacen. | El formulario impreso, con casillas fijas. |
| Survey | Las seis preguntas del formulario: `gp_family`, `gp_adapter`, `gp_project`, `gp_ref`, `gp_environment`, `gp_request_id`. | Las casillas del formulario. |
| Execution Environment (EE) | Imagen de contenedor con Ansible, colecciones y Helm. Es donde corre el playbook. | Una cocina equipada, siempre igual. |
| Container group | Grupo de AAP que lanza un pod nuevo con la imagen del EE por cada job. Se llama `golden-path-containers`. Hay un grupo de respaldo con VMs: `golden-path-vms`. | Una cocina nueva y limpia para cada pedido. |
| Playbook `golden-path.yml` | Un play con un solo rol: el dispatcher. | La ventanilla. |
| Dispatcher (`strategy_gp_dispatcher`) | Valida, descarga la configuración, toma el lock, elige la familia y cierra. En el repo se llama dispatcher; no existe un componente llamado "lanzador". | El cajero que revisa el formulario y pasa el trámite al área correcta. |
| Estrategia de familia (`strategy_gp_k8s`, `strategy_gp_linux`, `strategy_gp_api`, `strategy_gp_database`) | Dirige el despliegue de su familia y decide la recuperación. | El jefe de cada área. |
| Roles `*_ops` | Operaciones pequeñas y reutilizables: `lock_ops`, `credentials_ops`, `k8s_ops`... | Las herramientas del taller. |
| Lock (`lock_ops`) | Evita que dos despliegues pisen lo mismo a la vez. | El letrero de "ocupado" en un baño. |
| Registro (`deploy_record_ops`) | Anota el inicio y el resultado de la ejecución. | El cuaderno de visitas. |
| Firma (`cosign`) | Comprueba que un artefacto es auténtico antes de usarlo. | El sello de lacre de una carta. |

Las capas son tres. La capa 3 es el playbook. La capa 2 son el dispatcher, las estrategias y los adaptadores. La capa 1 son los roles `*_ops`. Solo Linux y base de datos tienen adaptadores (por ejemplo `linux_adapter_weblogic`). Kubernetes y API llaman directo a los roles `*_ops`.

El playbook completo es este:

```yaml
# ansible-platform-v2/playbooks/golden-path.yml
- name: Golden Path
  hosts: localhost,all
  gather_facts: false
  roles:
    - strategy_gp_dispatcher
```

## 3. El viaje de una ejecución

Ejemplo: desplegar la app `orders` en Kubernetes, en `dev`.

```mermaid
flowchart TD
  A[IDP lanza el JT por la API de AAP] --> B[AAP crea un pod con el EE]
  B --> C[Guardia de inventario]
  C --> D[Validar la solicitud]
  D --> E[Descargar .deploy/ de Git]
  E --> F[Leer y validar la configuración]
  F --> G[Tomar el lock]
  G --> H[Registrar inicio]
  H --> I[Estrategia de la familia: helm]
  I --> J[Registrar resultado, soltar lock, limpiar]
```

| Paso | Qué pasa | Qué archivo se lee |
| --- | --- | --- |
| 1 | La IDP lanza el JT con las seis respuestas del survey. | `aap/job-template-platform.yml` |
| 2 | AAP elige un grupo y levanta un pod con la imagen del EE. | `aap/container-group.yml`, `execution-environments/platform/execution-environment.yml` |
| 3 | Corre el playbook. Antes de la primera tarea, la guardia comprueba que el ambiente es `dev` y que el inventario coincide. | `playbooks/golden-path.yml`, `roles/strategy_gp_dispatcher/meta/main.yml`, `roles/inventory_guard_ops/tasks/main.yml` |
| 4 | Se valida la solicitud contra un esquema y se busca el repositorio del proyecto. | `schemas/request.schema.json`, `inventories/dev/group_vars/all.yml` |
| 5 | Se descarga solo la carpeta `.deploy/` con sparse checkout, en un commit exacto. | `roles/deploy_source_ops/tasks/fetch.yml` |
| 6 | Se leen `golden-path.yaml` y `values.yaml` y se validan con esquemas. | `.deploy/golden-path.yaml`, `.deploy/values.yaml`, `schemas/golden-path.schema.json` |
| 7 | Se toma el lock con la clave `dev/orders/k8s`. | `roles/lock_ops/tasks/acquire.yml` |
| 8 | Se comprueba que existe el rol de la familia y se registra el inicio. | `roles/strategy_gp_dispatcher/vars/main.yml`, `roles/deploy_record_ops/tasks/start.yml` |
| 9 | `strategy_gp_k8s` valida la credencial y despliega el chart con Helm. | `roles/strategy_gp_k8s/tasks/main.yml`, `roles/k8s_ops/tasks/deploy.yml` |
| 10 | Se publica el resultado, se suelta el lock y se borran los temporales. | `roles/deploy_record_ops/tasks/finish.yml`, `roles/lock_ops/tasks/release.yml`, `roles/deploy_source_ops/tasks/cleanup.yml` |

### Qué se pregunta (paso 1)

El survey solo admite estos campos. No hay variables libres.

```yaml
# aap/job-template-platform.yml (resumen)
survey_spec:
  spec:
  - variable: gp_family        # k8s, linux, api o database
  - variable: gp_adapter       # solo Linux y database
  - variable: gp_project       # por ejemplo: orders
  - variable: gp_ref           # SHA de 40 caracteres o refs/tags/<tag>
  - variable: gp_environment   # hoy solo: dev
  - variable: gp_request_id    # UUID de 36 caracteres
```

**Analogía:** un formulario con casillas cerradas. No puedes escribir una nota al margen.

### Qué hay en el proyecto (pasos 5 y 6)

El proyecto guarda su configuración en la carpeta `.deploy/` de su repositorio.

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: k8s
```

```yaml
# .deploy/values.yaml
replicaCount: 3
image:
  repository: registry.example.com/apps/orders
  digest: sha256:3333333333333333333333333333333333333333333333333333333333333333
service:
  port: 8080
```

El `golden-path.yaml` es el índice: dice a qué proyecto y familia pertenece. El `values.yaml` es la configuración nativa de la familia (aquí, los valores del chart Helm). El proyecto debe coincidir con `gp_project`, y la familia con `gp_family`. Si no coinciden, la ejecución falla.

**Analogía:** el índice es la carátula de una carpeta y `values.yaml` es el contenido.

Reglas de seguridad al leer (`roles/deploy_config_ops/files/load.py` y `roles/deploy_source_ops/tasks/fetch.yml`):

- La referencia debe ser un SHA completo o un tag. Las ramas no se aceptan, porque cambian.
- No se permiten plantillas (`{{ }}`) dentro de `.deploy/`.
- No se permiten enlaces simbólicos.
- No se permiten variables de conexión como `ansible_*` o `become`.

## 4. Cómo se inyecta una variable y una credencial

Una variable puede venir de tres lugares. Cada lugar tiene un dueño distinto.

| Origen | Quién lo controla | Ejemplo | Archivo |
| --- | --- | --- | --- |
| Survey | Quien pide el despliegue | `gp_project: orders` | `aap/job-template-platform.yml` |
| Plataforma | El equipo de plataforma | `gp_platform`: repositorios, destinos, backend de lock | `inventories/dev/group_vars/all.yml` |
| Proyecto | El equipo de la app | `replicaCount: 3` | `.deploy/values.yaml` |

La idea clave: quien pide el despliegue no puede elegir destinos ni credenciales. Solo puede elegir entre lo que la plataforma ya autorizó.

### Una variable, paso a paso

El usuario escribe `gp_project: orders`. El dispatcher lo pasa a `request.py`, que lo busca en la plataforma:

```yaml
# inventories/dev/group_vars/all.yml
gp_platform:
  projects:
    orders:
      repository: https://git.example.com/projects/orders.git
  targets:
    k8s:
      orders-k8s:
        namespace: orders-dev
        credential_ref: orders/k8s
```

Si `orders` no existe en `gp_platform.projects`, la solicitud falla. **Analogía:** pedir un plato que no está en la carta.

### Una credencial, paso a paso

Los valores secretos no están en Git ni en el survey. AAP los guarda en un tipo de credencial personalizado y los entrega al job de dos formas: como variables de entorno `ANSIBLE_SECRET_*` y como la variable `gp_credentials`.

```yaml
# aap/credential-types.yml (resumen)
injectors:
  env:
    ANSIBLE_SECRET_GIT_TOKEN: '{{ git_token }}'
    ANSIBLE_SECRET_K8S: '{{ k8s_credential }}'
  extra_vars:
    gp_credentials:
      git_token: '{{ git_token }}'
      orders/k8s: '{{ k8s_credential }}'
```

El flujo para `k8s` es este:

1. La plataforma dice que el destino `orders-k8s` usa la referencia `orders/k8s` (`credential_ref`).
2. `credentials_ops` comprueba que la referencia está autorizada y que `gp_credentials` trae su valor.
3. `strategy_gp_k8s` usa ese valor como `kubeconfig` de Helm.
4. Las tareas con secretos llevan `no_log: true`, para que no salgan en el log.

El token de Git sigue otro camino: `deploy_source_ops` lo entrega a Git mediante un script temporal (`GIT_ASKPASS`), con permisos `0700`. Ese token debe ser de solo lectura.

**Analogía:** el formulario trae el nombre de la llave ("orders/k8s"), pero la llave la guarda el portero (AAP) y solo la entrega a quien está autorizado.

Los archivos `.deploy/` solo contienen referencias, nunca valores. Por ejemplo, un archivo de valores puede decir `DATABASE_URL: orders/database`, que es el nombre de una credencial.

## 5. Qué pasa si algo falla

### Rescue: el plan B

El dispatcher envuelve todo en un `block` con `rescue` y `always`.

- `block`: los pasos normales.
- `rescue`: si un paso falla, guarda el nombre de la tarea que falló y termina con error: `Falló el Golden Path en: <tarea>`.
- `always`: pase lo que pase, publica el resultado, suelta el lock y limpia los temporales.

En `always`, cada cierre está en su propio bloque. Si uno falla, los otros se ejecutan igual. Al final, si alguno falló, el job termina con error.

**Analogía:** al salir de casa, aunque se te caiga el café, igual apagas la luz y cierras la puerta.

La familia también tiene su propio `rescue`. En k8s, si Helm falla, intenta restaurar la revisión anterior:

```yaml
# roles/strategy_gp_k8s/tasks/main.yml (resumen)
rescue:
  - name: Helm | Restaurar revisión
    ansible.builtin.include_role:
      name: k8s_ops
      tasks_from: rollback
    when: __gp_snapshot is defined and (__gp_snapshot.exists | default(false))
```

> **Pendiente:** el rollback de k8s espera la variable `__gp_snapshot.revision`, pero hoy ninguna tarea de k8s guarda la revisión previa de Helm. Sin ese dato, la condición no se cumple y no se restaura nada. Linux sí guarda una copia previa con `artifact_ops` (`snapshot`) antes de desplegar.

### Lock: el letrero de ocupado

El lock evita que dos ejecuciones toquen lo mismo a la vez. La clave es `ambiente/proyecto/familia`, por ejemplo `dev/orders/k8s`. Para `database` la clave es `database_lock_key` del destino, como `dev/orders-primary`, porque dos proyectos pueden compartir una base.

- Si el lock está ocupado, espera hasta 300 segundos y reintenta cada 5 (`roles/lock_ops/vars/main.yml`).
- Si ya hay otra solicitud con el mismo ID en curso, falla con `duplicate_running`.
- Si el mismo ID ya terminó bien, devuelve `duplicate_succeeded` y se omite el despliegue. Repetir un clic no repite el despliegue.
- Si el proceso muere sin soltar el lock, el lease vence solo (TTL).

Hay dos backends de lock. En el inventario `dev` está activo `file_lease`, solo para laboratorio: no renueva y rechaza cualquier ID repetido, incluso tras un fallo. El backend `k8s_lease` es el compartido: usa un Lease de Kubernetes, lo renueva cada tercio del TTL y permite reintentar una solicitud fallida. Hay un ejemplo comentado en `all.yml` para cambiar a `k8s_lease`. Detalles en [concurrencia](concurrencia.md).

### Registro: el cuaderno de visitas

`deploy_record_ops` hace dos cosas:

- `start` guarda en memoria el ID, el commit y el estado `started`.
- `finish` publica con `set_stats` solo tres datos: `request_id`, `commit` y `status` (`succeeded` o `failed`).

```yaml
# roles/deploy_record_ops/tasks/finish.yml
- name: Publicar resultado del despliegue
  ansible.builtin.set_stats:
    data:
      golden_path:
        request_id: "{{ deploy_record_ops_request_id }}"
        commit: "{{ (__gp_record | default({})).commit | default('') }}"
        status: "{{ deploy_record_ops_status }}"
```

> **Pendiente:** el registro central de eventos, inmutable y compatible con S3, está decidido pero no implementado. Hoy `set_stats` no guarda nada de forma persistente: el resultado vive en el job de AAP.

### Firma: el sello de lacre

Hay dos firmas distintas. No hay que confundirlas.

| Qué se firma | Estado | Dónde |
| --- | --- | --- |
| Artefacto de una app (Linux) | Implementado: `cosign verify --key` antes de descargar con `oras pull`. La referencia debe ser `oci://...@sha256:<64 hex>`. | `roles/artifact_ops/tasks/fetch.yml` |
| Imagen del EE | **Pendiente:** está decidido verificarla con `cosign` por digest antes de ejecutar, pero la verificación no está implementada. | `docs/ansible/golden-path-v2/index.md` |

Lo que sí existe para el EE: se construye desde `execution-environments/platform/execution-environment.yml` (imagen base, colecciones `ansible.posix`, `community.general` y `kubernetes.core`, y Helm 3). El container group y `ansible-navigator.yml` la referencian por digest `sha256`, que no cambia. Los digests del repositorio son de ejemplo (`sha256:000...`): hay que sustituirlos por el digest verificado antes de usarlos.

## 6. Diferencias entre v1 y v2

| Tema | v1 (`ansible-platform/`) | v2 (`ansible-platform-v2/`) |
| --- | --- | --- |
| Alcance | Despliegue en Kubernetes. | Cuatro familias: k8s, linux, api, database. |
| Entrada | Playbook `deploy-k8s.yml`. | Un solo playbook y un dispatcher. |
| Job template | Uno por ambiente, con survey de un solo campo (`deploy_k8s_app_name`). | Un solo JT con seis campos cerrados. |
| Configuración del proyecto | Archivos en `vars/deploy-k8s/` del propio repositorio de plataforma. | `.deploy/` en el repositorio del proyecto, en un commit exacto. |
| Lock | `lease` o `shared_volume`. Si está ocupado, falla sin esperar. | `k8s_lease` o `file_lease`. Espera hasta 300 s. |
| Registro | `deploy_record` con ConfigMap o volumen. | `deploy_record_ops` con `set_stats`. El registro central está pendiente. |
| Credenciales | Incluye los roles `secrets_ops` y `strategy_secrets_lifecycle`. | Tipos de credencial personalizados de AAP: `ANSIBLE_SECRET_*` y `gp_credentials`. |
| Ambientes | `dev` y los que se agreguen. | Solo `dev`. `staging` y `prod` están pendientes. |

La v1 sigue disponible en el tag `golden-path-v1.0.0`. Ver el [archivo de versiones](../v1/README.md).

## 7. Glosario

| Término | Significado |
| --- | --- |
| AAP | Ansible Automation Platform: el servidor que lanza y controla los jobs. |
| Adaptador | Rol que traduce la configuración de una tecnología (por ejemplo WebLogic) en operaciones. |
| Container group | Grupo de AAP que lanza cada job en un pod nuevo. |
| Dispatcher | El rol `strategy_gp_dispatcher`: la ventanilla que coordina todo. |
| EE | Execution Environment: imagen de contenedor donde corre Ansible. |
| Familia | Tipo de destino: `k8s`, `linux`, `api` o `database`. |
| IDP | Plataforma de desarrolladores que pide el despliegue. |
| Job | Una ejecución concreta de un job template. |
| Job template | Plantilla de AAP que define playbook, EE, inventario y survey. |
| Lease | Reserva con dueño y vencimiento, usada como lock. |
| Lock | Candado que evita dos despliegues a la vez sobre lo mismo. |
| Rescue | Bloque de Ansible que se ejecuta si el bloque principal falla. |
| Rollback | Volver a la versión anterior. |
| SHA | Identificador de 40 caracteres de un commit de Git. |
| Survey | Preguntas fijas que AAP muestra al lanzar un job. |
| TTL | Tiempo de vida: pasado ese tiempo, un lease vence. |

## 8. Preguntas frecuentes

**¿Puedo desplegar una rama?** No. `gp_ref` debe ser un SHA de 40 caracteres o `refs/tags/<tag>`. Una rama cambia con el tiempo y el despliegue dejaría de ser repetible.

**¿Puedo desplegar en `staging` o `prod`?** Todavía no. La v2 solo tiene el inventario `dev`. El esquema ya prepara la regla para `prod`: solo SHA completo.

**¿Qué pasa si lanzo dos veces la misma solicitud?** Depende del backend. Con `k8s_lease`, si la primera sigue en curso falla con `duplicate_running`, y si ya terminó bien se omite con `duplicate_succeeded`. Con `file_lease`, cualquier repetición del mismo ID se rechaza.

**¿Dónde veo el resultado?** En el job de AAP, con `request_id`, `commit` y `status`. Un historial central persistente está pendiente.

**¿Los secretos aparecen en el log?** Las tareas que los usan llevan `no_log: true` y los archivos `.deploy/` solo guardan referencias.

**¿Cómo agrego un proyecto nuevo?** El equipo de plataforma lo agrega en `gp_platform.projects` y sus destinos en `gp_platform.targets`. El equipo de la app crea su carpeta `.deploy/`. Ver los [ejemplos completos](ejemplos/index.md).

**¿Dónde está el detalle técnico?** En el [diseño v2](index.md), el [contrato de despliegue](contrato-deployment.md), el [catálogo de adaptadores](adaptadores/index.md) y la página de [concurrencia](concurrencia.md).
