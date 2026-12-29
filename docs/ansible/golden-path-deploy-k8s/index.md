# Golden path de despliegue con Ansible

Tres capas de código dentro de un plano de ejecución: cómo se arman las capas, cómo corren en el Execution Environment, cómo viaja cada variable desde el JSON y cómo `deploy_k8s` aplica manifiestos de Kubernetes con una sola estrategia.

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../../ansible/golden-path-deploy-k8s/index.md) · [Credenciales y secretos](../estrategia-credenciales-secretos/index.md) · Versión HTML: [index.html](index.html)

> Sustituye los nombres, URL y checksums de ejemplo por los del entorno destino. Proporciona las credenciales mediante el entorno o una credencial de AAP.

## Qué es el golden path

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm.

Usa este camino repetible para desplegar manifiestos: el orquestador (Job Template de AAP/AWX o pipeline de CI) lanza el playbook dentro de un Execution Environment, y el playbook delgado llama a un único rol estratégico, publicado como `deploy_k8s`. Ese rol coordina los roles atómicos `file_ops`, `archive_ops`, `lock_ops` y `k8s_ops` y el rol de registro del despliegue `deploy_record` para gestionar artefactos, operaciones y registro. Las credenciales se resuelven y se inyectan fuera del rol estratégico.

## Arquitectura: tres planos desacoplados

```mermaid
flowchart LR
  I["Plano de Inyección: Orquestador, AAP o CI/CD"] -->|"credenciales resueltas y referencias"| D["Plano de Despliegue: deploy_k8s"]
  L["Plano de Ciclo de Vida: estrategia separada"] -->|"mantiene credenciales en el gestor de secretos"| I
  D -->|"manifiestos por API"| K["Kubernetes"]
  R["Secretos de aplicación: agente, inyector o driver CSI del gestor de secretos"] --> K
```

1. **Plano de Despliegue:** `deploy_k8s` usa credenciales ya resueltas, con 0 % de acceso a gestores de secretos y 0 % de ciclo de vida de secretos. El contrato universal es `<rol>_credentials`, un mapa nombrado, y `credential_ref` para seleccionar una entrada. Falla rápido si falta la credencial, es inválida o el destino la rechaza.
2. **Plano de Inyección:** Un orquestador, AAP con credenciales externas o CI/CD resuelve e inyecta los valores. En Ansible Core puro, el archivo de variables del borde puede usar `lookup('secret', ...)` contra un proveedor central de credenciales, un gestor de secretos compatible con KV v2 o variables de entorno.
3. **Plano de Ciclo de Vida de Secretos:** una estrategia separada usa `secrets_ops` para escritura, rotación y vencimientos, y `k8s_ops` con `token_check` y `token_renew` cuando corresponda. Para secretos de aplicación en runtime, usa el agente del gestor de secretos en VMs y su inyector o el driver CSI en Kubernetes. External Secrets Operator se contempla solo para escenarios Kubernetes con varios gestores.

El mismo contrato de mapa nombrado y referencias aplica a otros Golden Paths, como los de servidores tradicionales y bases de datos.

<a id="capas"></a>
## Las capas, de abajo hacia arriba

**Cadena de ejecución del golden path**

```mermaid
flowchart LR
  A["Orquestador: Job Template de AAP/AWX o pipeline de CI"] -->|"lanza dentro de"| X["Execution Environment (imagen por digest)"]
  X --> B["playbook deploy-k8s.yml"] --> C["rol estratégico deploy_k8s"] --> D["adaptador OpenShift"] --> E["roles atómicos"] --> F["API del clúster"]
  G["extra_vars y archivo del entorno"] -->|"variables"| C
  G -->|"variables para cada operación"| E
```

El estándar tiene tres capas de código. Los roles atómicos hacen una sola cosa; el rol estratégico los encadena con preflight, `block`, `rescue` y `always`; el playbook delgado solo llama al rol estratégico. El estándar nombra los roles estratégicos `strategy_*` y los atómicos `*_ops`. Esta guía describe los roles publicados por su responsabilidad: `deploy_k8s` es el rol estratégico que orquesta el despliegue y `deploy_record` registra el inicio y el cierre del despliegue. Las tres capas se ejecutan siempre dentro de un Execution Environment (EE). El EE no es una cuarta capa: es el plano de ejecución, que define dónde y con qué herramientas corre el código (no las variables). El orquestador lanza la ejecución, recibe el JSON, aporta inventario y credenciales y selecciona la imagen del EE. Consulta [Plano de ejecución: Execution Environment](#plano-ejecucion).

**Tres capas de código dentro del plano de ejecución**

```mermaid
flowchart TD
  O["Orquestador: Job Template de AAP/AWX o pipeline de CI<br/>POST …/job_templates/#lt;id#gt;/launch/ con el JSON de extra_vars<br/>Aporta playbook, inventario, credenciales y la imagen del Execution Environment"] -->|"lanza dentro de"| EE
  subgraph EE["Plano de ejecución: Execution Environment (imagen de contenedor por digest)<br/>ansible-core, ansible-runner, kubernetes.core, kubectl / helm<br/>biblioteca Python kubernetes, colecciones de autenticación<br/>Aporta herramientas y colecciones, no variables"]
    D["3. Playbook delgado deploy-k8s.yml<br/>hosts: k8s_deploy_targets<br/>roles: deploy_k8s"] -->|"llama a"| E["2. Rol estratégico (convención strategy_*)<br/>publicado como deploy_k8s<br/>1. Preflight; 7. valida y clasifica por kind y namespace<br/>block / rescue / always, rollout_restart"]
    E -->|"llama a"| F["1. Roles atómicos (convención *_ops)"]
  E -->|"llama a"| J
  end
  G["Credenciales resueltas e inyectadas externamente"] --> E
  F --> H["file_ops: 4. download / download_auth según deploy_k8s_artifact_credential_ref; 15. delete"]
  F --> I["archive_ops: 5. extract"]
  J["Registro del despliegue, rol publicado deploy_record<br/>3. start / 15. finish: abre y cierra el registro"]
  F --> K["k8s_ops: 6. render_manifests (opc.), 7. classify, 8. connect, 9. dry-run server-side, 10. info, 11. apply,<br/>12. rollout_restart, 13. rollout_status, 14. rollback / apply<br/>Opera el clúster por API"]
```

<a id="plano-ejecucion"></a>
## Plano de ejecución: Execution Environment

El Execution Environment (EE) es una imagen de contenedor que trae `ansible-core`, `ansible-runner`, las colecciones, las bibliotecas Python y los binarios que necesita el Golden Path. Responde a dónde y con qué se ejecuta el código; no es una capa de código. Los roles nunca saben en qué imagen corren: el mismo código corre igual con `ansible-navigator` en el nodo de control, en un pipeline de CI y en AAP/AWX.

Toda ejecución del estándar pasa por un EE: `ansible-navigator run` en el nodo de control o en el pipeline de CI, y el Job Template en AAP/AWX. `ansible-playbook` solo se invoca dentro del contenedor del EE, nunca instalado en el host.

**Ciclo de vida de la imagen y consumo por digest**

```mermaid
flowchart LR
  subgraph CI["Pipeline de CI"]
    Y["execution-environment.yml (version: 3)"] --> B["ansible-builder build"] --> S["SBOM y firma de artefactos"] --> P["Publicación en el registro OCI privado"]
  end
  P -->|"digest sha256"| N["ansible-navigator.yml: execution-environment.image"]
  P -->|"digest sha256"| A["AAP/AWX: Execution Environment del Job Template"]
  N --> R["Ejecución en el contenedor: las 3 capas de código"]
  A --> R
```

<a id="ee-nodo-control"></a>
### Mínimo del nodo de control

El nodo de control solo necesita lo imprescindible para lanzar el contenedor:

- Un motor de contenedores: Podman (preferido, sin demonio y con ejecución sin privilegios) o Docker.
- Python 3.10 o superior.
- `ansible-navigator` fijado en la versión exacta 26.11.1, instalado en un entorno virtual dedicado.
- Acceso al registro OCI privado, con la sesión del motor iniciada fuera del repositorio (`podman login registry.example.com`).

```bash
python3 -m venv "${HOME}/.venvs/navigator"
"${HOME}/.venvs/navigator/bin/python" -m pip install "ansible-navigator==26.11.1"
"${HOME}/.venvs/navigator/bin/ansible-navigator" --version
```

No instales `ansible-core` en el host: `ansible-core`, las colecciones y las herramientas viven dentro de la imagen. Las conexiones SSH hacia hosts gestionados salen desde el contenedor, no desde el host. `ansible-builder` no se instala en el nodo de control: corre en el pipeline de CI.

<a id="ee-imagen"></a>
### La imagen

Construye la imagen en el pipeline de CI con `ansible-builder` 3.x y el esquema `version: 3`. `ansible-builder` 3.x exige imágenes base basadas en RPM (`dnf`); las imágenes Debian, Ubuntu y Alpine no están soportadas. `ansible-builder` 3.2 requiere Python 3.11 o superior en el runner del pipeline.

Fija todo, sin `latest` ni rangos abiertos:

| Componente | Versión fijada | Dónde se fija |
| --- | --- | --- |
| Imagen base | `registry.example.com/base/ubi9@sha256:...` | `images.base_image.name`, siempre por digest. |
| `ansible-builder` | 3.2.0 | Pipeline de CI. |
| `ansible-navigator` | 26.11.1 | Nodo de control. |
| `ansible-core` | 2.22.1 | `dependencies.ansible_core.package_pip`. |
| `ansible-runner` | 2.4.3 | `dependencies.ansible_runner.package_pip`. |
| Intérprete Python de la imagen | `python3.14` (AppStream de UBI 9) | `dependencies.python_interpreter`. |
| `kubernetes.core`, `community.okd`, `ansible.posix` | Versión exacta de cada colección | `dependencies.galaxy.collections`. |
| Biblioteca Python `kubernetes` y dependencias | Versión exacta | `dependencies.python`. |
| `helm` y `kubectl` | Versión exacta con checksum SHA-256 verificado | `additional_build_steps.append_final`. |

Incluye además los plugins o colecciones de autenticación que exija el sabor de clúster; para OpenShift, `community.okd` 6.0.0, la colección comunitaria pública de la que se construye la colección downstream `redhat.openshift`. Antes de subir una versión, confirma que cada colección soporta el `ansible-core` fijado.

`ansible-core` 2.22.1 exige Python 3.13 o superior (metadatos en PyPI). La base UBI 9 publica en AppStream `python3.11`, `python3.12` y `python3.14`, pero no `python3.13`; por eso la imagen instala `python3.14`, que `ansible-core` 2.22.1 declara compatible. `ansible-runner` 2.4.3 declara `>=3.9` y sus clasificadores llegan a 3.12: ejecuta las pruebas de la imagen antes de publicarla. Si cambias la base o la versión de `ansible-core`, verifica de nuevo la pareja intérprete y `ansible-core`.

Las colecciones fijadas declaran un mínimo de `ansible-core` 2.16 (`kubernetes.core` 6.6.0, `community.okd` 6.0.0 y `ansible.posix` 2.2.2), que 2.22.1 cumple; `community.okd` 6.0.0 exige además `kubernetes.core` 6.0.0 o superior. Ese mínimo no prueba que su CI cubra 2.22: valida el conjunto con las pruebas de la imagen.

```yaml
---
# execution-environment.yml
version: 3
images:
  base_image:
    name: registry.example.com/base/ubi9@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
options:
  package_manager_path: /usr/bin/dnf
dependencies:
  python_interpreter:
    package_system: python3.14
    python_path: /usr/bin/python3.14
  ansible_core:
    package_pip: ansible-core==2.22.1
  ansible_runner:
    package_pip: ansible-runner==2.4.3
  galaxy:
    collections:
      - name: kubernetes.core
        version: 6.6.0
      - name: community.okd
        version: 6.0.0
      - name: ansible.posix
        version: 2.2.2
  python:
    - kubernetes==37.0.3
    - PyYAML==6.0.3
    - jsonpatch==1.33
  system:
    - openssh-clients [platform:rpm]
    - tar [platform:rpm]
    - gzip [platform:rpm]
additional_build_steps:
  append_final:
    - RUN set -eux; curl -fsSL -o /tmp/helm.tar.gz https://get.helm.sh/helm-v3.22.2-linux-amd64.tar.gz; echo "ceb5ab7ba9f8e973a79c23fe68b5932dbf4f943cb2de0679aaf54e68794a9ffd  /tmp/helm.tar.gz" | sha256sum -c -; tar -xzf /tmp/helm.tar.gz -C /tmp; install -m 0755 /tmp/linux-amd64/helm /usr/local/bin/helm; rm -rf /tmp/helm.tar.gz /tmp/linux-amd64; helm version --short
    - RUN set -eux; curl -fsSL -o /tmp/kubectl https://dl.k8s.io/release/v1.38.0/bin/linux/amd64/kubectl; echo "1926169e7cc6b4db41157ea544fb523ef2bf610602d2685839e5628fea9c6cdd  /tmp/kubectl" | sha256sum -c -; install -m 0755 /tmp/kubectl /usr/local/bin/kubectl; rm -f /tmp/kubectl; kubectl version --client
```

Usa el checksum que publica cada proyecto para la versión y la arquitectura elegidas, y sustituye el digest de la imagen base por el de tu registro. Con una imagen base mínima, que trae `microdnf` en lugar de `dnf`, ajusta `options.package_manager_path`. El detalle del binario Helm está en [Binario Helm v3 en el Execution Environment](#helm-ee).

Construye, genera el SBOM, firma y verifica en el pipeline de CI. Los ejemplos usan Syft y Cosign como herramientas de referencia:

```bash
python3 -m pip install "ansible-builder==3.2.0"

ansible-builder build \
  --file execution-environment.yml \
  --context ./context \
  --container-runtime podman \
  --tag registry.example.com/ee/golden-path-k8s:1.0.0 \
  --verbosity 2

podman push --digestfile ee.digest registry.example.com/ee/golden-path-k8s:1.0.0
EE_REF="registry.example.com/ee/golden-path-k8s@$(cat ee.digest)"

# SBOM de la imagen publicada.
syft "${EE_REF}" --output spdx-json=ee-sbom.spdx.json

# Firma de la imagen y atestación del SBOM.
cosign sign --yes "${EE_REF}"
cosign attest --yes --type spdxjson --predicate ee-sbom.spdx.json "${EE_REF}"

# Verificación antes de promover el digest.
cosign verify \
  --certificate-identity "<identidad-del-pipeline>" \
  --certificate-oidc-issuer "<emisor-oidc>" \
  "${EE_REF}"
cosign verify-attestation --type spdxjson \
  --certificate-identity "<identidad-del-pipeline>" \
  --certificate-oidc-issuer "<emisor-oidc>" \
  "${EE_REF}"
```

El tag (`1.0.0`) es solo un nombre legible; la identidad de la imagen es el digest. Publica el digest como salida del pipeline y consúmelo siempre así, nunca por tag. Para actualizar la base, una colección o una herramienta, construye una versión nueva con un digest nuevo y promuévela; no reescribas un tag existente. Comprueba la imagen publicada antes de promoverla:

```bash
podman run --rm "${EE_REF}" ansible --version
podman run --rm "${EE_REF}" ansible-galaxy collection list
podman run --rm "${EE_REF}" ansible-doc kubernetes.core.k8s
```

<a id="ee-configuracion"></a>
### En el repositorio: `ansible.cfg` y `ansible-navigator.yml`

La configuración viaja con el repositorio y nunca vive en `/etc/ansible` ni en `~/.ansible.cfg` del host: el mismo repositorio se ejecuta igual en cualquier nodo de control, en CI y en AAP. Cada archivo cubre un ámbito:

| Archivo | Ámbito |
| --- | --- |
| `ansible.cfg` | Comportamiento de Ansible dentro del contenedor: rutas, `forks`, `pipelining`, timeouts y `host_key_checking`. |
| `ansible-navigator.yml` | Cómo se lanza el contenedor: imagen por digest, política de descarga, motor, variables de entorno que se pasan y montajes. |

Contenido de `ansible.cfg`:

```ini
# ansible.cfg
[defaults]
roles_path = ./roles
lookup_plugins = ./plugins/lookup
library = ./plugins/modules
callbacks_enabled = ansible.posix.profile_tasks
gathering = explicit
forks = 10
strategy = linear
timeout = 20
host_key_checking = True
interpreter_python = auto_silent
retry_files_enabled = False
display_args_to_stdout = False

[privilege_escalation]
become = False

[ssh_connection]
pipelining = True
retries = 3
ssh_args = -o ControlMaster=auto -o ControlPersist=60s -o StrictHostKeyChecking=yes -o BatchMode=yes
```

- `lookup_plugins` carga el adaptador `secret` y `library` el módulo `deploy_lock`, con el que `lock_ops` opera el lease del despliegue; las rutas relativas se resuelven desde el directorio del proyecto, que `ansible-navigator` monta en el contenedor.
- `callbacks_enabled = ansible.posix.profile_tasks` muestra el tiempo por tarea; la colección `ansible.posix` va en la imagen.
- `gathering = explicit` recoge facts solo cuando un rol los pide.
- `forks`, `timeout`, `pipelining` y `host_key_checking` se declaran de forma explícita aunque el Golden Path de Kubernetes use un solo host; consulta [Escala](#ee-escala).
- `display_args_to_stdout = False` evita mostrar los argumentos de las tareas, que pueden llevar datos sensibles.

Contenido de `ansible-navigator.yml`:

```yaml
---
# ansible-navigator.yml
ansible-navigator:
  mode: stdout
  ansible:
    config:
      path: ./ansible.cfg
  execution-environment:
    enabled: true
    container-engine: podman
    image: registry.example.com/ee/golden-path-k8s@sha256:a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90
    pull:
      policy: missing
    environment-variables:
      pass:
        - ANSIBLE_SECRET_BACKEND
        - ANSIBLE_SECRET_FIELD
        # Gestor compatible con KV v2.
        - ANSIBLE_SECRET_KV_ADDR
        - ANSIBLE_SECRET_KV_TOKEN
        - ANSIBLE_SECRET_KV_NAMESPACE
        - ANSIBLE_SECRET_KV_MOUNT
        - ANSIBLE_SECRET_KV_CA_CERT
        - ANSIBLE_SECRET_KV_VERIFY_SSL
        - ANSIBLE_SECRET_KV_TIMEOUT
        # Proveedor central de credenciales.
        - ANSIBLE_SECRET_CENTRAL_URL
        - ANSIBLE_SECRET_CENTRAL_APP_ID
        - ANSIBLE_SECRET_CENTRAL_CA_CERT
        - ANSIBLE_SECRET_CENTRAL_VERIFY_SSL
        - ANSIBLE_SECRET_CENTRAL_CLIENT_CERT
        - ANSIBLE_SECRET_CENTRAL_CLIENT_KEY
        - ANSIBLE_SECRET_CENTRAL_REASON
        - ANSIBLE_SECRET_CENTRAL_TIMEOUT
        # Si el backend env lee otras variables, agrégalas aquí por su nombre.
        - https_proxy
        - no_proxy
      set:
        SSL_CERT_FILE: /etc/pki/ca-trust/corporate-ca.pem
    volume-mounts:
      - src: /etc/pki/ca-trust/source/anchors/corporate-ca.pem
        dest: /etc/pki/ca-trust/corporate-ca.pem
        options: ro
      - src: /run/secrets/golden-path/client.crt
        dest: /run/secrets/client.crt
        options: ro
      - src: /run/secrets/golden-path/client.key
        dest: /run/secrets/client.key
        options: ro
  logging:
    level: warning
    append: true
    file: ./logs/ansible-navigator.log
  playbook-artifact:
    enable: false
```

- `execution-environment.image` referencia la imagen por digest; sin tag, para que el contenido sea inmutable.
- `execution-environment.pull.policy` admite `always`, `missing`, `never` y `tag`. Con una imagen por digest, usa `missing`: el contenido de un digest no cambia, así que solo se descarga la primera vez. Reserva `always` y `tag` para imágenes referenciadas por tag, y `never` para nodos sin acceso al registro con la imagen ya cargada.
- `execution-environment.container-engine` fija `podman` o `docker` en lugar de depender de la detección automática.
- `execution-environment.environment-variables.pass` copia desde el host solo las variables nombradas: las `ANSIBLE_SECRET_*` del lookup (la conexión KV v2, `ANSIBLE_SECRET_KV_ADDR`, `ANSIBLE_SECRET_KV_TOKEN` y `ANSIBLE_SECRET_KV_NAMESPACE`, y las del proveedor central, `ANSIBLE_SECRET_CENTRAL_*`) y las de proxy. Quita de la lista las del backend que no uses. `set` define valores no secretos, como `SSL_CERT_FILE`. Los valores secretos, como el de `ANSIBLE_SECRET_KV_TOKEN`, viajan solo por el entorno del host o del pipeline: nunca van en este archivo.
- `execution-environment.volume-mounts` monta en solo lectura la CA corporativa y, si el backend exige mTLS, el certificado y la clave de cliente. En hosts con SELinux, añade a `options` la etiqueta `z` o `Z` según la política del nodo. `ansible-navigator` rechaza un montaje cuyo `src` no existe: elimina las entradas de certificado y clave si el backend no usa mTLS.
- `mode: stdout` imprime la salida como `ansible-playbook`, apta para terminal y CI.
- `ansible.config.path` apunta al `ansible.cfg` del repositorio.
- `playbook-artifact.enable: false` evita guardar en disco un artefacto con el detalle de cada ejecución.

Las rutas de origen (`src`) de los montajes pertenecen al nodo de control y las inyecta el entorno; en CI, el pipeline las crea desde su gestor de secretos y las elimina al terminar.

<a id="ee-escala"></a>
### Escala: forks, strategy y serial

- **`forks`:** declara siempre su valor en `ansible.cfg`. Cada fork es un proceso del contenedor con su propia memoria; dimensiona `forks` según los hosts por oleada y los recursos del contenedor, no según el total de la flota. En AAP, el campo Forks del Job Template prevalece sobre `ansible.cfg`: usa el mismo valor.
- **`strategy`:** `linear` es el valor por defecto y el de este estándar. Usa `free` solo con una justificación documentada junto al play: tareas independientes entre hosts, sin dependencia de orden ni de oleadas.
- **`serial`:** en flotas grandes, aplica el cambio por oleadas crecientes y corta con `max_fail_percentage`.

```yaml
- name: Aplicar el cambio por oleadas
  hosts: linux_servers
  gather_facts: false
  serial:
    - 1
    - "10%"
    - "25%"
    - "100%"
  max_fail_percentage: 10
  roles:
    - <rol_estrategico>
```

La primera oleada, de un solo host, actúa como canario. Si en una oleada falla más del porcentaje indicado, el play se detiene antes de tocar los hosts restantes. Sustituye `<rol_estrategico>` por el rol estratégico del Golden Path.

**Golden Path de Kubernetes.** `playbooks/deploy-k8s.yml` usa `hosts: k8s_deploy_targets`, un grupo con un solo host lógico por ambiente que se ejecuta en local dentro del Execution Environment: hay un solo host, así que `forks`, `strategy` y `serial` no aportan paralelismo dentro del job. La escala se obtiene lanzando varios jobs: despliegues de aplicaciones distintas corren en paralelo, limitados por la capacidad del orquestador, y `lock_ops.acquire` rechaza un segundo despliegue concurrente de la misma aplicación con «Hay otro despliegue en curso», sin esperar ni encolar. Cada job corre en un contenedor de Execution Environment efímero: un lock en el sistema de archivos del contenedor, por ejemplo en `/tmp`, desaparece con él y no lo ve ningún otro job, así que no excluye nada. Por eso el lock es un lease con dueño, tiempo de vida que se renueva mientras el job corre y adquisición atómica, guardado en un almacén compartido y persistente: por defecto un `Lease` de `coordination.k8s.io/v1` en el clúster destino o, como alternativa, un volumen compartido y persistente. El preflight rechaza un backend que no lo sea. Consulta [Lock del despliegue](#lock-despliegue). El registro del despliegue (fact y log) también va a un destino persistente fuera del contenedor: consulta [Qué escribe deploy_record](#deploy-record-archivos).

**Golden Paths sobre flotas de servidores.** Un play que opera sobre un grupo de hosts por SSH declara `forks` dimensionado, `strategy: linear`, `serial` por oleadas y `max_fail_percentage`. Limita con `throttle` las tareas que tocan un recurso compartido. La clave SSH y `known_hosts` llegan al contenedor por montaje de solo lectura o por la credencial de máquina de AAP.

<a id="ee-comandos"></a>
### Comandos de ejecución

La imagen, el motor y las variables salen de `ansible-navigator.yml`; no uses `--eei` cuando la imagen ya está fijada por digest en ese archivo. Ejecuta los comandos desde `ansible-platform`. `ansible-navigator` pasa a `ansible-playbook` los parámetros que no reconoce, como `--extra-vars`, `--check` y `--diff`.

```bash
# Sin render: el paquete trae manifiestos finales.
ansible-navigator run playbooks/deploy-k8s.yml \
  -i inventories/dev/hosts.yml \
  --extra-vars @vars/deploy-k8s/dev.yml

# Con render Helm: el paquete trae los valores del entorno.
ansible-navigator run playbooks/deploy-k8s.yml \
  -i inventories/prod/hosts.yml \
  --extra-vars @examples/deploy-k8s-render/vars/11-completo.yml

# Simulación con check mode y diff (no aplica con el render activado).
ansible-navigator run playbooks/deploy-k8s.yml \
  -i inventories/dev/hosts.yml \
  --extra-vars @vars/deploy-k8s/dev.yml \
  --check --diff

# Plano de ciclo de vida de secretos: pasa las credenciales de administración solo en esta ejecución.
ansible-navigator run playbooks/secrets-lifecycle.yml \
  -i inventories/dev/hosts.yml \
  --extra-vars @vars/secrets-lifecycle/example-multivault.yml \
  --penv SECRETS_ADMIN_USERNAME \
  --penv SECRETS_ADMIN_PASSWORD
```

Los nombres `SECRETS_ADMIN_USERNAME` y `SECRETS_ADMIN_PASSWORD` son los que nombran `username_env` y `password_env` en el archivo de variables.

En AAP/AWX, el Job Template ejecuta dentro de su contenedor el equivalente de `ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml`. Cada opción de `ansible-navigator` tiene su par en el Job Template:

| `ansible-navigator` | AAP/AWX |
| --- | --- |
| `execution-environment.image` (digest) | Execution Environment registrado con la misma imagen por digest, asignado al Job Template. |
| `execution-environment.pull.policy: missing` | Opción de descarga del Execution Environment: descargar solo si la imagen no está presente. |
| `playbooks/deploy-k8s.yml` | Playbook del Job Template, tomado del proyecto. |
| `-i inventories/dev/hosts.yml` | Inventario del Job Template. |
| `--extra-vars @vars/deploy-k8s/dev.yml` | Extra variables o Survey del Job Template. |
| `environment-variables.pass` y `volume-mounts` | Credenciales del Job Template con inyectores de entorno y de archivo. |
| `ansible.config.path` | El `ansible.cfg` del proyecto; el campo Forks del Job Template fija `forks`. |

Lanza el Job Template desde la API como se describe en [El JSON del Job Template](#json).

<a id="ee-reversibilidad"></a>
### Reversibilidad: de `ansible-navigator` a AAP sin reconstruir

La misma imagen, por el mismo digest, corre en AAP/AWX sin reconstruirla:

1. Registra la imagen como Execution Environment en AAP/AWX con la referencia `registry.example.com/ee/golden-path-k8s@sha256:...` y una credencial de tipo registro de contenedores para descargarla.
2. Asigna ese Execution Environment al Job Template.
3. Mueve a las credenciales del Job Template las variables y los montajes que `ansible-navigator.yml` pasaba desde el host.
4. Configura en el Job Template el mismo inventario, las mismas credenciales, las mismas variables de entorno, los mismos montajes y CA, y la misma red que usa `ansible-navigator`.

Pasar de `ansible-navigator` local a AAP no exige reconstruir la imagen ni modificar roles, estrategias ni playbooks: lo único que cambia es quién lanza el contenedor y de dónde salen el inventario, las credenciales y las extra_vars. La paridad con AAP/AWX exige además el paso 4: sin ese mismo inventario, credenciales, entorno, montajes, CA y red, la misma imagen puede comportarse distinto. La vuelta de AAP a `ansible-navigator` es simétrica: el digest del Execution Environment del Job Template va en `execution-environment.image`.

<a id="api-vs-oc"></a>
## Aplicación por API

### Por qué el módulo por API y no oc

Dentro de Ansible, aplica con `kubernetes.core.k8s` y usa `community.okd` para Route y autenticación; nunca ejecutes `oc` con `command` o `shell`.

- Obtén idempotencia: `changed` indica `true` o `false`.
- Usa check mode y diff con `--check --diff` (con el renderizado Helm activado no aplica: consulta [Limitaciones del render](#render-limitaciones)).
- Aprovecha los datos de retorno estructurados en JSON que `k8s_ops.info` y el `rescue` usan para guardar el estado y revertir.
- Espera con `wait` y `wait_condition` de forma nativa.
- Pasa las credenciales como parámetros del módulo con `no_log`, nunca en una línea de comando.
- Evita depender de que la versión del binario `oc` coincida con la del clúster.
- Cumple la regla de ansible-lint que marca `command` y `shell` cuando existe un módulo; usa la colección recomendada para AAP.

Usa `oc` para diagnóstico, `oc diff`, `oc rollout status` y scripts de CI sin Ansible. Es el mismo manifiesto; solo cambia el cliente. Consulta [Qué manifiesto aplicar](../../openshift/buenas-practicas-despliegue-oc-api/index.md#manifiestos).

### Cómo llega la ejecución a la API

El orquestador lanza la ejecución: la herramienta de release llama a la API de AAP y lanza el Job Template, o el pipeline de CI ejecuta `ansible-navigator run`. En ambos casos se inicia un contenedor desde la misma imagen del Execution Environment, referenciada por digest, donde `ansible-playbook` corre con conexión local. `k8s_ops.apply` usa `kubernetes.core.k8s` y la librería Python `kubernetes` de la imagen para llegar con el token a la API de OpenShift por HTTPS en el puerto 6443. `oc` nunca se ejecuta en este flujo; la imagen puede traerlo solo para diagnóstico. Consulta la [cadena de ejecución del golden path](#capas) y el [plano de ejecución](#plano-ejecucion).

Asegura estos requisitos:

- Red desde el contenedor del Execution Environment (nodo de ejecución de AAP o nodo de control) hasta la API del clúster.
- Confianza en la CA del clúster.
- Token de una ServiceAccount con mínimo privilegio, solo en el namespace de destino.

## Inventario y prerrequisitos

Usa el Execution Environment del estándar, con `ansible-core`, las colecciones y los binarios fijados (consulta [Plano de ejecución](#plano-ejecucion)), acceso HTTPS con CA confiable y credenciales de mínimo privilegio. Cada inventario por ambiente define un host lógico con conexión local. La API y el namespace se proporcionan en las variables, sin SSH a los nodos. Conserva solo referencias a credenciales. La [plantilla de inventario](inventario-plantilla.xlsx) incluye hojas de servidores y destinos Kubernetes; verifica el proceso de generación antes de usarla.

<a id="json"></a>
## El JSON del Job Template

La herramienta de release llama a `POST /api/controller/v2/job_templates/<id>/launch/` y envía este JSON como `extra_vars`. Son las mismas variables, con los mismos nombres, que recibe el playbook y que se le pasan a `deploy_k8s`.

### Atributos

**Atributos**

| Atributo | Obligatorio | Para qué sirve |
| --- | --- | --- |
| `deploy_k8s_app_name` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_namespace` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_environment` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_stack` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_strategy` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_artifact_url` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_artifact_sha256` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_manifest_kinds` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_render_manifests` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_restart_after_config` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_restart_targets` | No | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_work_dir` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_wait_timeout` | Sí | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_download_timeout` | No | Consulta Variables de entrada: dónde se llenan. |
| `deploy_k8s_cluster` | Sí | Claves: name, flavor, api_url, auth; opcional ca_path; credential_ref según auth. |
| `deploy_k8s_connectivity_timeout` | Sí | Tiempo de conectividad en segundos. |
| `deploy_k8s_credentials` | Sí | Credenciales resueltas externamente para clúster y repositorio. |
| `deploy_k8s_lock` | Sí | Claves: backend (lease o shared_volume), name, namespace, lease_duration_seconds, holder y dir (solo shared_volume). |
| `deploy_k8s_artifact_credential_ref` | No | Nombre de credencial basic o bearer para el repositorio. |
| `deploy_k8s_record` | Sí | Claves: backend (configmap o volume), namespace (configmap), facts_dir y log_dir (volume). |
| `deploy_k8s_health` | No | Claves: url, retries, delay y timeout. |

El CI publica por separado la imagen en el registro de contenedores y el `tar.gz` de manifiestos en el repositorio de artefactos. La referencia de la imagen vive en el `deployment.yml`, con el tag que fijó el CI. Ansible nunca descarga la imagen: OpenShift la baja del registro al aplicar el Deployment.

El paquete puede contener uno o varios manifiestos, en archivos separados o en un YAML multi-documento. `k8s_ops.classify` los valida y clasifica por kind; `k8s_ops.apply` los aplica.

Los ejemplos completos con `lookup` requieren que el Execution Environment tenga configurado el plugin y acceso al proveedor. Con una credencial externa de AAP que inyecta el mapa completo, omite `deploy_k8s_credentials` de las extra_vars para no sobrescribir la inyección; conserva `credential_ref: cluster` y configura el mapa inyectado con `cluster.type: bearer` y `cluster.token`.

### Ejemplo de JSON

```json
{
  "deploy_k8s_app_name": "app-demo",
  "deploy_k8s_namespace": "demo",
  "deploy_k8s_environment": "dev",
  "deploy_k8s_stack": "deploy-k8s",
  "deploy_k8s_strategy": "rolling",
  "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo.tar.gz",
  "deploy_k8s_artifact_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "deploy_k8s_manifest_kinds": [
    "Deployment"
  ],
  "deploy_k8s_render_manifests": false,
  "deploy_k8s_restart_after_config": false,
  "deploy_k8s_restart_targets": [],
  "deploy_k8s_work_dir": "/tmp",
  "deploy_k8s_wait_timeout": 600,
  "deploy_k8s_cluster": {
    "name": "demo",
    "flavor": "openshift",
    "api_url": "https://api.example.com:6443",
    "auth": "token",
    "credential_ref": "cluster"
  },
  "deploy_k8s_connectivity_timeout": 30,
  "deploy_k8s_credentials": {
    "cluster": {
      "type": "bearer",
      "token": "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
    }
  },
  "deploy_k8s_lock": {
    "backend": "lease",
    "name": "app-demo-deploy",
    "namespace": "demo",
    "lease_duration_seconds": 900,
    "holder": "job-{{ awx_job_id }}"
  },
  "deploy_k8s_record": {
    "backend": "configmap",
    "namespace": "demo"
  }
}
```

<a id="mapeo"></a>
## Cómo viaja cada variable, capa por capa

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm.


El ejemplo concreto es el despliegue de `app-demo` `1.4.2`, con `namespace: demo`. En cada capa se muestra la **clave y el valor**. La variable solo cambia de nombre al llegar al rol atómico, por ejemplo `file_ops_`, `k8s_ops_` o `deploy_record_`.

```mermaid
flowchart TD
  A["Entrada 1: vars/deploy-k8s/dev.yml o extra_vars del Job Template en AAP<br/>variables planas deploy_k8s_*<br/>deploy_k8s_cluster, deploy_k8s_credentials, deploy_k8s_connectivity_timeout, deploy_k8s_lock,<br/>deploy_k8s_record y deploy_k8s_health opcional"]
  B["Entrada 2: credenciales resueltas por el plano de inyección<br/>ANSIBLE_SECRET_* para el lookup en Ansible Core<br/>Nunca valores secretos en Git"]
  C["Entrada 3: inventario inventories/dev/hosts.yml<br/>ansible_connection: local"]
  A --> D["playbooks/deploy-k8s.yml<br/>hosts: k8s_deploy_targets"]
  B --> D
  C --> D
  D --> E["Rol deploy_k8s: traduce sus entradas"]
  E --> F["preflight → lock_ops → deploy_record"]
  F --> G["file_ops → archive_ops → k8s_ops"]
  G --> H["API del clúster: validar, aplicar y verificar rollout"]
  H --> I["Recuperación, limpieza y deploy_k8s_result"]
```


En el paso 1, `k8s_ops.connect` usa la credencial seleccionada por `deploy_k8s_cluster.credential_ref`, resuelta fuera del rol.

### Variables de entrada: dónde se llenan

En `vars/deploy-k8s/dev.yml`, pasado con `--extra-vars @vars/deploy-k8s/dev.yml`, o en AAP en las `extra_vars` del Job Template con el mismo contenido. Las excepciones de inventario y entorno se indican en la tabla.

#### Variables que tú proporcionas

| Variable | Obligatoria | Dónde se llena | Valor de ejemplo | Para qué sirve / quién la usa |
| --- | --- | --- | --- | --- |
| `deploy_k8s_app_name` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `app-demo` | Nombre de la aplicación. Lo usa deploy_record y lock_ops.acquire. |
| `deploy_k8s_namespace` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `demo` | Namespace predeterminado para manifiestos sin namespace. Lo usa k8s_ops.apply. |
| `deploy_k8s_artifact_url` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `https://artifacts.example.com/app-demo.tar.gz` | URL HTTP o HTTPS del paquete. Lo usa preflight.connectivity y file_ops.download. |
| `deploy_k8s_artifact_sha256` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `0000000000000000000000000000000000000000000000000000000000000000` | SHA-256 del paquete. Lo usa file_ops.download y deploy_record. |
| `deploy_k8s_manifest_kinds` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `[Deployment]` | Tipos declarados que deben estar presentes en el paquete. Lo usa k8s_ops.classify. |
| `deploy_k8s_restart_after_config` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `false` | Reinicia las cargas afectadas tras cambios exclusivos de configuración. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_environment` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `dev` | Nombre del entorno para el registro. Lo usa deploy_record. |
| `deploy_k8s_stack` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `deploy-k8s` | Nombre del stack para el registro del despliegue. Lo usa deploy_record. |
| `deploy_k8s_strategy` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `rolling` | Nombre de la estrategia para el registro. Lo usa deploy_record. |
| `deploy_k8s_render_manifests` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `false` | Renderizar el chart incluido antes de clasificar. Lo usa k8s_ops.render_manifests. |
| `deploy_k8s_restart_targets` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `[]` | Cargas adicionales a reiniciar tras cambios de configuración. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_restart_targets.kind` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `Deployment` | Tipo de carga. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_restart_targets.name` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `app-demo` | Nombre de la carga. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_restart_targets.namespace` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `demo` | Namespace de la carga. Lo usa k8s_ops.rollout_restart. |
| `deploy_k8s_work_dir` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/tmp` | Directorio temporal del despliegue. Patrón: ^/. Lo usa file_ops y archive_ops. |
| `deploy_k8s_wait_timeout` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `600` | Tiempo máximo en segundos de cada rollout, sumados todos los tramos de espera (un tercio de la vigencia del lease, con renovación al terminar cada tramo). Debe ser positivo. Lo usa k8s_ops.rollout_status. |
| `deploy_k8s_download_timeout` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `600` | Segundos máximos de la descarga del artefacto; al vencer, la descarga se interrumpe y falla. Debe ser positivo y menor que la vigencia del lease menos un tercio de ella. Si se omite rige ese límite menos un segundo (con 900 s de vigencia, 599 s). Lo usa file_ops.download. |
| `deploy_k8s_cluster` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | <code>deploy_k8s_cluster:<br>&nbsp;&nbsp;name: demo<br>&nbsp;&nbsp;flavor: openshift<br>&nbsp;&nbsp;api_url: https://api.example.com:6443<br>&nbsp;&nbsp;auth: token<br>&nbsp;&nbsp;credential_ref: cluster</code> | Datos de conexión y autenticación del clúster. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.name` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `demo` | Identificador del clúster de destino. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.flavor` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `openshift` | Sabor del clúster para el adaptador de conexión. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.api_url` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `https://api.example.com:6443` | URL HTTPS del API del clúster. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.auth` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `token` | Método de autenticación del clúster. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.ca_path` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/etc/pki/ca.pem` | Ruta de la CA para verificar el API. Opcional. Lo usa k8s_ops.connect y preflight.connectivity. |
| `deploy_k8s_cluster.credential_ref` | Sí | Variables o extra_vars | `cluster` | Nombre de la credencial del clúster; obligatorio para token, oauth y client_cert. Los métodos exec_* están fuera del contrato. |
| `deploy_k8s_connectivity_timeout` | Sí | Variables o extra_vars | `30` | Tiempo de conectividad en segundos. |
| `deploy_k8s_credentials` | Sí | Variables o credencial AAP | Diccionario | Credenciales resueltas fuera del rol. |
| `deploy_k8s_credentials.<nombre>.type` | Sí | Lookup o credencial AAP | `bearer` | Tipo bearer, basic o mtls. El nombre cumple `^[a-z][a-z0-9_]*$`. |
| `deploy_k8s_credentials.<nombre>.token` | Según tipo | Lookup o credencial AAP | Valor secreto | Obligatorio para bearer. |
| `deploy_k8s_credentials.<nombre>.username`, `deploy_k8s_credentials.<nombre>.password` | Según tipo | Lookup o credencial AAP | Valores protegidos | Obligatorios para basic. |
| `deploy_k8s_credentials.<nombre>.client_cert`, `deploy_k8s_credentials.<nombre>.client_key` | Según tipo | Lookup o credencial AAP | Rutas | Obligatorios para mtls. |
| `deploy_k8s_artifact_credential_ref` | No | Variables o extra_vars | `repositorio` | Referencia a una credencial basic o bearer; sin referencia la descarga es anónima. |
| `deploy_k8s_lock` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | <code>deploy_k8s_lock:<br>&nbsp;&nbsp;backend: lease<br>&nbsp;&nbsp;name: app-demo-deploy<br>&nbsp;&nbsp;namespace: demo<br>&nbsp;&nbsp;lease_duration_seconds: 900<br>&nbsp;&nbsp;holder: job-1234</code> | Backend, nombre, vigencia y dueño del lock de despliegue. Lo usan preflight.lock y lock_ops. |
| `deploy_k8s_lock.backend` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `lease` | Almacén del lock: `lease` (predeterminado y recomendado), un Lease de `coordination.k8s.io/v1` en el clúster destino, o `shared_volume`, un volumen compartido y persistente. Lo usan preflight.lock y lock_ops. |
| `deploy_k8s_lock.name` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `app-demo-deploy` | Nombre del Lease o del archivo de lock; uno por aplicación. Patrón: `^[a-z0-9]([-a-z0-9]*[a-z0-9])?$`, hasta 63 caracteres. Lo usa lock_ops. |
| `deploy_k8s_lock.namespace` | Solo con `lease` | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `demo` | Namespace del Lease; si se omite rige `deploy_k8s_namespace`. Lo usan preflight.lock y lock_ops. |
| `deploy_k8s_lock.lease_duration_seconds` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `900` | Segundos que el lease sigue vigente sin renovarse. Mínimo 30 y mayor que `deploy_k8s_wait_timeout`. El dueño lo renueva entre pasos y, en las esperas largas (rollout y salud), al terminar cada tramo de un tercio de la vigencia (mínimo 10 s); si el job muere, vence solo. Lo usan preflight.lock y lock_ops. |
| `deploy_k8s_lock.holder` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `job-1234` | Identificador del job o de la corrida, por ejemplo el id del job de AAP o del pipeline. Patrón: ^[A-Za-z0-9_.:-]{1,64}$. La corrida le añade un sufijo aleatorio de 8 caracteres, así dos corridas nunca comparten dueño. Lo usa lock_ops. |
| `deploy_k8s_lock.dir` | Solo con `shared_volume` | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/mnt/deploy-locks` | Directorio del volumen compartido y persistente. Patrón: ^/. No puede ser efímero (`/tmp`, `/var/tmp`, `/dev/shm`), debe existir y estar en un punto de montaje. Lo usan preflight.lock y lock_ops. |
| `deploy_k8s_record` | Sí | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | <code>deploy_k8s_record:<br>&nbsp;&nbsp;backend: configmap<br>&nbsp;&nbsp;namespace: demo</code> | Destino persistente del registro de despliegues (fact y log). Lo usan preflight.record y deploy_record. |
| `deploy_k8s_record.backend` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `configmap` | Destino del registro: `configmap` (predeterminado), un ConfigMap `deploy-record-<aplicación>` en el clúster, o `volume`, archivos en un volumen persistente montado. Lo usan preflight.record y deploy_record. |
| `deploy_k8s_record.namespace` | Solo con `configmap` | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `demo` | Namespace del ConfigMap; si se omite rige `deploy_k8s_namespace`. Lo usan preflight.record y deploy_record. |
| `deploy_k8s_record.facts_dir` | Solo con `volume` | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/mnt/deploy-records/facts` | Directorio del fact local de despliegue. Debe existir, estar en un punto de montaje y no ser efímero. Lo usan preflight.record y deploy_record. |
| `deploy_k8s_record.log_dir` | Solo con `volume` | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `/mnt/deploy-records/log` | Directorio del log de despliegues, con las mismas reglas que `facts_dir`. Lo usan preflight.record y deploy_record. |
| `deploy_k8s_health` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | <code>deploy_k8s_health:<br>&nbsp;&nbsp;url: https://app.example.com/health<br>&nbsp;&nbsp;retries: 3<br>&nbsp;&nbsp;delay: 5</code> | Parámetros opcionales de comprobación de salud. Lo usa postflight.health. |
| `deploy_k8s_health.url` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `https://app.example.com/health` | URL opcional de salud posterior al despliegue. Opcional. Lo usa postflight.health. |
| `deploy_k8s_health.retries` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `3` | Número de reintentos de salud cuando se usa la URL; se admite cero y se hace una petición inicial además de los reintentos. Opcional. Lo usa postflight.health. |
| `deploy_k8s_health.delay` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `5` | Segundos entre comprobaciones de salud. Opcional. Lo usa postflight.health. |
| `deploy_k8s_health.timeout` | No | `vars/deploy-k8s/dev.yml` o extra_vars del Job Template en AAP | `10` | Segundos máximos de cada petición de salud. Si se omite rigen 10. Un intento dura hasta `timeout` más `delay` y debe ser menor que la vigencia del lease menos un tercio de ella. Los reintentos se agrupan en tramos de un tercio de la vigencia y el lock se renueva entre tramos. Opcional. Lo usa postflight.health. |
| `ansible_connection` | Sí | Inventario `inventories/dev/hosts.yml` | `local` | Ansible ejecuta la conexión local. |
| `ANSIBLE_SECRET_BACKEND` | Según el lookup | Entorno o credencial AAP | `<identificador-del-backend>` | Selecciona el backend del lookup `secret`; las demás variables `ANSIBLE_SECRET_*` lo configuran. |

Cada entrada de `deploy_k8s_credentials` es un diccionario nombrado con `type`: `bearer` requiere `token`; `basic` requiere `username` y `password`; `mtls` requiere las rutas `client_cert` y `client_key`. Los campos requeridos no pueden estar vacíos. Para el clúster, `auth: token` exige `bearer`, `auth: oauth` exige `basic` y `auth: client_cert` exige `mtls`. Esos son los métodos admitidos por este contrato; `exec_*` se rechaza hasta ampliar `deploy_k8s_cluster`. La disponibilidad concreta depende del adaptador del clúster. El usuario OAuth y el certificado del cliente vienen dentro de la credencial, no en el diccionario del clúster.

#### Variables internas (no las escribes)

Estas variables las crea la estrategia durante la ejecución; no las escribas en ningún archivo.

| Variable interna | La genera | Quién la usa |
| --- | --- | --- |
| `file_ops_checksum, file_ops_dest, file_ops_mode, file_ops_paths, file_ops_url, file_ops_url_password, file_ops_url_username` | deploy_k8s | file_ops |
| `k8s_ops_api_url, k8s_ops_api_version, k8s_ops_auth, k8s_ops_ca_path, k8s_ops_chart_ref, k8s_ops_classified, k8s_ops_client_cert, k8s_ops_client_key, k8s_ops_cluster, k8s_ops_connection, k8s_ops_definition, k8s_ops_directory, k8s_ops_flavor, k8s_ops_force_conflicts, k8s_ops_kind, k8s_ops_kinds, k8s_ops_name, k8s_ops_namespace, k8s_ops_password, k8s_ops_reject_jinja, k8s_ops_release_name, k8s_ops_release_namespace, k8s_ops_render_dir, k8s_ops_result, k8s_ops_session, k8s_ops_state, k8s_ops_token, k8s_ops_username, k8s_ops_values_files, k8s_ops_wait_timeout` | deploy_k8s | k8s_ops |
| `deploy_record_app, deploy_record_artifact_checksum, deploy_record_environment, deploy_record_facts_dir, deploy_record_log_dir, deploy_record_result, deploy_record_stack, deploy_record_strategy, deploy_record_version` | deploy_k8s | deploy_record |
| `lock_ops_acquired, lock_ops_lost, lock_ops_expires_at, lock_ops_released` | deploy_k8s | lock_ops |
| `archive_ops_dest, archive_ops_remote_src, archive_ops_src` | deploy_k8s | archive_ops |
| `preflight_connectivity_timeout, preflight_endpoints, preflight_required_vars` | deploy_k8s | preflight |
| `postflight_content, postflight_delay, postflight_retries, postflight_status_code, postflight_url` | deploy_k8s | postflight |
| `__deploy_k8s_access, __deploy_k8s_applied, __deploy_k8s_clean, __deploy_k8s_config_changed, __deploy_k8s_definition, __deploy_k8s_dir, __deploy_k8s_failed_message, __deploy_k8s_failed_task, __deploy_k8s_lock, __deploy_k8s_lock_first, __deploy_k8s_prepared, __deploy_k8s_restart_candidates, __deploy_k8s_restart_previous, __deploy_k8s_result, __deploy_k8s_rollback_error, __deploy_k8s_rollback_errors, __deploy_k8s_run_id, __deploy_k8s_workload_changed, __deploy_k8s_workloads` | deploy_k8s | deploy_k8s |
| `deploy_k8s_result` | deploy_k8s | Playbook y consumidor del resultado |

### El playbook que recibe esas variables

El inventario selecciona el ambiente y el playbook fija el grupo. Las variables llegan al rol directamente desde las extra_vars. Las extra_vars son globales y pisan group_vars, host_vars y los valores del rol.

### deploy-k8s.yml

El primer play usa `hosts: localhost` para comprobar que el grupo existe y contiene exactamente un host. Sin esta guarda, un grupo vacío haría que Ansible omitiera el play de despliegue y terminara con éxito.

```yaml
---
- name: Verificar el inventario del ambiente
  hosts: localhost
  connection: local
  gather_facts: false
  tasks:
    - name: Exigir exactamente un host en k8s_deploy_targets
      ansible.builtin.assert:
        that: groups.get('k8s_deploy_targets', []) | length == 1
        fail_msg: >-
          El grupo k8s_deploy_targets del inventario debe tener exactamente un host; tiene
          {{ groups.get('k8s_deploy_targets', []) | length }}. Usa -i inventories/<ambiente>/hosts.yml.
        quiet: true

- name: Verificar los hosts seleccionados
  hosts: all
  gather_facts: false
  tasks:
    - name: Exigir que el límite incluya el host de despliegue
      ansible.builtin.assert:
        that: groups.get('k8s_deploy_targets', []) | intersect(ansible_play_hosts_all) | length == 1
        fail_msg: El límite debe incluir el único host de k8s_deploy_targets.
        quiet: true
      run_once: true
      delegate_to: localhost

# deploy-k8s.yml
- name: Desplegar manifiestos Kubernetes
  hosts: k8s_deploy_targets
  gather_facts: false
  pre_tasks:
    - name: Exigir exactamente un host en el inventario
      ansible.builtin.assert:
        that: groups.get('k8s_deploy_targets', []) | length == 1
        fail_msg: >-
          El grupo k8s_deploy_targets del inventario debe tener exactamente un host; tiene
          {{ groups.get('k8s_deploy_targets', []) | length }}.
        quiet: true
    - name: Exigir inventario por ambiente
      ansible.builtin.assert:
        that: k8s_inventory_environment is defined and k8s_inventory_environment is string and k8s_inventory_environment | length > 0
        fail_msg: El inventario no es un inventario por ambiente del golden path; falta k8s_inventory_environment.
        quiet: true
    - name: Comparar ambientes antes de resolver credenciales
      ansible.builtin.assert:
        that: deploy_k8s_environment is defined and k8s_inventory_environment == deploy_k8s_environment
        fail_msg: >-
          Ambiente del inventario {{ k8s_inventory_environment }} distinto del despliegue
          {{ deploy_k8s_environment | default('no definido') }}.
        quiet: true
  roles:
    - deploy_k8s
```

<a id="ejecutar-el-playbook"></a>
#### Ejecutar el playbook

Llena todas las variables en `vars/deploy-k8s/dev.yml` con estos valores, o pásalas desde afuera con `extra_vars` (`--extra-vars clave=valor`) con los mismos nombres. `ansible-navigator` toma la imagen y el entorno de `ansible-navigator.yml`; consulta [Comandos de ejecución](#ee-comandos).

```bash
cd ansible-platform
export ANSIBLE_SECRET_BACKEND="<identificador-del-backend>"
# Variables ANSIBLE_SECRET_* del backend elegido, inyectadas por el entorno.
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --extra-vars @vars/deploy-k8s/dev.yml
```

Contenido de `vars/deploy-k8s/dev.yml`:

```yaml
---
# Playbook
# Despliegue
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo.tar.gz
deploy_k8s_artifact_sha256: '0000000000000000000000000000000000000000000000000000000000000000'
deploy_k8s_manifest_kinds:
  - Deployment
deploy_k8s_render_manifests: false
deploy_k8s_restart_after_config: false
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
# Clúster
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
# Credenciales resueltas fuera del rol
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
# Lock
deploy_k8s_lock:
  backend: lease
  name: app-demo-deploy
  namespace: demo
  lease_duration_seconds: 900
  holder: "job-{{ awx_job_id | default('manual') }}"
# Registro
deploy_k8s_record:
  backend: configmap
  namespace: demo
```

En AAP, el mismo conjunto completo va en las extra_vars del Job Template; se puede lanzar con `awx job_templates launch <id> --extra_vars @vars/deploy-k8s/dev.yml`. Cambia los valores editando `dev.yml` o pasando extra_vars desde afuera (`--extra-vars clave=valor`), con los mismos nombres.

El archivo `vars/deploy-k8s/dev.yml`, pasado con `--extra-vars`, aporta los atributos del despliegue y las variables para clúster, credenciales inyectadas, lock, directorios, registro y renderizado. El inventario define `ansible_connection: local` para `k8s-dev`. El contenedor del Execution Environment ejecuta el playbook. En Ansible Core el entorno configura el lookup para resolver las credenciales en el borde.

Configura el lookup `secret` para resolver el token mediante el gestor de secretos en Ansible Core, o inyecta el mapa nombrado con una credencial externa en AAP. El ciclo de vida se gestiona mediante una estrategia separada.

Para autenticar la descarga desde repositorio de artefactos, agrega las credenciales resueltas externamente al diccionario:

```yaml
deploy_k8s_artifact_credential_ref: repositorio
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
  repositorio:
    type: basic
    username: "{{ lookup('secret', 'artifacts/repo-user') }}"
    password: "{{ lookup('secret', 'artifacts/repo-password') }}"
```

El paso 4 usa `file_ops.download_auth` cuando se define `deploy_k8s_artifact_credential_ref`; sin esa referencia usa `file_ops.download`. Configura las rutas, las URL y el SHA-256 con los datos reales del entorno.

Para renderizar con Helm, cambia en `vars/deploy-k8s/dev.yml` a `deploy_k8s_render_manifests: true` y usa un paquete como `.../1.4.2/values.tar.gz` que contenga `values-dev.yaml` en su raíz. Tras extraerlo, el código lee `extraido/values-{{ deploy_k8s_environment }}.yaml` (con el entorno `dev`, `values-dev.yaml`) y renderiza `charts/k8s-app`. `deploy_k8s_manifest_kinds` debe declarar exactamente los kinds renderizados; con el archivo publicado, `helm template` produce solo `Deployment`. El siguiente archivo publicado muestra el contenido que va dentro del paquete:

Contenido de `vars/deploy-k8s/values-dev.yaml`:

```yaml
---
replicaCount: 2
automountServiceAccountToken: false
image:
  repository: nginx
  tag: "1.0.0"
  pullPolicy: IfNotPresent
serviceAccount:
  enabled: false
config:
  enabled: false
secret:
  enabled: false
  data: {}
service:
  enabled: false
  port: 8080
route:
  enabled: false
  host: ""
autoscaling:
  enabled: false
  minReplicas: 2
  maxReplicas: 5
  targetCPUUtilizationPercentage: 80
pdb:
  enabled: false
  minAvailable: 1
networkPolicy:
  enabled: false
  ingress: []
pvc:
  enabled: false
  accessModes: [ReadWriteOnce]
  size: 1Gi
securityContext:
  runAsNonRoot: true
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop: [ALL]
probes:
  liveness:
    httpGet: {path: /health, port: http}
    initialDelaySeconds: 10
  readiness:
    httpGet: {path: /ready, port: http}
    initialDelaySeconds: 5
resources:
  requests: {cpu: 100m, memory: 128Mi}
  limits: {cpu: 500m, memory: 512Mi}
```

En AAP, configura el Job Template con el playbook, inventario, credenciales y variables. El plano de inyección resuelve la autenticación y la entrega al rol; el adaptador recibe la URL y la credencial ya resuelta y devuelve una conexión para consultar, aplicar y verificar los objetos. El resultado de la estrategia se publica en `deploy_k8s_result`.

### Inventario por ambiente

Los módulos `kubernetes.core` corren en el Execution Environment y llaman a la API por HTTPS sin SSH. El host lógico usa conexión local. El localhost implícito no pertenece al grupo `k8s_deploy_targets`, así que no recibe sus group_vars. Un parámetro libre `hosts:` con una variable pasada por `-e` puede seleccionar por error otro host o el grupo `all`.

Elige el ambiente solo con `-i inventories/<ambiente>/hosts.yml` o el inventario del Job Template. El playbook fija el grupo `k8s_deploy_targets`: la guarda y las pre_tasks exigen un solo host y las pre_tasks comparan `k8s_inventory_environment` con `deploy_k8s_environment` antes de resolver credenciales. No comparan URL ni namespace porque los ejemplos de un mismo ambiente usan valores distintos. La URL de la API, el namespace y la referencia de credencial del inventario son datos de referencia del ambiente para su revisión y auditoría; el despliegue usa las variables deploy_k8s_*. La referencia de credencial nunca lleva valores.

Contenido de `inventories/dev/hosts.yml`:

```yaml
---
# Inventario del ambiente dev: un host lógico por clúster, con conexión local desde el Execution Environment.
all:
  children:
    k8s_deploy_targets:
      hosts:
        k8s-dev:
          ansible_connection: local
          ansible_python_interpreter: "{{ ansible_playbook_python }}"
```

Contenido de `inventories/dev/group_vars/k8s_deploy_targets.yml`:

```yaml
---
k8s_inventory_environment: dev
k8s_inventory_api_url: https://api.example.com:6443
k8s_inventory_namespace: demo
k8s_inventory_credential_ref: cluster/ocp-dev/sa-deploy-app-demo
```

La prioridad crece desde los valores del rol, `group_vars` y `host_vars` hasta las `extra_vars`. Consulta [Variables de entrada: dónde se llenan](#mapeo) para sus orígenes y destinos.

<a id="estrategia"></a>
## La estrategia, paso a paso

El paso 6 es `k8s_ops.render_manifests` (opcional): se ejecuta solo con `deploy_k8s_render_manifests: true`; con `false`  se omite y `classify` lee `extraido/`. Con el renderizado opcional desactivado, los manifiestos descargados deben ser artefactos finales, generados antes del despliegue. Resuelve las diferencias entre entornos en CI con overlays de kustomize o `helm template` y verifica el artefacto mediante SHA-256. Ansible aplica los manifiestos finales; rechaza cualquier marcador sin resolver, como `{{ }}`, `${ }` o `<...>`, antes de consultar o aplicar objetos en el clúster.

**Secuencia de despliegue y recuperación**

```mermaid
flowchart LR
 A["Job Template"] --> B["playbook"] --> C["preflight, lock_ops y deploy_record.start"] --> D["descargar y extraer"] --> E["6. k8s_ops.render_manifests (opcional)"] --> F["clasificar y validar"] --> G["permisos y dry-run"] --> H["aplicar"] --> I["verificar rollout"] --> J["always: limpieza, deploy_record.finish y lock_ops.release"]
 D & E & F & G & H & I -->|"si falla"| K["rescue: restaurar cuando corresponda"] --> J
```

`deploy_k8s` aplica los manifiestos del paquete. Las piezas de la estrategia incluyen `k8s_ops.classify`, `k8s_ops.rollout_restart` y el propio rol de estrategia; recibe las credenciales resueltas del plano de inyección.

deploy_k8s: flujo con block, rescue y always

**deploy_k8s: flujo con block, rescue y always**

```mermaid
flowchart TD
 A["1. preflight: parámetros, conectividad, sesión con el clúster, lock y registro"] --> B["2. lock_ops.acquire: lease de despliegue"] --> C["3. deploy_record.start"] --> D["4. file_ops.download / download_auth: descarga y SHA-256"] --> E["5. archive_ops.extract: extraido/"] --> F{"¿deploy_k8s_render_manifests?"}
 F -->|"true"| G["6. k8s_ops.render_manifests (opcional): renderizado/"] --> H["7. k8s_ops.classify: rechaza marcadores sin resolver, exige kinds exactos y clasifica antes de consultar o aplicar objetos"]
 F -->|"false: omitir"| H
 H --> I["8. k8s_ops.check_access: permisos"] --> J["9. dry-run server-side"] --> K["10. k8s_ops.info: guarda estado"] --> L["11. k8s_ops.apply"] --> M{"¿ConfigMap sin workload y flag true?"}
 M -->|"Sí"| N["12. k8s_ops.rollout_restart"] --> O["13. k8s_ops.rollout_status"]
 M -->|"No, hay workload"| O
 M -->|"No hay workload ni restart"| Q["15. always: file_ops.delete, deploy_record.finish y lock_ops.release"]
 O --> Q
 D & E & G & H & I & J & K & L & N & O -->|"si falla"| P["14. rescue: rollback / apply del estado guardado"] --> Q
```

**Pasos de deploy_k8s**

| Paso | Tarea | Qué hace | Si falla |
| --- | --- | --- | --- |
| 1 | Preflight | Valida parámetros, comprueba la conectividad al repositorio y a la API del clúster con `deploy_k8s_connectivity_timeout`, abre la sesión con el clúster (`k8s_ops.connect`) y exige que el lock y el registro tengan un destino compartido, persistente y accesible. Consulta [Preflight de conectividad](#preflight-conectividad) y [Preflight del lock y del registro](#preflight-destinos). | Falla indicando el parámetro, el host:puerto, el permiso o la ruta. |
| 2 | `lock_ops.acquire` | Adquiere el lock del despliegue de forma atómica: un lease con dueño y tiempo de vida (consulta [Lock del despliegue](#lock-despliegue)). Durante el despliegue, `lock_ops.renew` lo renueva antes de cada paso largo. | Detiene la ejecución con «Hay otro despliegue en curso» si otro dueño lo tiene vigente; no espera ni encola. |
| 3 | `deploy_record.start` | Abre el registro y lee la versión anterior del fact local, desde el ConfigMap o el volumen persistente. | Detiene la ejecución; no se aplicó nada y no hay que revertir. |
| 4 | `file_ops.download` / `file_ops.download_auth` | Usa `download_auth` si se define `deploy_k8s_artifact_credential_ref`; en otro caso usa `download`. Verifica el SHA-256. Consulta [Descarga de artefactos](#descarga-artefactos). | Pasa a rescue. |
| 5 | `archive_ops.extract` | Extrae el tar.gz en `extraido/`. | Pasa a rescue. |
| 6 | `k8s_ops.render_manifests` (opcional) | Solo con `deploy_k8s_render_manifests: true`, renderiza el Golden Chart `charts/k8s-app/` con los valores externos `values-<env>.yaml` mediante `kubernetes.core.helm_template` y escribe los YAML finales en `renderizado/`. Con `false`  se omite y classify lee `extraido/`. Consulta [Renderizado opcional con Helm](#render-helm). | Pasa a rescue. |
| 7 | `k8s_ops.classify` | Antes de consultar o aplicar objetos en el clúster, valida los YAML finales de `extraido/` o `renderizado/` según el flag y, con `k8s_ops_reject_jinja: true`, lista los YAML con `file_ops.find`, rechaza marcadores Jinja (`{{`, `{%`, `{#`) y archivos que no son UTF-8 válido, exige YAML legible con metadatos válidos, exige coincidencia exacta con los kinds declarados y valida el catálogo permitido (Secret, ConfigMap, Service, Deployment, StatefulSet, Route y HorizontalPodAutoscaler), `apiVersion`, `name` y `namespace`, rechaza duplicados y placeholders sin resolver (`${...}`, `<...>`), y agrupa por namespace y kind. Consulta [Validación completa de manifiestos](#validacion-manifiestos). | Si falla cualquier comprobación, pasa a rescue antes de consultar o aplicar objetos en el clúster. |
| 8 | `k8s_ops.check_access` | Con la sesión abierta en el paso 1, valida los permisos en el namespace de cada objeto con la credencial inyectada. | Pasa a rescue; no se aplicó nada. |
| 9 | dry-run server-side (`kubernetes.core.k8s` en check mode) | Después de comprobar permisos y antes de `apply`, envía cada objeto clasificado a la API. El clúster valida esquema y políticas de admisión sin modificar objetos. Consulta [Dry-run server-side](#dry-run). | Pasa a rescue antes de aplicar objetos. |
| 10 | `k8s_ops.info` | Guarda el estado actual de cada objeto para revertir. | Pasa a rescue. |
| 11 | `k8s_ops.apply` | Aplica base, config, service, workload, hpa y route en ese orden y en el namespace de destino. | Pasa a rescue. |
| 12 | `k8s_ops.rollout_restart` | Reinicia solo si hay ConfigMap sin workload y el flag está en true. | Pasa a rescue. |
| 13 | `k8s_ops.rollout_status` | Espera cada Deployment si hubo Deployment o reinicio. | Pasa a rescue. |
| 14 · rescue | `k8s_ops.rollback / k8s_ops.apply` | Revierte en orden inverso el Deployment y restaura los demás objetos con el estado del paso 10, cuando corresponda. | Registra el fallo de recuperación y continúa con always. |
| 15 · always | `file_ops.delete`, `deploy_record.finish` y `lock_ops.release` | Limpia temporales, cierra el registro con OK o FALLÓ (escribe el fact local y el log cuando corresponda) y suelta el lock solo si sigue siendo de esta corrida. | Registra el fallo de cierre y aun así intenta soltar el lock. |

<a id="lock-despliegue"></a>
### Lock del despliegue

El rol exige exactamente un host. Si detecta la pérdida del lock, no cierra el registro para evitar sobrescribir el fact de otra corrida. El lock impide que dos corridas desplieguen la misma aplicación a la vez. Cada job corre en un contenedor de Execution Environment efímero: un directorio o un archivo local, aunque esté en `/tmp`, desaparece con el contenedor y no lo ve ningún otro job, así que no excluye nada. La práctica estándar para excluir entre ejecutores efímeros es un lease: una concesión con **dueño** (`holder`, el id del job), **tiempo de vida** (`lease_duration_seconds`) que el dueño renueva mientras el job corre y **adquisición atómica** en un almacén compartido y persistente. `deploy_k8s_lock.backend` elige el almacén:

| Backend | Dónde vive el lease | Cuándo usarlo |
| --- | --- | --- |
| `lease` (recomendado y predeterminado) | Un `Lease` de `coordination.k8s.io/v1` en el namespace de despliegue del clúster destino | Siempre que la credencial del clúster pueda gestionar `Lease` en ese namespace. No necesita infraestructura adicional. |
| `shared_volume` | Un archivo en un volumen compartido y persistente, montado en la misma ruta en todos los contenedores EE que ejecutan jobs | Cuando no puedes dar permisos sobre `Lease` y dispones de un volumen de lectura y escritura compartida, como NFS o CephFS. |

#### Backend `lease`

`lock_ops` opera el `Lease` con el módulo `deploy_lock` del repositorio (`plugins/modules/deploy_lock.py`), que usa el cliente de `kubernetes.core` que ya trae la imagen del EE y la sesión de `k8s_ops.connect`: la credencial del clúster ya inyectada (`deploy_k8s_credentials` y `credential_ref`). No lee gestores de secretos. Hay un Lease por aplicación, con el nombre `deploy_k8s_lock.name`, en el namespace `deploy_k8s_lock.namespace` (por defecto, `deploy_k8s_namespace`):

| Campo | Contenido |
| --- | --- |
| `spec.holderIdentity` | El dueño: `deploy_k8s_lock.holder` más un sufijo aleatorio de 8 caracteres, único por corrida. |
| `spec.leaseDurationSeconds` | `deploy_k8s_lock.lease_duration_seconds`. |
| `spec.acquireTime` | Momento en que el dueño actual tomó el lease. |
| `spec.renewTime` | Última renovación. El lease vence cuando `renewTime + leaseDurationSeconds` es anterior a la hora actual. |
| `spec.leaseTransitions` | Cuántas veces cambió de dueño. |

* **Adquirir (`lock_ops.acquire`, paso 2).** Lee el Lease. Si no existe, lo crea; la API rechaza la creación con 409 si otra corrida lo creó antes, así que solo una gana. Si existe y está vigente, falla con «Hay otro despliegue en curso», indica el dueño y cuándo vence, y no espera ni encola. Si existe pero venció, o quedó sin dueño, lo toma con un reemplazo que lleva el `resourceVersion` que leyó (control de concurrencia optimista): si otra corrida lo modificó entre la lectura y la escritura, la API responde 409, esta corrida lee de nuevo y, al ver un dueño vigente, falla. Dos adquirentes concurrentes nunca ganan ambos.
* **Renovar (`lock_ops.renew`).** Actualiza `renewTime` con el `resourceVersion` leído, y solo si `holderIdentity` sigue siendo esta corrida. Se llama antes y después de descargar, tras extraer, antes y después de renderizar, antes y después del dry-run, antes y después de aplicar cada objeto, antes de reiniciar, antes de esperar cada carga y al terminar cada tramo de esa espera, y antes de la verificación de salud y entre sus tramos. Las esperas largas se hacen en tramos de un tercio de la vigencia (mínimo 10 s) y el lease se renueva al final de cada tramo, de modo que se renueva mientras el job corre. Si el lease cambió de dueño o desapareció, falla con «Se perdió el lock del despliegue»: la corrida deja de tocar objetos, también si lo detecta en medio de una espera, y no revierte, porque otra corrida puede estar desplegando la misma aplicación.
* **Soltar (`lock_ops.release`, paso 15).** Borra el Lease solo si `holderIdentity` es esta corrida, con la precondición del `resourceVersion` leído. Si ya no es suyo, no hace nada y no falla.
* **Corrida muerta.** Si el job muere sin soltar, el lease deja de renovarse, vence solo y la siguiente corrida lo toma. No hay que borrar nada a mano.
* **Vigencia.** `lease_duration_seconds` debe ser de 30 o más y superar `deploy_k8s_wait_timeout`. El intervalo de renovación es un tercio de la vigencia con un mínimo de 10 s (`max(10, lease_duration_seconds // 3)`). La espera de cada carga se hace en tramos con un tiempo de espera igual a ese intervalo: al terminar cada tramo se renueva el lease y se repite hasta que el rollout termina o se agota `deploy_k8s_wait_timeout` en total; el último tramo falla con el mismo mensaje que una espera única. La verificación de salud hace como máximo una petición inicial más los reintentos configurados. Agrupa las peticiones en tramos de hasta el intervalo de renovación, salvo que una petición por sí sola lo supere, y renueva antes de empezar y entre tramos. El preflight exige que la duración máxima de cada tramo sea menor que la vigencia menos el intervalo de renovación. La descarga y cada intento de salud no se trocean: la descarga se acota con `deploy_k8s_download_timeout` y cada intento de salud dura hasta `deploy_k8s_health.timeout` más `delay`. El preflight exige que la vigencia sea de 30 s o más y mayor que `deploy_k8s_wait_timeout`, que el intervalo de renovación sea positivo y menor que la vigencia (siempre cierto con un tercio) y que la descarga y cada intento de salud duren menos que la vigencia menos ese intervalo. No hay procesos en segundo plano: el propio job renueva entre tramos y antes y después de la descarga, extracción, renderizado, dry-run, aplicación de cada objeto y reversión de cada objeto, además de otros puntos del flujo. Tras un fallo se verifica la propiedad antes de cada reversión. Antes de cerrar el registro se renueva el lock adquirido; si no se adquirió o se perdió, no se escribe el registro. Una llamada individual a la API del clúster puede tardar más que la vigencia del lease. Una operación fallida pasa a recuperación sin la renovación posterior normal. Elige una duración mayor que el intervalo máximo completo entre renovaciones de los pasos que no se trocean (extracción, renderizado, dry-run, aplicación de cada objeto), de los reintentos y de la recuperación, con margen; el preflight no mide esos pasos.
* **Relojes.** El vencimiento se calcula con el reloj de cada ejecutor: mantén NTP en los nodos y una vigencia muy superior al desfase esperado.

El permiso mínimo es un `Role` en el namespace del Lease, asociado con un `RoleBinding` a la ServiceAccount del despliegue:

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: deploy-lock
  namespace: demo
rules:
  - apiGroups: [coordination.k8s.io]
    resources: [leases]
    verbs: [get, create, update, delete]
```

#### Backend `shared_volume`

* **Archivos.** El lock son archivos `<dir>/<name>.lock.<generación>`. La generación es un entero que solo crece y el lock vigente es el de mayor generación. Cada archivo es JSON con los mismos campos del Lease: `holderIdentity`, `leaseDurationSeconds`, `acquireTime`, `renewTime` y `leaseTransitions`.
* **Escritura atómica.** El módulo escribe el contenido completo en un archivo temporal del mismo directorio, lo sincroniza a disco y lo publica con un enlace duro llamado `<name>.lock.<n+1>`. Crear un enlace falla si el destino existe, así que de dos corridas que publican la misma generación solo una gana. La generación cumple el papel del `resourceVersion`: adquirir, renovar y soltar publican la generación siguiente solo si la que leyeron sigue siendo la última.
* **Vencimiento verificado antes de reemplazar.** Un lock vencido se reemplaza publicando la generación siguiente. El módulo nunca borra ni renombra el archivo de otra corrida, así que no existe la carrera de borrar y volver a crear. Soltar publica una generación sin dueño; se conservan todas las generaciones para impedir que una escritura retrasada publique una generación antigua.
* **Mismo contrato que el lease.** Dueño con sufijo aleatorio, renovación entre pasos con `lock_ops.renew`, fallo con «Hay otro despliegue en curso» si el dueño está vigente, sin esperar ni encolar.
* **Volumen.** Debe ser de lectura y escritura compartida entre todos los contenedores EE que ejecutan jobs, persistente, montado en la misma ruta y compatible con enlaces duros. El preflight comprueba la ruta; consulta [Preflight del lock y del registro](#preflight-destinos).

<a id="deploy-record-archivos"></a>
### Qué escribe deploy_record

El rol deja constancia de cada despliegue en dos piezas: el **fact**, que guarda la versión activa y que `start` lee en el siguiente despliegue para saber la versión anterior, y el **log**, una línea JSON por registro escrito. Solo `finish` (paso 15) escribe, y solo si cambió la versión, el resultado no fue `ok` o no había registro anterior: una segunda corrida idéntica no genera cambios. `start` (paso 3) no escribe: lee el fact.

Ambas piezas viven fuera del contenedor, en un destino persistente. El contenedor del Execution Environment desaparece al terminar el job y con él cualquier archivo local; sin un destino persistente, `start` no encontraría la versión anterior. `deploy_k8s_record.backend` elige el destino:

| Backend | Dónde vive | Cuándo usarlo |
| --- | --- | --- |
| `configmap` (predeterminado) | Un ConfigMap `deploy-record-<aplicación>` en `deploy_k8s_record.namespace` (por defecto, `deploy_k8s_namespace`), operado con `kubernetes.core.k8s` y la sesión de `k8s_ops.connect` | Es el predeterminado porque no requiere volúmenes, usa la misma credencial y el mismo namespace del despliegue, sobrevive a los EE y se consulta con `kubectl get configmap`. |
| `volume` | Archivos en un volumen persistente montado en el contenedor | Cuando necesitas archivos, por ejemplo para logrotate o para leer el fact como `ansible_local`. |

### Registro en ConfigMap (predeterminado)

* El ConfigMap se llama `deploy-record-<aplicación>` y lleva las etiquetas `app.kubernetes.io/name: <aplicación>` y `app.kubernetes.io/managed-by: deploy-record`.
* `data.fact` guarda el fact en JSON: `version` (la versión activa), `artifact_checksum`, `estado_nodo` y el resto de los campos del registro.
* `data.log` guarda una línea JSON por registro escrito, con la versión intentada, el resultado (`ok`, `fallido`, `rollback` o `rollback_fallido`) y la fecha. Se conservan las últimas 200 líneas, para quedar muy por debajo del límite de 1 MiB de un ConfigMap.
* Los permisos necesarios son `get`, `create`, `update` y `patch` sobre `configmaps` en ese namespace.
* El lock del paso 2 serializa las escrituras de una misma aplicación.

### Registro en volumen

* `<facts_dir>/deploy_app-demo.fact` guarda el fact en JSON, con el mismo contenido que `data.fact`. Ansible lo expone como `ansible_local` solo si `facts_dir` es el `fact_path` del host y solo durante `gather_facts`; `start` lo lee de forma directa, así funciona aunque el playbook tenga `gather_facts: false`.
* `<log_dir>/app-demo.log` guarda una línea JSON por registro escrito. Rota por tamaño con `deploy_record_log_max_bytes` y `deploy_record_log_keep`, o con logrotate.
* Los dos directorios cumplen las mismas reglas que el lock en volumen: existen, están en un punto de montaje de un volumen persistente y no son efímeros. Una ruta como `/etc/ansible/facts.d` solo sirve si es el punto de montaje de ese volumen; si no, es parte de la imagen y desaparece con el contenedor. Consulta [Preflight del lock y del registro](#preflight-destinos).

### Qué guarda el registro y qué no

* El contenido es una lista cerrada de campos: `run_id`, `app`, `stack`, `version`, `artifact_checksum`, `estrategia`, `entorno`, `usuario`, `control_node`, `inicio`, `fin`, `resultado`, `version_anterior`, `estado_nodo` y, si se informa, `secretos_origen`: el nombre de cada secreto y el gestor que lo resolvió, nunca su valor.
* Las tareas que hablan con el clúster llevan `no_log: true`, porque manejan la sesión, y el registro nunca recibe credenciales ni valores secretos.
* De forma opcional, `finish` envía la misma línea a un colector (`deploy_record_ship_url`), con cualquiera de los dos destinos.

<a id="validacion-manifiestos"></a>
## Validación completa de manifiestos

La validación ocurre en dos momentos: una validación local de los archivos antes de consultar o aplicar objetos en el clúster y un dry-run en el servidor después de comprobar permisos y antes de aplicar.

<a id="validacion-classify"></a>
### Validación local en `k8s_ops.classify`

Ejecuta `k8s_ops` con `tasks_from: classify` y `k8s_ops_reject_jinja: true` sobre la carpeta de manifiestos, después de extraer el artefacto y antes de consultar o aplicar objetos en el clúster. `classify` lista todos los archivos `*.yml` y `*.yaml`, incluidos los de subdirectorios, con `file_ops.find` y los lee con `slurp`, ambos en el host donde corre la tarea (el host lógico del grupo `k8s_deploy_targets`, ejecutado localmente en el Execution Environment), y aplica estas comprobaciones:

| Comprobación | Pieza de `k8s_ops` | Qué exige | Si falla |
| --- | --- | --- | --- |
| Marcadores Jinja y codificación | `classify_jinja.yml` con el filtro `jinja_marker` de `classify_metadata.py` | Con `k8s_ops_reject_jinja: true` (lo que pasa `deploy_k8s`), ningún YAML contiene `{{`, `{%` ni `{#`; con la opción en false (valor por defecto del rol) no se revisan esas aperturas. En ambos casos todos los archivos son UTF-8 válido. El mensaje indica el archivo sin revelar su contenido. | Detiene la ejecución antes de consultar o aplicar objetos en el clúster. |
| Sintaxis YAML y metadatos | `classify_file.yml` | Cada archivo es YAML legible y cada documento tiene metadatos válidos. | Detiene la ejecución antes de consultar o aplicar objetos en el clúster. |
| Contenido de cada documento | `classify_document.yml` | `kind` dentro del catálogo (Secret, ConfigMap, Service, Deployment, StatefulSet, HorizontalPodAutoscaler, Route, ServiceAccount, PersistentVolumeClaim, PodDisruptionBudget y NetworkPolicy); `apiVersion` correspondiente al `kind`; `metadata.name` y `metadata.namespace` válidos; sin objetos duplicados por namespace, kind y nombre; campos con los tipos esperados. | Detiene la ejecución antes de consultar o aplicar objetos en el clúster. |
| Placeholders sin resolver | `classify` | Ningún YAML contiene placeholders sin resolver con la forma `${...}` o `<...>`. | Detiene la ejecución antes de consultar o aplicar objetos en el clúster. |
| Paquete y tipos declarados | `classify` | El paquete contiene manifiestos y sus kinds coinciden exactamente con los declarados en `deploy_k8s_manifest_kinds`. | Detiene la ejecución antes de consultar o aplicar objetos en el clúster. |

Un manifiesto que no pasa `classify` nunca llega al clúster.

<a id="dry-run"></a>
### Dry-run server-side

Después de `k8s_ops.check_access` y antes de `k8s_ops.apply`, ejecuta un dry-run en el servidor con `kubernetes.core.k8s` en check mode (`check_mode: true`) para cada objeto clasificado, en el mismo orden de aplicación. En check mode, `kubernetes.core.k8s` envía la operación a la API con `dryRun=All` cuando la librería Python `kubernetes` es 18.20.0 o superior; exige esa versión en el Execution Environment. La API del clúster valida el esquema de cada objeto y las políticas de admisión (admission webhooks, Pod Security Admission y políticas del clúster) sin crear ni modificar objetos.

```yaml
- name: K8s_ops | Validar objetos con dry-run en el servidor
  kubernetes.core.k8s:
    state: present
    src: "{{ __k8s_ops_manifest }}"
    namespace: "{{ k8s_ops_namespace }}"
  check_mode: true
  loop: "{{ __k8s_ops_apply_order }}"
  loop_control:
    loop_var: __k8s_ops_manifest
```

Si el dry-run de cualquier objeto falla, detén el despliegue antes de `apply`: no se aplicó nada y no hay objetos que revertir.

<a id="descarga-artefactos"></a>
## Descarga de artefactos: `download` y `download_auth`

Descarga el paquete desde `deploy_k8s_artifact_url` con el rol atómico `file_ops`. La entrada que se usa depende de si el repositorio de artefactos exige autenticación. El siguiente ejemplo de `download_auth` usa una credencial `basic`; el ejemplo Bearer aparece a continuación.

| Entrada de `file_ops` | Módulo | Autenticación | Integridad | Cuándo se usa |
| --- | --- | --- | --- | --- |
| `tasks_from: download` | `ansible.builtin.get_url` | Sin autenticación; URL de acceso anónimo. | `deploy_k8s_artifact_sha256` obligatorio. | Repositorios que permiten lectura anónima. |
| `tasks_from: download_auth` | `ansible.builtin.get_url` | Autenticación HTTP básica o cabecera Bearer, con credencial resuelta externamente. | `deploy_k8s_artifact_sha256` obligatorio. | Repositorios que exigen autenticación. |

```yaml
- name: Deploy_k8s | Descargar artefacto autenticado
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: download_auth
  vars:
    file_ops_url: "{{ deploy_k8s_artifact_url }}"
    file_ops_checksum: "{{ deploy_k8s_artifact_sha256 }}"
    file_ops_dest: "{{ __deploy_k8s_dir }}/paquete.tar.gz"
    file_ops_url_username: "{{ deploy_k8s_credentials[deploy_k8s_artifact_credential_ref].username }}"
    file_ops_url_password: "{{ deploy_k8s_credentials[deploy_k8s_artifact_credential_ref].password }}"
  no_log: true
```

En `download_auth`, las credenciales llegan de la entrada nombrada por `deploy_k8s_artifact_credential_ref`. Para `basic` se usan `username` y `password`; para `bearer` se envía la cabecera HTTP `Authorization: Bearer <token>`. La cabecera de autorización no se reenvía en redirecciones. Protege las tareas que leen valores con `no_log: true`. Si el SHA-256 no coincide, el job falla sin extraer el paquete.

Para una credencial de tipo `bearer`, la llamada equivalente es:

```yaml
- name: Descargar artefacto con Bearer
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: download_auth
    apply:
      no_log: true
  vars:
    file_ops_url: "{{ deploy_k8s_artifact_url }}"
    file_ops_checksum: "{{ deploy_k8s_artifact_sha256 }}"
    file_ops_dest: "{{ __deploy_k8s_dir }}/paquete.tar.gz"
    file_ops_url_token: "{{ deploy_k8s_credentials[deploy_k8s_artifact_credential_ref].token }}"
  no_log: true
```

Sin `deploy_k8s_artifact_credential_ref`, el rol usa `file_ops.download`; con una referencia válida usa `file_ops.download_auth`. Un rechazo 401 o 403 produce `ERR_AUTH_REJECTED` tras un único intento; repetir la misma credencial no corrige el rechazo.

<a id="conectividad"></a>
## Conectividad desde el Execution Environment

El playbook corre con conexión local dentro del contenedor del Execution Environment, ya sea en un nodo de ejecución de AAP, en un pod de un container group o en el nodo de control con `ansible-navigator` (consulta [Plano de ejecución](#plano-ejecucion)). Todo el tráfico saliente sale desde ese contenedor: la resolución externa de credenciales y la descarga hacia el repositorio de artefactos por HTTPS, y las operaciones hacia la API del clúster por el puerto configurado.

<a id="preflight-conectividad"></a>
### Preflight de conectividad

Ejecuta el preflight como paso 1 de `deploy_k8s`. Valida los parámetros y comprueba el repositorio y la API del clúster con `deploy_k8s_connectivity_timeout`. Si falta un parámetro o un destino no responde, identifica el parámetro o `host:puerto`. Con la conectividad comprobada, el mismo paso abre la sesión con el clúster (`k8s_ops.connect`) y comprueba el lock y el registro; consulta [Preflight del lock y del registro](#preflight-destinos).

```yaml
- name: Deploy_k8s | Comprobar conectividad
  ansible.builtin.include_role:
    name: preflight
    tasks_from: connectivity
  vars:
    preflight_required_vars: [deploy_k8s_app_name, deploy_k8s_namespace, deploy_k8s_artifact_url, deploy_k8s_artifact_sha256, deploy_k8s_manifest_kinds]
    preflight_connectivity_timeout: "{{ deploy_k8s_connectivity_timeout }}"
    preflight_endpoints:
      - host: "{{ deploy_k8s_artifact_url | urlsplit('hostname') }}"
        port: "{{ deploy_k8s_artifact_url | urlsplit('port') or (443 if deploy_k8s_artifact_url | urlsplit('scheme') == 'https' else 80) }}"
        label: repositorio
      - host: "{{ deploy_k8s_cluster.api_url | urlsplit('hostname') }}"
        port: "{{ deploy_k8s_cluster.api_url | urlsplit('port') or 443 }}"
        label: clúster
```

<a id="preflight-destinos"></a>
### Preflight del lock y del registro

Tras comprobar la conectividad y abrir la sesión con el clúster, el paso 1 exige que el lock y el registro tengan un destino compartido, persistente y accesible, antes de tocar nada. `preflight.lock` y `preflight.record` fallan si no lo tienen:

| Destino | Comprobación | Falla si |
| --- | --- | --- |
| Lock con `lease` | Con una revisión de acceso (`SelfSubjectAccessReview`), permisos `get`, `create`, `update` y `delete` sobre `leases` de `coordination.k8s.io` en `deploy_k8s_lock.namespace`; y que `lease_duration_seconds` sea de 30 o más y supere `deploy_k8s_wait_timeout`, que el intervalo de renovación (un tercio de la vigencia) sea menor que la vigencia y que la descarga y cada intento de salud duren menos que la vigencia menos ese intervalo. | Falta algún permiso o la vigencia no cumple. |
| Registro con `configmap` | Con una revisión de acceso, permisos `get`, `create`, `update` y `patch` sobre `configmaps` en `deploy_k8s_record.namespace`. | Falta algún permiso. |
| Lock con `shared_volume` y registro con `volume` | Las reglas de ruta siguientes, aplicadas a `deploy_k8s_lock.dir` y a `deploy_k8s_record.facts_dir` y `log_dir`. | Alguna regla no se cumple. |

Reglas de ruta:

1. La ruta es absoluta. El preflight resuelve los enlaces simbólicos y comprueba la ruta resuelta.
2. La ruta no es efímera: se rechazan `/tmp`, `/var/tmp`, `/dev/shm`, `/run`, `/runner`, `/home/runner`, `deploy_k8s_work_dir`, el directorio del proyecto (`playbook_dir`) y cualquier subruta de ellos.
3. La ruta existe y es un directorio. El preflight no la crea: la provee el volumen.
4. La ruta es un punto de montaje, o está dentro de uno, distinto de `/` (la raíz del contenedor) y cuyo sistema de archivos no es `tmpfs`, `ramfs` ni `overlay`. Se lee de `/proc/self/mountinfo`.
5. Se puede escribir: el preflight crea y borra un archivo temporal y, para el lock, comprueba además que el volumen admite enlaces duros.

El preflight acepta sistemas de archivos compartibles reconocidos como NFS y CephFS. Para tipos locales o desconocidos, como `ext4` y `xfs`, falla salvo que el operador confirme explícitamente que el volumen es compartido y persistente con `deploy_k8s_lock.shared_confirmed: true` o, para el registro, `deploy_k8s_record.shared_confirmed: true`. Esta declaración exige verificar el montaje: un `emptyDir`, `hostPath` o PVC no compartido no cumple el requisito.

<a id="checklist-conectividad"></a>
### Checklist de conectividad para redes segmentadas

Completa este checklist antes de desplegar en redes segmentadas. Ejecuta cada prueba desde un contenedor con la imagen del Execution Environment, en el mismo nodo de ejecución o container group que usa el Job Template.

| Prerrequisito | Prueba | Sí / No | Si falla, solicita |
| --- | --- | --- | --- |
| El gestor de secretos resuelve y acepta conexiones desde el Execution Environment en `host:443`. | `getent hosts <host_gestor_secretos>` y `curl -sv --connect-timeout 5 https://<host_gestor_secretos>:443/` | ☐ Sí ☐ No | Al equipo de redes, DNS y del gestor de secretos, resolución y acceso al host del gestor. |
| El DNS resuelve el host del repositorio de artefactos (repositorio de artefactos) y el host de la API del clúster. | `getent hosts <host_repositorio>` y `getent hosts <host_api>` | ☐ Sí ☐ No | Al equipo de redes o DNS, la resolución de ambos hosts desde la red de los nodos de ejecución. |
| El firewall, la NetworkPolicy de salida y el proxy corporativo permiten tráfico al puerto 443 del repositorio y al puerto 6443 de la API. Revisa `https_proxy` y `no_proxy` en el Job Template y en el Execution Environment. | `curl -sv --connect-timeout 5 https://<host_repositorio>:443/` y `curl -sv --connect-timeout 5 https://<host_api>:6443/version` | ☐ Sí ☐ No | Al equipo de redes, la apertura de salida hacia `<host_repositorio>:443` y `<host_api>:6443`, y la inclusión de ambos hosts en `no_proxy` si el proxy no debe interceptarlos. |
| La CA del repositorio de artefactos y la CA de la API del clúster están disponibles en el Execution Environment, instaladas en la imagen o montadas en solo lectura con `SSL_CERT_FILE`. Nunca desactives `validate_certs`. | `curl -sS -o /dev/null -w '%{http_code}\n' https://<host_repositorio>:443/` y `openssl s_client -connect <host_api>:6443 -verify_hostname <host_api> </dev/null \| grep 'Verify return code'` | ☐ Sí ☐ No | Al equipo de plataforma, la instalación o el montaje de ambas CA en el Execution Environment. |
| La credencial de solo lectura del repositorio de artefactos está configurada en AAP, cuando se usa `download_auth`. | `curl -sS -o /dev/null -w '%{http_code}\n' -u <usuario>:<password> <deploy_k8s_artifact_url>` debe responder `200`. | ☐ Sí ☐ No | Al equipo de AAP, una credencial de solo lectura del repositorio asociada al Job Template. |
| El token de la ServiceAccount con permisos mínimos está configurado en AAP. | `curl -sS -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer <token>" https://<host_api>:6443/apis` debe responder `200`. | ☐ Sí ☐ No | Al administrador del clúster, una ServiceAccount con permisos mínimos en el namespace de destino, y al equipo de AAP, su token como credencial del Job Template. |

<a id="manifiesto-renderizado"></a>
## Por qué el manifiesto llega renderizado

Con `deploy_k8s_render_manifests: false`, recibe manifiestos ya renderizados, generados en CI antes del despliegue. Ansible los valida y los aplica tal como llegan.

| Principio | Qué garantiza | Referencia |
| --- | --- | --- |
| Build once, deploy many | El mismo artefacto se promueve entre ambientes sin reconstruirse ni modificarse. | [The Twelve-Factor App: Build, release, run](https://12factor.net/build-release-run) |
| Inmutabilidad y auditabilidad | Lo revisado y aprobado es exactamente lo que se aplica. Los principios OpenGitOps exigen un estado declarativo, versionado e inmutable. | [Patrón de manifiestos renderizados](https://akuity.io/blog/the-rendered-manifests-pattern), [OpenGitOps](https://opengitops.dev/), [Principios OpenGitOps](https://github.com/open-gitops/documents/blob/main/PRINCIPLES.md) |
| Trazabilidad por SHA-256 | `deploy_k8s_artifact_sha256` identifica exactamente el paquete aplicado y permite verificar la integridad y la procedencia del artefacto. | [SLSA: Provenance](https://slsa.dev/spec/v1.0/provenance) |
| Reproducibilidad y rollback | Un rollback vuelve a un artefacto anterior exacto, identificado por su SHA-256. | [SLSA: Provenance](https://slsa.dev/spec/v1.0/provenance) |
| Idempotencia | Sin lógica de plantillas en el despliegue, aplicar el mismo paquete dos veces produce el mismo resultado, y los diffs y el dry-run comparan manifiestos finales. | [Principios OpenGitOps](https://github.com/open-gitops/documents/blob/main/PRINCIPLES.md) |
| Separación de responsabilidades | CI renderiza con overlays de kustomize o con `helm template` y publica el paquete; el despliegue solo lo valida y lo aplica. | [Kustomize](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/), [helm template](https://helm.sh/docs/helm/helm_template/) |

<a id="render-helm"></a>
## Renderizado opcional con Helm (k8s_ops.render_manifests)

El renderizado con Helm es un paso opcional integrado en el flujo de tareas del golden path de `deploy_k8s`, controlado por `deploy_k8s_render_manifests` (booleano obligatorio en las variables del entorno). Con `true`, la estrategia ejecuta la tarea atómica `k8s_ops.render_manifests` después de `archive_ops.extract` y entrega `renderizado/` a `k8s_ops.classify`. Con `false`, omite el paso y `classify` lee los manifiestos ya renderizados de `extraido/`.

<a id="render-transporte"></a>
### Transporte y contenido del paquete

Usa el mismo transporte: `deploy_k8s_artifact_url` y `deploy_k8s_artifact_sha256` de un `.tar.gz`, descargado con `file_ops` (`download` o `download_auth`) y extraído con `archive_ops` (`extract`).

| `deploy_k8s_render_manifests` | Contenido del `.tar.gz` | Entrada de `classify` |
| --- | --- | --- |
| `false` (manifiestos ya renderizados) | Manifiestos YAML finales. | Carpeta extraída. |
| `true` (renderizado con Helm) | Un único archivo de ambiente `values-<env>.yaml`. | Carpeta `renderizado/`. |

Con el switch activo, el paquete contiene solo archivos de valores; nunca valores mezclados con plantillas de manifiestos.

<a id="render-chart"></a>
### Golden Chart en `ansible-platform/`

El Golden Chart corporativo vive versionado dentro del mismo repositorio `ansible-platform/`, en `charts/k8s-app/`. Así el chart llega con la sincronización del proyecto en AAP, sin saltos de red adicionales en redes segmentadas, y cada versión de `ansible-platform/` fija la versión exacta del chart junto con los roles.

```text
ansible-platform/
├── charts/
│   └── k8s-app/
│       ├── Chart.yaml
│       ├── values.yaml
│       ├── values.schema.json
│       └── templates/
│           ├── _helpers.tpl
│           ├── serviceaccount.yaml
│           ├── configmap.yaml
│           ├── secret.yaml
│           ├── deployment.yaml
│           ├── service.yaml
│           ├── route.yaml
│           ├── hpa.yaml
│           ├── pdb.yaml
│           ├── networkpolicy.yaml
│           └── pvc.yaml
├── roles/
│   ├── k8s_ops/
│   │   └── tasks/
│   │       └── render_manifests.yml
│   └── deploy_k8s/
├── inventories/
├── playbooks/
└── vars/
```

| Archivo | Función |
| --- | --- |
| `Chart.yaml` | Nombre y versión semántica del chart. |
| `values.yaml` | Archivo vacío (`{}`). Todos los valores, incluidos imagen, réplicas, seguridad, probes, recursos y habilitadores, provienen de `values-<env>.yaml`. |
| `values.schema.json` | Contrato estricto que valida los valores combinados antes de renderizar. |
| `templates/_helpers.tpl` | Nombres, labels y reglas comunes. |

| Objeto en `templates/` | Disponibilidad |
| --- | --- |
| `ServiceAccount` | Base v1 |
| `ConfigMap` | Base v1 |
| `Secret` | Base v1 |
| `Deployment` | Base v1 |
| `Service` | Base v1 |
| `Route` | Base v1 |
| `HorizontalPodAutoscaler` | Base v1 |
| `PodDisruptionBudget` | `enabled` obligatorio en `values-<env>.yaml` |
| `NetworkPolicy` | `enabled` obligatorio en `values-<env>.yaml` |
| `PersistentVolumeClaim` | `enabled` obligatorio en `values-<env>.yaml` |

Los archivos de valores de la aplicación no se guardan en `charts/`; llegan dentro del paquete de cada despliegue.

<a id="render-clasificacion"></a>
### Tipos renderizados y su clasificación

El chart puede generar diez tipos de recurso. `k8s_ops.classify` los admite todos, más StatefulSet, que el chart no genera. Ingress no lo genera el chart ni lo admite `classify`. Cada tipo cae en un grupo; los grupos se aplican en este orden: `base`, `config`, `service`, `workload`, `hpa` y `route`.

| Tipo | Se activa con | Grupo | Rollout esperado |
| --- | --- | --- | --- |
| `ServiceAccount` | `serviceAccount.enabled` | `base` | No |
| `PersistentVolumeClaim` | `pvc.enabled` | `base` | No |
| `PodDisruptionBudget` | `pdb.enabled` | `base` | No |
| `NetworkPolicy` | `networkPolicy.enabled` | `base` | No |
| `ConfigMap` | `config.enabled` | `config` | No |
| `Secret` | `secret.enabled` | `config` | No |
| `Service` | `service.enabled` | `service` | No |
| `Deployment` | siempre | `workload` | Sí |
| `HorizontalPodAutoscaler` | `autoscaling.enabled` | `hpa` | No |
| `Route` | `route.enabled` (exige `Service`) | `route` | No |

El grupo `base` se aplica antes que la carga, para que la identidad y el almacenamiento existan cuando el Deployment los necesite. Pasa por la revisión de permisos (`serviceaccounts`, `persistentvolumeclaims`, `poddisruptionbudgets` y `networkpolicies`) y por el dry-run, pero no es una carga: solo el grupo `workload` entra en `rollout_status` y en los reinicios por cambio de configuración.

<a id="render-ejemplos"></a>
### Ejemplos completos con el render activado

El directorio `ansible-platform/examples/deploy-k8s-render/` contiene once casos con `deploy_k8s_render_manifests: true` y datos simulados: `01-deployment`, `02-deployment-service`, `03-service-route`, `04-configmap`, `05-secret`, `06-hpa`, `07-pdb`, `08-serviceaccount`, `09-networkpolicy`, `10-pvc` y `11-completo` (los diez tipos, en prod, con cuatro réplicas). Cada caso aporta tres piezas:

| Pieza | Ruta | Contenido |
| --- | --- | --- |
| Variables del playbook | `vars/<caso>.yml` | Todas las variables obligatorias, `deploy_k8s_manifest_kinds` con exactamente los tipos renderizados, credenciales con `lookup('secret', ...)` y el SHA-256 real del paquete. |
| Valores de render | `package/<caso>/values-<env>.yaml` | Valores completos del chart; van en la raíz del paquete. |
| Paquete | `artefactos/<caso>.tar.gz` | Paquete construido con `construir_paquetes.py`, que también escribe el SHA-256 en `vars/`. |

El chart no se duplica: el rol renderiza `playbook_dir/../charts/k8s-app`, es decir, `ansible-platform/charts/k8s-app`. Invocación de un caso, desde `ansible-platform`:

```sh
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/prod/hosts.yml --extra-vars @examples/deploy-k8s-render/vars/11-completo.yml
```

El Secret de los casos `05-secret` y `11-completo` se genera desde `secret.data`, que viaja dentro del paquete. El archivo versionado solo lleva referencias `secretref://...`; `construir_paquetes.py --resolver <valores.json> --salida <directorio>` las sustituye por el valor resuelto en una copia temporal, construye el paquete definitivo en `--salida` y muestra su SHA-256. `valores.json` es un objeto JSON `{"secretref://...": "valor"}` que vive fuera del repositorio (también se acepta por `DEPLOY_K8S_RESOLVER` y `DEPLOY_K8S_SALIDA`); la herramienta falla si alguna referencia queda sin resolver o si las rutas caen dentro del repositorio, y no modifica `artefactos/` ni `vars/`. Nunca guardes el valor real en el repositorio.

<a id="render-limitaciones"></a>
### Limitaciones del render

- **No es verificable con `--check`.** Con `deploy_k8s_render_manifests: true`, `helm_template` y la extracción del paquete no producen salida en check mode. Verifica con `--syntax-check`, `helm lint`, `helm template` y `kubeconform`, y con el dry-run server-side del rol.
- **El chart y `helm` deben existir en el Execution Environment**, donde se ejecuta localmente el host lógico de `k8s_deploy_targets`. La descarga, extracción, render y clasificación corren allí.
- **El PVC se crea, pero el chart no lo monta en el Deployment.** Los casos `10-pvc` y `11-completo` demuestran el render y la aplicación del PVC, no el consumo del volumen.
- **Recalcula el SHA-256 tras sustituir las referencias `secretref://`.** Al sustituirlas y volver a empaquetar cambia el `.tar.gz`: usa en `deploy_k8s_artifact_sha256` el SHA-256 del artefacto definitivo, el que cargas y que `construir_paquetes.py --resolver` muestra.

<a id="render-capas"></a>
### Capas de valores

`helm template` combina las capas en este orden; cada capa pisa los valores de la anterior:

1. `charts/k8s-app/values.yaml`: archivo vacío (`{}`).
2. `values-<env>.yaml`: valores del ambiente (`dev`, `qa`, `prod`) aportados por el paquete, incluidos `image.repository` e `image.tag`, con los que el chart compone la imagen del Deployment.

El resultado combinado se valida contra `values.schema.json` antes de generar los manifiestos.

<a id="render-implementacion"></a>
### Implementación en los roles atómicos

Implementa el renderizado en `roles/k8s_ops/tasks/render_manifests.yml` con el módulo nativo `kubernetes.core.helm_template`, sin scripts propios ni tareas `command` o `shell`, y declara sus parámetros en `meta/argument_specs.yml` de `k8s_ops`.

`deploy_k8s` crea el directorio `renderizado/` (modo `0700`) y ejecuta la tarea `Deploy_k8s | Renderizar manifiestos` después de extraer el artefacto y antes de `classify`, ambos solo cuando `deploy_k8s_render_manifests` es `true`:

```yaml
- name: Deploy_k8s | Renderizar manifiestos
  ansible.builtin.include_role:
    name: k8s_ops
    tasks_from: render_manifests
  vars:
    k8s_ops_chart_ref: "{{ playbook_dir }}/../charts/k8s-app"
    k8s_ops_values_files: ["{{ __deploy_k8s_dir }}/extraido/values-{{ deploy_k8s_environment }}.yaml"]
    k8s_ops_release_name: "{{ deploy_k8s_app_name }}"
    k8s_ops_release_namespace: "{{ deploy_k8s_namespace }}"
    k8s_ops_render_dir: "{{ __deploy_k8s_dir }}/renderizado"
  when: deploy_k8s_render_manifests | bool
```

```yaml
---
- name: K8s_ops | Verificar chart y archivos de valores
  ansible.builtin.stat:
    path: "{{ item }}"
  loop: "{{ [k8s_ops_chart_ref] + k8s_ops_values_files }}"
  register: __k8s_ops_render_inputs

- name: K8s_ops | Exigir entradas existentes
  ansible.builtin.assert:
    that: item.stat.exists
    fail_msg: "No existe: {{ item.item }}"
    quiet: true
  loop: "{{ __k8s_ops_render_inputs.results }}"

- name: K8s_ops | Renderizar chart
  kubernetes.core.helm_template:
    chart_ref: "{{ k8s_ops_chart_ref }}"
    values_files: "{{ k8s_ops_values_files }}"
    release_name: "{{ k8s_ops_release_name }}"
    release_namespace: "{{ k8s_ops_release_namespace }}"
    output_dir: "{{ k8s_ops_render_dir }}"
  no_log: true

- name: K8s_ops | Buscar manifiestos renderizados
  ansible.builtin.find:
    paths: "{{ k8s_ops_render_dir }}"
    patterns: ['*.yaml', '*.yml']
    recurse: true
  register: __k8s_ops_rendered

- name: K8s_ops | Calcular checksums de manifiestos
  ansible.builtin.stat:
    path: "{{ item }}"
    checksum_algorithm: sha256
  loop: "{{ __k8s_ops_rendered.files | map(attribute='path') | sort }}"
  register: k8s_ops_render_checksums
  no_log: true
```

El rol comprueba que existan el chart y el archivo de valores, renderiza con `helm_template` (con `no_log`), escribe los YAML finales en `renderizado/`, los busca, registra en `k8s_ops_render_checksums` el SHA-256 de cada manifiesto renderizado y entrega `renderizado/` a `classify`. Desde ahí el flujo es el mismo: `classify` → `check_access` → dry-run → `apply` → `rollback`.

<a id="helm-ee"></a>
### Binario Helm v3 en el Execution Environment

El binario Helm v3 solo es obligatorio cuando `deploy_k8s_render_manifests: true`. Instálalo al construir la imagen del Execution Environment, con versión fija y verificación de checksum SHA-256; nunca lo descargues durante la ejecución del job.

```yaml
# execution-environment.yml (fragmento)
additional_build_steps:
  append_final:
    - RUN set -eux; curl -fsSL -o /tmp/helm.tar.gz https://get.helm.sh/helm-v3.22.2-linux-amd64.tar.gz; echo "ceb5ab7ba9f8e973a79c23fe68b5932dbf4f943cb2de0679aaf54e68794a9ffd  /tmp/helm.tar.gz" | sha256sum -c -; tar -xzf /tmp/helm.tar.gz -C /tmp; install -m 0755 /tmp/linux-amd64/helm /usr/local/bin/helm; rm -rf /tmp/helm.tar.gz /tmp/linux-amd64; helm version --short
```

Este paso forma parte del `execution-environment.yml` completo de [La imagen](#ee-imagen), con la imagen base por digest y las versiones fijas de colecciones y bibliotecas, sin `latest`. Verifica la imagen construida, por digest:

```bash
podman run --rm "${EE_REF}" helm version --short
podman run --rm "${EE_REF}" ansible-doc kubernetes.core.helm_template
```

`helm version --short` debe mostrar la versión v3 fijada, y `ansible-doc` debe mostrar la documentación del módulo `kubernetes.core.helm_template`.

## Credenciales inyectadas

* El invocador resuelve la credencial externamente mediante el lookup o la credencial AAP y la inyecta en el mapa nombrado.
* `deploy_k8s` valida la referencia, el tipo y los campos requeridos antes de conectar. Si falta o es inválida, falla rápido; si el destino la rechaza, falla el despliegue.
* La rotación, la comprobación de vencimiento y la escritura corresponden al plano de ciclo de vida separado.

## Recuperación ante fallos

1. Guarda la tarea y el mensaje del fallo.
2. Revierte los objetos aplicados **en orden inverso** (`revert_guarded.yml` → `revert.yml`): si el objeto existía previamente, reaplica su estado previo limpio; si era nuevo, lo borra. Se usa `k8s_ops/apply` con `k8s_ops_force_conflicts: true`.
3. Resultado: `rollback` si se restauró todo; `rollback_fallido` si algún objeto no se pudo restaurar. Si no se había aplicado nada, queda `fallido`.
4. Termina con `fail` indicando tarea, mensaje y resultado. Si falló **antes** de aplicar objetos (por ejemplo, al validar, al clasificar o en el dry-run) no hay objetos que revertir.
5. Si falla `lock_ops.renew` porque otra corrida tomó el lock, no revierte: otra corrida puede estar desplegando la misma aplicación y revertir pisaría sus objetos. El resultado queda `fallido` y el registro marca el nodo como `incierto`.

## Cierre de la ejecución

1. Publica `deploy_k8s_result`.
2. Borra el directorio temporal (`file_ops/delete`). Si la limpieza falla solo avisa.
3. Cierra el registro (`deploy_record/finish`) y suelta el lock (`lock_ops/release`), que solo se suelta si sigue siendo de esta corrida. Si el cierre falla, igual intenta soltar el lock y falla.

## Gestión de secretos

El Golden Path usa un mismo gestor de secretos en dos planos con permisos distintos:

- **Plano de inyección (lectura en el borde):** el lookup `secret` en Ansible Core o la credencial externa del orquestador resuelven el valor y lo inyectan en el mapa `deploy_k8s_credentials`. Solo lectura.
- **Plano de ciclo de vida (escritura y rotación):** una estrategia separada escribe, rota y audita vencimientos con `secrets_ops`. `deploy_k8s` nunca escribe en el gestor.

Ambos planos corren dentro del Execution Environment: la imagen aporta las herramientas y el entorno aporta la configuración de red y CA; nunca llegan valores secretos en la imagen ni en Git.

<a id="lectura-varias-credenciales"></a>
### Resolución de varias credenciales

Declara en `deploy_k8s_credentials` las credenciales necesarias para el clúster y el repositorio. Resuelve cada valor con `lookup('secret', ...)` en Ansible Core o mediante una credencial externa del orquestador en AAP. Protege su salida con `no_log: true`.

```yaml
deploy_k8s_artifact_credential_ref: repositorio
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
  repositorio:
    type: basic
    username: "{{ lookup('secret', 'artifacts/repo-user') }}"
    password: "{{ lookup('secret', 'artifacts/repo-password') }}"
```

`file_ops.download_auth` consume las credenciales del repositorio y `k8s_ops.connect` consume la credencial del clúster.

<a id="validacion-credenciales"></a>
### Validación de credenciales y diagnóstico

El rol valida el nombre, tipo, compatibilidad y campos requeridos de las credenciales usadas antes de conectar. El proveedor externo informa los fallos de resolución; una estrategia separada gestiona los vencimientos con `secrets_ops` cuando corresponda.

| Situación | Acción |
| --- | --- |
| Credencial requerida ausente | Revisa el lookup o la inyección de AAP y el método de autenticación. |
| Credencial rechazada | Verifica permisos y rotación en el proveedor externo. |
| Token próximo a vencer | Gestiona la renovación y la escritura en el gestor de secretos mediante una estrategia separada. |

### Lectura y escritura: responsabilidades distintas

**Lectura (plano de inyección)** es de solo lectura en el borde: `plugins/lookup/secret.py` o `secrets_ops` con `tasks_from: read` consultan el backend por HTTPS con la identidad de la aplicación y, cuando se configura mTLS, con `client_cert` y `client_key`. El backend es un proveedor central de credenciales, un gestor de secretos compatible con KV v2 o variables de entorno.

**Escritura y rotación (plano de ciclo de vida)** pertenece únicamente a la estrategia separada. La API de administración del gestor abre sesión, busca exactamente una entrada, ejecuta la operación y cierra la sesión en `always`. Para rotación gestionada por el gestor, `secrets_ops` con `tasks_from: rotate` solicita el cambio de la credencial, con cambio de grupo opcional. Para actualizar una credencial renovada externamente, `secrets_ops` con `tasks_from: write` actualiza el valor de la entrada.

### Idea en una frase

Resuelve las credenciales mediante el lookup o AAP. Una estrategia de ciclo de vida separada puede escribir un token renovado en su entrada de origen.

**Lectura**

* Usa el lookup `secret` en Ansible Core o la credencial externa del orquestador en AAP.
* Autenticación de la aplicación: identidad de aplicación o token con permiso de solo lectura sobre las rutas necesarias, más las restricciones que configure el gestor y, recomendado, **certificado de cliente / mTLS**.
* Consulta exacta: la ruta del secreto, por ejemplo `cluster/ocp-dev/sa-deploy-app-demo`. El valor del secreto es el campo de la entrada; indica `field` cuando la entrada guarda varios.

**Escritura del token**

1. Iniciar sesión con la API de administración (`auth_type` con uno de los métodos que admita el gestor).
2. Buscar la entrada con `ansible.builtin.uri` (exige **exactamente una** coincidencia).
3. Actualizar el valor de la entrada con la API.
4. **Cerrar sesión siempre** (logoff en `always`).
5. **Nunca crea cuentas:** si la entrada no existe, falla.

Se usa **una entrada del gestor por cada clave**: una entrada guarda un solo secreto. Así, escribir una clave nunca toca a sus vecinas.

### Opciones del backend de escritura (`secrets_ops_backend_options.<backend>`)

**Tabla: Opciones del backend de escritura**

| Opción | Para | ¿Obligatoria? | Qué es | Regla |
| --- | --- | --- | --- | --- |
| `validate_certs` | Escritura | Sí | Verificar el certificado TLS | Booleano obligatorio. |
| `timeout` | Escritura | Sí | Tiempo de espera en segundos | Entero de 1 a 300. |
| `api_url` | Escritura | Sí | URL de la API de administración del gestor | Usa HTTPS. |
| `username_env` | Escritura | Sí (escritura) | **Nombre** de la variable de entorno que trae el usuario de administración | Patrón `^[A-Z_][A-Z0-9_]*$`. Es el nombre de la variable, no el usuario. |
| `password_env` | Escritura | Sí (escritura) | **Nombre** de la variable de entorno que trae la contraseña de administración | Igual. La contraseña llega por el entorno, nunca en el YAML. |
| `auth_type` | Escritura | Sí | Método de login en el gestor | Uno de los métodos que admita el gestor. `ldap` y `radius` (sin distinguir mayúsculas) se normalizan a `LDAP` y `RADIUS` al escribir y al rotar; otro método se envía tal cual. |
| `concurrent_session` | Escritura | Sí | Permite sesión concurrente | Booleano explícito. |

* `write` exige `api_url`, `username_env`, `password_env`, `auth_type`, `concurrent_session`, `validate_certs` y `timeout`.
* Ninguna opción lleva valores secretos. La CA corporativa se instala en el almacén de confianza de la imagen del EE o se usa `SSL_CERT_FILE` del entorno (los módulos no tienen `ca_path`).
* Si el gestor no responde, la escritura falla.

### Formato de las rutas de secretos

Cada entrada de `secrets_map` tiene `path` y, si hace falta, `backends.<backend>`. Usa rutas jerárquicas `<ámbito>/<entorno>/<nombre>`, en minúsculas y sin espacios ni `;`, `+`, `&` o `%`. Los segmentos deben ser valores no vacíos. En un gestor compatible con KV v2 la ruta es relativa al mount; si la ruta guarda varias claves, indica `field`.

```text
cluster/ocp-dev/sa-deploy-app-demo
artifacts/repo-user
artifacts/repo-password
```

### Qué pasa con los errores (resumen del diseño)

**Tabla: Qué pasa con los errores (resumen del diseño)**

| Situación | Lectura | Escritura |
| --- | --- | --- |
| Encontrado | Se resuelve | Se actualiza |
| No existe (404) | Falla con `ERR_SECRET_MISSING` | Falla: la entrada no existe o falta el permiso de listado. No se crea. |
| Caído (sin conexión, timeout, 5xx) | Falla | Falla |
| Credencial, identidad de aplicación, certificado o permiso inválido (400, 401, 403) | Falla en el acto | Falla |

### Variables de entorno que se necesitan

**Tabla: Variables de entorno que se necesitan**

| Variable de entorno | Contenido | Cuándo |
| --- | --- | --- |
| `ANSIBLE_SECRET_BACKEND` y las variables `ANSIBLE_SECRET_*` del backend elegido | Selección del backend, URL, identidad de la aplicación y, si aplica, rutas del certificado y la clave de cliente; sin usuario ni contraseña de administración. | Lectura |
| La que nombre `username_env`, p. ej. `SECRETS_ADMIN_USERNAME` | Usuario de administración del gestor (valor ficticio: `usuario-ficticio`) | Escritura del token |
| La que nombre `password_env`, p. ej. `SECRETS_ADMIN_PASSWORD` | Contraseña de administración del gestor (valor ficticio: `<PASSWORD>`) | Escritura del token |

Llegan como **variables de entorno** inyectadas por la credencial del Job Template o por `environment-variables.pass` de `ansible-navigator`; nunca en el YAML ni en el JSON.

### Checklist: qué pedirle al equipo del gestor de secretos

* ☐ URL del backend de lectura y de la API de administración (HTTPS), y la **CA corporativa** para instalarla en la imagen del EE.
* ☐ **Identidad de aplicación** creada y autorizada sobre las rutas necesarias, con permiso de solo lectura; restricciones por máquina, usuario del sistema y certificado de cliente.
* ☐ **Certificado de cliente** (y su clave) para mTLS, si se usa.
* ☐ **Rutas y nombres de las entradas** (una por clave: token, CA…).
* ☐ Solicita para el usuario de administración de la estrategia separada permiso de actualización exclusivamente sobre la entrada del token.
* ☐ Configura la rotación en el gestor o en un Job Template separado de mantenimiento de credenciales.
* ☐ Red: el Execution Environment debe alcanzar el backend de lectura y la API de administración por HTTPS.

### Rotación de credenciales

Una estrategia separada puede renovar el token próximo a vencer y actualizar su entrada de origen en el gestor. Configura la rotación en el propio gestor o en un Job Template separado.

Un gestor puede recortar espacios al inicio y al final del valor al actualizarlo, por lo que el adaptador rechaza valores con esos espacios. Todo lo que toca valores o credenciales lleva `no_log: true`.

### Plano de ciclo de vida de secretos (`strategy_secrets_lifecycle`)

El playbook delgado `playbooks/secrets-lifecycle.yml` ejecuta el rol estratégico `roles/strategy_secrets_lifecycle`: preflight, procesamiento en `block`, manejo de errores en `rescue` y limpieza y publicación del informe en `always`. El archivo `vars/secrets-lifecycle/example-multivault.yml` muestra la configuración de varios gestores y secretos. Consulta [Comandos de ejecución](#ee-comandos).

* `mode: audit` audita N secretos de N gestores (proveedor central de credenciales, gestor compatible con KV v2 y variables de entorno) sin mutar secretos. Genera `strategy_secrets_lifecycle_report` con estado por secreto `valid`, `expiring`, `expired` o `expiry_unknown` y `days_remaining`, sin valores secretos. Puede fallar al finalizar si hay vencidos y `strategy_secrets_lifecycle_fail_on_expired` está activado.
* `mode: rotate` procesa los secretos próximos a vencer o vencidos, o aquellos con `force_rotate: true`, siempre que su estrategia no sea `none`. `rotation_strategy: vault_managed` solicita al gestor la operación de cambio de la credencial; `rotation_strategy: renew_and_write` toma la credencial renovada externamente de la variable indicada por `renew_env` y la escribe en el gestor mediante la API de actualización de valor.

<a id="adaptador-secretos"></a>
## Adaptador de secretos (lookup plugin secret)

El lookup resuelve cada credencial cuando Ansible evalúa la variable que la necesita, sin acoplar `deploy_k8s` a un gestor. Frente a un rol previo que carga todos los secretos al inicio y los guarda con `set_fact`, el lookup evalúa cada credencial de forma diferida (just-in-time), solo cuando la tarea que la usa la necesita, registra el valor para enmascararlo en la salida y no obliga a encadenar roles ni a pasar credenciales entre ellos. Permite evaluación diferida y registra cada valor para enmascararlo cuando `register_secret` está disponible. No elimina la necesidad de `no_log`: con ansible-core anterior a 2.19 el plugin continúa sin registrar el valor, por lo que las tareas que lo manipulan deben proteger su salida.

La lectura es responsabilidad del lookup en Ansible Core o de una credencial externa del orquestador en AAP. Una estrategia separada usa `secrets_ops` para escritura, rotación y comprobación de vencimiento con `secrets_ops_warn_before_days`; el lookup no escribe ni valida vencimientos.

### Archivos y flujo

```text
ansible-platform/
├── ansible.cfg
├── ansible-navigator.yml
├── plugins/lookup/secret.py
├── plugins/lookup/README.md
├── vars/deploy-k8s/dev.yml
└── roles/deploy_k8s/
    ├── meta/argument_specs.yml
    └── tasks/
```

Dentro del contenedor del EE, con el directorio del proyecto como directorio de trabajo, Ansible encuentra el adaptador por esta configuración de `ansible.cfg`:

```ini
[defaults]
lookup_plugins = ./plugins/lookup
```

`LookupModule.run` selecciona `backend=` o `ANSIBLE_SECRET_BACKEND` y despacha mediante el registro `ADAPTERS`. Cada adaptador se registra con `register_adapter(name, handler)`; cada handler resuelve el valor, el lookup lo registra si `register_secret` está disponible y devuelve la lista. El siguiente fragmento reproduce el código; la implementación completa está en `plugins/lookup/secret.py`:

```python
class LookupModule(LookupBase):
    """Resolve each term using the chosen backend."""

    def run(self, terms: list[str], variables: Any = None, **kwargs: Any) -> list[str]:
        if hasattr(self, "_load_name"):
            self.set_options(var_options=variables, direct=kwargs)
        backend = option(kwargs, "backend", "ANSIBLE_SECRET_BACKEND")
        if backend not in ADAPTERS:
            raise AnsibleLookupError("Backend ausente o no soportado")
        values = []
        for term in terms:
            if not isinstance(term, str) or not term:
                raise AnsibleLookupError("La ruta del secreto debe ser texto no vacío")
            value = ADAPTERS[backend](term, kwargs)
            if register_secret is not None:
                register_secret(value)
            values.append(value)
        return values
```

Los argumentos explícitos prevalecen sobre las variables de entorno. Las variables `ANSIBLE_SECRET_*` seleccionan y configuran el gestor; los secretos solicitados viajan desde él por HTTPS, con mTLS cuando se configura, a la memoria del proceso. Los tokens de acceso al gestor son credenciales y deben protegerse.

| Parámetro | Variable de entorno | Uso |
| --- | --- | --- |
| `backend` | `ANSIBLE_SECRET_BACKEND` | Backend registrado: proveedor central de credenciales, gestor de secretos compatible con KV v2 o variables de entorno. |
| `field` | `ANSIBLE_SECRET_FIELD` | Campo de la respuesta; el proveedor central devuelve su campo de contenido por defecto. KV usa la única clave o `value`; si hay varias sin `value`, exige `field`. |
| Proveedor central de credenciales | Variables `ANSIBLE_SECRET_*` del backend | URL, identidad de la aplicación, motivo de acceso opcional, certificado y clave de cliente para mTLS, CA, verificación TLS y espera. |
| `addr`, `token`, `namespace` | Variables de dirección, token y namespace del gestor KV | Conexión y autenticación KV. |
| `mount`, `ca_cert`, `verify_ssl`, `timeout` | `ANSIBLE_SECRET_KV_MOUNT`, `ANSIBLE_SECRET_KV_CA_CERT`, `ANSIBLE_SECRET_KV_VERIFY_SSL`, `ANSIBLE_SECRET_KV_TIMEOUT` | Mount KV v2 (por defecto `secret`), CA, verificación TLS y espera. |

La verificación TLS está activa por defecto y el timeout predeterminado es 30 segundos. El término del lookup es la ruta del secreto; en KV es relativa al mount.

### Varios gestores y nuevos adaptadores

Para conectar el proveedor central de credenciales, configura `ANSIBLE_SECRET_BACKEND` y las variables `ANSIBLE_SECRET_*` de URL e identidad de la aplicación; añade las de certificado y clave de cliente cuando se use mTLS. Todas llegan al contenedor por `environment-variables.pass` de [`ansible-navigator.yml`](#ee-configuracion).

`vars/deploy-k8s/example-multivault.yml` combina en una sola ejecución el clúster desde el backend predeterminado y las credenciales de artefactos desde otro backend, seleccionado por lookup con `backend=`. Así no hay que modificar `deploy_k8s`.

Para añadir mañana un gestor, por ejemplo un gestor de secretos de una nube pública:

1. Implementa en `plugins/lookup/secret.py` un handler que reciba la ruta y las opciones, valide sus entradas y resuelva el valor.
2. Regístralo con `register_adapter(name, handler)` y documenta y prueba sus opciones y errores.
3. Si necesita ciclo de vida, añade las tareas del backend en `roles/secrets_ops/tasks/backends/<backend>.yml` y su contrato en `roles/secrets_ops/meta/argument_specs.yml`, con las pruebas correspondientes. Conserva las interfaces de `secrets_ops`: no es necesario tocar `deploy_k8s` ni `strategy_secrets_lifecycle`.

### Ansible Core con un gestor de secretos

El nodo de control o el pipeline define el entorno y `ansible-navigator` lo pasa al contenedor del EE. Sustituye los ejemplos por los valores autorizados:

```bash
export ANSIBLE_SECRET_BACKEND="<identificador-del-backend>"
# Variables ANSIBLE_SECRET_* del backend elegido: URL, identidad de la aplicación y certificados.
# El token de acceso al gestor debe estar ya inyectado de forma segura, nunca en Git ni en la línea de comandos.
```

En `vars/deploy-k8s/dev.yml`, conserva las demás entradas y usa:

```yaml
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
```

Cuando la ruta guarda varias claves, selecciona una con `field`:

```yaml
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'apps/demo/deploy', field='token') }}"
```

```bash
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --extra-vars @vars/deploy-k8s/dev.yml
```

### AAP con credencial externa

En AAP configura una credencial del tipo de búsqueda externa que corresponda al gestor de secretos corporativo y vincula su resultado a un campo de entrada de una credencial del Job Template. Configura la plantilla para inyectar el mapa `deploy_k8s_credentials` con `cluster.type: bearer` y el token resuelto en `cluster.token`; la integración debe configurarla el administrador. Un survey puede recoger datos no sensibles como aplicación y namespace; no debe solicitar el token en texto. Las demás extra vars mantienen el contrato habitual, por ejemplo:

```yaml
deploy_k8s_namespace: demo
deploy_k8s_connectivity_timeout: 30
# La credencial configurada inyecta deploy_k8s_credentials.cluster.token.
```

El rol recibe `deploy_k8s_credentials.cluster.token` igual que en CLI y no necesita cambios. Evita definir en el Job Template una segunda entrada que sobrescriba el diccionario inyectado; verifica la precedencia y la plantilla de inyección en tu instalación de AAP.

## Ejemplo de ejecución del playbook deploy-k8s

Consulta [Ejecutar el playbook](#ejecutar-el-playbook) para la llamada y el archivo completo.

El Golden Path tiene un único playbook, `playbooks/deploy-k8s.yml`, que despliega cualquier combinación de objetos de Kubernetes, con o sin renderizado Helm. Organiza los archivos así. El playbook publicado recibe las variables de un solo archivo del entorno mediante extra_vars, sin definirlas dentro del playbook.

```text
inventories/dev/hosts.yml
inventories/dev/group_vars/k8s_deploy_targets.yml
vars/deploy-k8s/dev.yml
playbooks/deploy-k8s.yml
```

Elige el ambiente solo con `-i inventories/<ambiente>/hosts.yml` o el inventario del Job Template. El playbook fija el grupo `k8s_deploy_targets`: la guarda y las pre_tasks exigen un solo host y las pre_tasks comparan `k8s_inventory_environment` con `deploy_k8s_environment` antes de resolver credenciales. No comparan URL ni namespace porque los ejemplos de un mismo ambiente usan valores distintos. La URL de la API, el namespace y la referencia de credencial del inventario son datos de referencia del ambiente para su revisión y auditoría; el despliegue usa las variables deploy_k8s_*. La referencia de credencial nunca lleva valores.

Contenido de `inventories/dev/hosts.yml`:

```yaml
---
# Inventario del ambiente dev: un host lógico por clúster, con conexión local desde el Execution Environment.
all:
  children:
    k8s_deploy_targets:
      hosts:
        k8s-dev:
          ansible_connection: local
          ansible_python_interpreter: "{{ ansible_playbook_python }}"
```

Contenido de `inventories/dev/group_vars/k8s_deploy_targets.yml`:

```yaml
---
k8s_inventory_environment: dev
k8s_inventory_api_url: https://api.example.com:6443
k8s_inventory_namespace: demo
k8s_inventory_credential_ref: cluster/ocp-dev/sa-deploy-app-demo
```

El Execution Environment: la imagen y su configuración vienen del repositorio (consulta [En el repositorio: `ansible.cfg` y `ansible-navigator.yml`](#ee-configuracion)). Para resolver mediante el lookup, el entorno inyecta las variables `ANSIBLE_SECRET_*` del backend y, si el backend exige mTLS, el certificado y la clave en `/run/secrets/client.crt` y `/run/secrets/client.key`. Monta la CA corporativa y configura `SSL_CERT_FILE`, `https_proxy` y `no_proxy` según la red. La escritura en el gestor requiere credenciales adicionales solo en la estrategia separada de ciclo de vida. Fragmento de `ansible-navigator.yml` con los montajes de solo lectura y las variables que se pasan:

```yaml
# ansible-navigator.yml (fragmento)
ansible-navigator:
  execution-environment:
    environment-variables:
      pass:
        - ANSIBLE_SECRET_BACKEND
        - ANSIBLE_SECRET_FIELD
        # Gestor compatible con KV v2.
        - ANSIBLE_SECRET_KV_ADDR
        - ANSIBLE_SECRET_KV_TOKEN
        - ANSIBLE_SECRET_KV_NAMESPACE
        - ANSIBLE_SECRET_KV_MOUNT
        - ANSIBLE_SECRET_KV_CA_CERT
        - ANSIBLE_SECRET_KV_VERIFY_SSL
        - ANSIBLE_SECRET_KV_TIMEOUT
        # Proveedor central de credenciales.
        - ANSIBLE_SECRET_CENTRAL_URL
        - ANSIBLE_SECRET_CENTRAL_APP_ID
        - ANSIBLE_SECRET_CENTRAL_CA_CERT
        - ANSIBLE_SECRET_CENTRAL_VERIFY_SSL
        - ANSIBLE_SECRET_CENTRAL_CLIENT_CERT
        - ANSIBLE_SECRET_CENTRAL_CLIENT_KEY
        - ANSIBLE_SECRET_CENTRAL_REASON
        - ANSIBLE_SECRET_CENTRAL_TIMEOUT
        # Si el backend env lee otras variables, agrégalas aquí por su nombre.
        - https_proxy
        - no_proxy
      set:
        SSL_CERT_FILE: /etc/pki/ca-trust/corporate-ca.pem
    volume-mounts:
      - src: /etc/pki/ca-trust/source/anchors/corporate-ca.pem
        dest: /etc/pki/ca-trust/corporate-ca.pem
        options: ro
      - src: /run/secrets/golden-path/client.crt
        dest: /run/secrets/client.crt
        options: ro
      - src: /run/secrets/golden-path/client.key
        dest: /run/secrets/client.key
        options: ro
```

Proporciona los valores mediante el entorno o la credencial de AAP, sin valores reales en archivos versionados. En AAP, selecciona este inventario, proyecto y Execution Environment en el Job Template; el EE es el mismo digest de `ansible-navigator.yml`. Dentro del contenedor, la ejecución equivalente es `ansible-playbook`, con el mismo entorno, dependencias y montajes.

### Caso 1: con renderizado (Helm)

El paquete de repositorio de artefactos contiene un único archivo de ambiente `values-dev.yaml`. El archivo activa `deploy_k8s_render_manifests: true`; en el paso 6, `k8s_ops.render_manifests` ejecuta `helm template` con `charts/k8s-app` y genera el YAML multi-documento que valida el paso 7. Declara exactamente los kinds renderizados: un kind extra o faltante detiene la ejecución antes de consultar o aplicar objetos en el clúster. Sustituye el checksum de ejemplo de cada caso por el SHA-256 real del paquete.

#### 1A. Solo Deployment

En `vars/deploy-k8s/dev.yml`, cambia estas líneas y conserva las demás:

```yaml
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- Deployment
deploy_k8s_render_manifests: true
deploy_k8s_restart_after_config: false
```

Contenido completo de `values-dev.yaml`:

```yaml
automountServiceAccountToken: false
autoscaling:
  enabled: false
  maxReplicas: 5
  minReplicas: 2
  targetCPUUtilizationPercentage: 80
config:
  enabled: false
image:
  pullPolicy: IfNotPresent
  repository: nginx
  tag: 1.0.0
networkPolicy:
  enabled: false
  ingress: []
pdb:
  enabled: false
  minAvailable: 1
probes:
  liveness:
    httpGet:
      path: /health
      port: http
    initialDelaySeconds: 10
  readiness:
    httpGet:
      path: /ready
      port: http
    initialDelaySeconds: 5
pvc:
  accessModes:
  - ReadWriteOnce
  enabled: false
  size: 1Gi
replicaCount: 2
resources:
  limits:
    cpu: 500m
    memory: 512Mi
  requests:
    cpu: 100m
    memory: 128Mi
route:
  enabled: false
  host: ''
secret:
  data: {}
  enabled: false
securityContext:
  allowPrivilegeEscalation: false
  capabilities:
    drop:
    - ALL
  readOnlyRootFilesystem: true
  runAsNonRoot: true
service:
  enabled: false
  port: 8080
serviceAccount:
  enabled: false
```

YAML renderizado por `helm template`:

```yaml
---
# Source: k8s-app/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: app-demo
      app.kubernetes.io/instance: app-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: app-demo
        app.kubernetes.io/instance: app-demo
    spec:
      automountServiceAccountToken: false
      containers:
        - name: app-demo
          image: "nginx:1.0.0"
          imagePullPolicy: IfNotPresent
          ports:
            - name: http
              containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
              - ALL
            readOnlyRootFilesystem: true
            runAsNonRoot: true
          livenessProbe:
            httpGet:
              path: /health
              port: http
            initialDelaySeconds: 10
          readinessProbe:
            httpGet:
              path: /ready
              port: http
            initialDelaySeconds: 5
          resources:
            limits:
              cpu: 500m
              memory: 512Mi
            requests:
              cpu: 100m
              memory: 128Mi
```

Ejecuta la llamada estándar; la imagen por digest y el modo `stdout` salen de `ansible-navigator.yml` (consulta [Comandos de ejecución](#ee-comandos)):

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --extra-vars @vars/deploy-k8s/dev.yml
```

Dentro del contenedor del EE (por ejemplo en AAP), el equivalente es `ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml`.


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- Deployment
deploy_k8s_restart_after_config: false
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
deploy_k8s_lock:
  backend: lease
  name: app-demo-deploy
  namespace: demo
  lease_duration_seconds: 900
  holder: "job-{{ awx_job_id | default('manual') }}"
deploy_k8s_record:
  backend: configmap
  namespace: demo
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_render_manifests: true
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
```

```text
awx job_templates launch <id> --extra_vars @aap-vars.yml
POST /api/controller/v2/job_templates/<id>/launch/
```

Cuerpo JSON de la API:

```json
{
  "extra_vars": {
    "deploy_k8s_app_name": "app-demo",
    "deploy_k8s_namespace": "demo",
    "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo/1.4.2/values.tar.gz",
    "deploy_k8s_artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "deploy_k8s_manifest_kinds": [
      "Deployment"
    ],
    "deploy_k8s_restart_after_config": false,
    "deploy_k8s_cluster": {
      "name": "demo",
      "flavor": "openshift",
      "api_url": "https://api.example.com:6443",
      "auth": "token",
      "credential_ref": "cluster"
    },
    "deploy_k8s_connectivity_timeout": 30,
    "deploy_k8s_credentials": {
      "cluster": {
        "type": "bearer",
        "token": "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
      }
    },
    "deploy_k8s_lock": {
      "backend": "lease",
      "name": "app-demo-deploy",
      "namespace": "demo",
      "lease_duration_seconds": 900,
      "holder": "job-{{ awx_job_id }}"
    },
    "deploy_k8s_record": {
      "backend": "configmap",
      "namespace": "demo"
    },
    "deploy_k8s_environment": "dev",
    "deploy_k8s_stack": "deploy-k8s",
    "deploy_k8s_strategy": "rolling",
    "deploy_k8s_render_manifests": true,
    "deploy_k8s_restart_targets": [],
    "deploy_k8s_work_dir": "/tmp",
    "deploy_k8s_wait_timeout": 600
  }
}
```


#### 1B. ConfigMap + Deployment + Route

En `vars/deploy-k8s/dev.yml`, cambia estas líneas y conserva las demás:

```yaml
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- ConfigMap
- Deployment
- Route
deploy_k8s_render_manifests: true
deploy_k8s_restart_after_config: true
```

Contenido completo de `values-dev.yaml`:

```yaml
automountServiceAccountToken: false
autoscaling:
  enabled: false
  maxReplicas: 5
  minReplicas: 2
  targetCPUUtilizationPercentage: 80
config:
  enabled: true
image:
  pullPolicy: IfNotPresent
  repository: nginx
  tag: 1.0.0
networkPolicy:
  enabled: false
  ingress: []
pdb:
  enabled: false
  minAvailable: 1
probes:
  liveness:
    httpGet:
      path: /health
      port: http
    initialDelaySeconds: 10
  readiness:
    httpGet:
      path: /ready
      port: http
    initialDelaySeconds: 5
pvc:
  accessModes:
  - ReadWriteOnce
  enabled: false
  size: 1Gi
replicaCount: 2
resources:
  limits:
    cpu: 500m
    memory: 512Mi
  requests:
    cpu: 100m
    memory: 128Mi
route:
  enabled: true
  host: app-demo.apps.example.com
secret:
  data: {}
  enabled: false
securityContext:
  allowPrivilegeEscalation: false
  capabilities:
    drop:
    - ALL
  readOnlyRootFilesystem: true
  runAsNonRoot: true
service:
  enabled: false
  port: 8080
serviceAccount:
  enabled: false
```

YAML renderizado por `helm template`:

```yaml
---
# Source: k8s-app/templates/configmap.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
data:
---
# Source: k8s-app/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: app-demo
      app.kubernetes.io/instance: app-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: app-demo
        app.kubernetes.io/instance: app-demo
    spec:
      automountServiceAccountToken: false
      containers:
        - name: app-demo
          image: "nginx:1.0.0"
          imagePullPolicy: IfNotPresent
          ports:
            - name: http
              containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
              - ALL
            readOnlyRootFilesystem: true
            runAsNonRoot: true
          livenessProbe:
            httpGet:
              path: /health
              port: http
            initialDelaySeconds: 10
          readinessProbe:
            httpGet:
              path: /ready
              port: http
            initialDelaySeconds: 5
          resources:
            limits:
              cpu: 500m
              memory: 512Mi
            requests:
              cpu: 100m
              memory: 128Mi
---
# Source: k8s-app/templates/route.yaml
apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  host: "app-demo.apps.example.com"
  to:
    kind: Service
    name: app-demo
  port:
    targetPort: 8080
```

Ejecuta la llamada estándar; la imagen por digest y el modo `stdout` salen de `ansible-navigator.yml` (consulta [Comandos de ejecución](#ee-comandos)):

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --extra-vars @vars/deploy-k8s/dev.yml
```

Dentro del contenedor del EE (por ejemplo en AAP), el equivalente es `ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml`.


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- ConfigMap
- Deployment
- Route
deploy_k8s_restart_after_config: true
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
deploy_k8s_lock:
  backend: lease
  name: app-demo-deploy
  namespace: demo
  lease_duration_seconds: 900
  holder: "job-{{ awx_job_id | default('manual') }}"
deploy_k8s_record:
  backend: configmap
  namespace: demo
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_render_manifests: true
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
```

```text
awx job_templates launch <id> --extra_vars @aap-vars.yml
POST /api/controller/v2/job_templates/<id>/launch/
```

Cuerpo JSON de la API:

```json
{
  "extra_vars": {
    "deploy_k8s_app_name": "app-demo",
    "deploy_k8s_namespace": "demo",
    "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo/1.4.2/values.tar.gz",
    "deploy_k8s_artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "deploy_k8s_manifest_kinds": [
      "ConfigMap",
      "Deployment",
      "Route"
    ],
    "deploy_k8s_restart_after_config": true,
    "deploy_k8s_cluster": {
      "name": "demo",
      "flavor": "openshift",
      "api_url": "https://api.example.com:6443",
      "auth": "token",
      "credential_ref": "cluster"
    },
    "deploy_k8s_connectivity_timeout": 30,
    "deploy_k8s_credentials": {
      "cluster": {
        "type": "bearer",
        "token": "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
      }
    },
    "deploy_k8s_lock": {
      "backend": "lease",
      "name": "app-demo-deploy",
      "namespace": "demo",
      "lease_duration_seconds": 900,
      "holder": "job-{{ awx_job_id }}"
    },
    "deploy_k8s_record": {
      "backend": "configmap",
      "namespace": "demo"
    },
    "deploy_k8s_environment": "dev",
    "deploy_k8s_stack": "deploy-k8s",
    "deploy_k8s_strategy": "rolling",
    "deploy_k8s_render_manifests": true,
    "deploy_k8s_restart_targets": [],
    "deploy_k8s_work_dir": "/tmp",
    "deploy_k8s_wait_timeout": 600
  }
}
```


#### 1C. Completo

En `vars/deploy-k8s/dev.yml`, cambia estas líneas y conserva las demás:

```yaml
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- ConfigMap
- Deployment
- Service
- Route
- HorizontalPodAutoscaler
deploy_k8s_render_manifests: true
deploy_k8s_restart_after_config: false
```

Contenido completo de `values-dev.yaml`:

```yaml
automountServiceAccountToken: false
autoscaling:
  enabled: true
  maxReplicas: 5
  minReplicas: 2
  targetCPUUtilizationPercentage: 80
config:
  enabled: true
image:
  pullPolicy: IfNotPresent
  repository: nginx
  tag: 1.0.0
networkPolicy:
  enabled: false
  ingress: []
pdb:
  enabled: false
  minAvailable: 1
probes:
  liveness:
    httpGet:
      path: /health
      port: http
    initialDelaySeconds: 10
  readiness:
    httpGet:
      path: /ready
      port: http
    initialDelaySeconds: 5
pvc:
  accessModes:
  - ReadWriteOnce
  enabled: false
  size: 1Gi
replicaCount: 2
resources:
  limits:
    cpu: 500m
    memory: 512Mi
  requests:
    cpu: 100m
    memory: 128Mi
route:
  enabled: true
  host: app-demo.apps.example.com
secret:
  data: {}
  enabled: false
securityContext:
  allowPrivilegeEscalation: false
  capabilities:
    drop:
    - ALL
  readOnlyRootFilesystem: true
  runAsNonRoot: true
service:
  enabled: true
  port: 8080
serviceAccount:
  enabled: false
```

YAML renderizado por `helm template`:

```yaml
---
# Source: k8s-app/templates/configmap.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
data:
---
# Source: k8s-app/templates/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  selector:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
  ports:
    - port: 8080
      targetPort: 8080
---
# Source: k8s-app/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: app-demo
      app.kubernetes.io/instance: app-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: app-demo
        app.kubernetes.io/instance: app-demo
    spec:
      automountServiceAccountToken: false
      containers:
        - name: app-demo
          image: "nginx:1.0.0"
          imagePullPolicy: IfNotPresent
          ports:
            - name: http
              containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
              - ALL
            readOnlyRootFilesystem: true
            runAsNonRoot: true
          livenessProbe:
            httpGet:
              path: /health
              port: http
            initialDelaySeconds: 10
          readinessProbe:
            httpGet:
              path: /ready
              port: http
            initialDelaySeconds: 5
          resources:
            limits:
              cpu: 500m
              memory: 512Mi
            requests:
              cpu: 100m
              memory: 128Mi
---
# Source: k8s-app/templates/hpa.yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: app-demo
  minReplicas: 2
  maxReplicas: 5
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 80
---
# Source: k8s-app/templates/route.yaml
apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: app-demo
  namespace: demo
  labels:
    app.kubernetes.io/name: app-demo
    app.kubernetes.io/instance: app-demo
spec:
  host: "app-demo.apps.example.com"
  to:
    kind: Service
    name: app-demo
  port:
    targetPort: 8080
```

Ejecuta la llamada estándar; la imagen por digest y el modo `stdout` salen de `ansible-navigator.yml` (consulta [Comandos de ejecución](#ee-comandos)):

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --extra-vars @vars/deploy-k8s/dev.yml
```

Dentro del contenedor del EE (por ejemplo en AAP), el equivalente es `ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml`.


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/values.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- ConfigMap
- Deployment
- Service
- Route
- HorizontalPodAutoscaler
deploy_k8s_restart_after_config: false
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
deploy_k8s_lock:
  backend: lease
  name: app-demo-deploy
  namespace: demo
  lease_duration_seconds: 900
  holder: "job-{{ awx_job_id | default('manual') }}"
deploy_k8s_record:
  backend: configmap
  namespace: demo
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_render_manifests: true
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
```

```text
awx job_templates launch <id> --extra_vars @aap-vars.yml
POST /api/controller/v2/job_templates/<id>/launch/
```

Cuerpo JSON de la API:

```json
{
  "extra_vars": {
    "deploy_k8s_app_name": "app-demo",
    "deploy_k8s_namespace": "demo",
    "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo/1.4.2/values.tar.gz",
    "deploy_k8s_artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "deploy_k8s_manifest_kinds": [
      "ConfigMap",
      "Deployment",
      "Service",
      "Route",
      "HorizontalPodAutoscaler"
    ],
    "deploy_k8s_restart_after_config": false,
    "deploy_k8s_cluster": {
      "name": "demo",
      "flavor": "openshift",
      "api_url": "https://api.example.com:6443",
      "auth": "token",
      "credential_ref": "cluster"
    },
    "deploy_k8s_connectivity_timeout": 30,
    "deploy_k8s_credentials": {
      "cluster": {
        "type": "bearer",
        "token": "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
      }
    },
    "deploy_k8s_lock": {
      "backend": "lease",
      "name": "app-demo-deploy",
      "namespace": "demo",
      "lease_duration_seconds": 900,
      "holder": "job-{{ awx_job_id }}"
    },
    "deploy_k8s_record": {
      "backend": "configmap",
      "namespace": "demo"
    },
    "deploy_k8s_environment": "dev",
    "deploy_k8s_stack": "deploy-k8s",
    "deploy_k8s_strategy": "rolling",
    "deploy_k8s_render_manifests": true,
    "deploy_k8s_restart_targets": [],
    "deploy_k8s_work_dir": "/tmp",
    "deploy_k8s_wait_timeout": 600
  }
}
```


Salida esperada resumida:

```text
1 preflight: parámetros, conectividad, sesión, lock y registro válidos
2 lock_ops.acquire: lease adquirido
3 deploy_record.start: registro abierto
4 file_ops.download: paquete descargado y checksum válido
5 archive_ops.extract: paquete extraído
6 k8s_ops.render_manifests: cinco kinds renderizados
7 k8s_ops.classify: cinco kinds declarados validados
8 k8s_ops.check_access: permisos válidos
9 dry-run server-side: validado
10 k8s_ops.info: estado anterior guardado
11 k8s_ops.apply: objetos aplicados
12 k8s_ops.rollout_restart: omitido; hay workload
13 k8s_ops.rollout_status: Deployment disponible
14 rescue: omitido
15 always: temporales eliminados, registro cerrado y lock soltado; ok
```

### Caso 2: sin renderizado (descarga, validación y aplicación directa)

El paquete de repositorio de artefactos contiene manifiestos YAML ya renderizados. Con `deploy_k8s_render_manifests: false`, el paso 6 se omite y el paso 7 lee `extraido/`, rechaza marcadores sin resolver y exige coincidencia exacta entre los kinds presentes y `deploy_k8s_manifest_kinds` antes de consultar o aplicar objetos en el clúster. En `vars/deploy-k8s/dev.yml`, cambia estas líneas y conserva las demás:

```yaml
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/manifests.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- Deployment
deploy_k8s_render_manifests: false
deploy_k8s_restart_after_config: false
```

Sustituye el checksum de ejemplo por el SHA-256 real del paquete. Ejecuta la llamada estándar; la imagen por digest y el modo `stdout` salen de `ansible-navigator.yml` (consulta [Comandos de ejecución](#ee-comandos)):

```text
ansible-navigator run playbooks/deploy-k8s.yml -i inventories/dev/hosts.yml --extra-vars @vars/deploy-k8s/dev.yml
```

Dentro del contenedor del EE (por ejemplo en AAP), el equivalente es `ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml`.


En AAP, crea `aap-vars.yml` con el conjunto completo:

```yaml
deploy_k8s_app_name: app-demo
deploy_k8s_namespace: demo
deploy_k8s_artifact_url: https://artifacts.example.com/app-demo/1.4.2/manifests.tar.gz
deploy_k8s_artifact_sha256: ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890
deploy_k8s_manifest_kinds:
- Deployment
deploy_k8s_restart_after_config: false
deploy_k8s_cluster:
  name: demo
  flavor: openshift
  api_url: https://api.example.com:6443
  auth: token
  credential_ref: cluster
deploy_k8s_connectivity_timeout: 30
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
deploy_k8s_lock:
  backend: lease
  name: app-demo-deploy
  namespace: demo
  lease_duration_seconds: 900
  holder: "job-{{ awx_job_id | default('manual') }}"
deploy_k8s_record:
  backend: configmap
  namespace: demo
deploy_k8s_environment: dev
deploy_k8s_stack: deploy-k8s
deploy_k8s_strategy: rolling
deploy_k8s_render_manifests: false
deploy_k8s_restart_targets: []
deploy_k8s_work_dir: /tmp
deploy_k8s_wait_timeout: 600
```

```text
awx job_templates launch <id> --extra_vars @aap-vars.yml
POST /api/controller/v2/job_templates/<id>/launch/
```

Cuerpo JSON de la API:

```json
{
  "extra_vars": {
    "deploy_k8s_app_name": "app-demo",
    "deploy_k8s_namespace": "demo",
    "deploy_k8s_artifact_url": "https://artifacts.example.com/app-demo/1.4.2/manifests.tar.gz",
    "deploy_k8s_artifact_sha256": "ab12cdef34567890abcdef1234567890abcdef1234567890abcdef1234567890",
    "deploy_k8s_manifest_kinds": [
      "Deployment"
    ],
    "deploy_k8s_restart_after_config": false,
    "deploy_k8s_cluster": {
      "name": "demo",
      "flavor": "openshift",
      "api_url": "https://api.example.com:6443",
      "auth": "token",
      "credential_ref": "cluster"
    },
    "deploy_k8s_connectivity_timeout": 30,
    "deploy_k8s_credentials": {
      "cluster": {
        "type": "bearer",
        "token": "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
      }
    },
    "deploy_k8s_lock": {
      "backend": "lease",
      "name": "app-demo-deploy",
      "namespace": "demo",
      "lease_duration_seconds": 900,
      "holder": "job-{{ awx_job_id }}"
    },
    "deploy_k8s_record": {
      "backend": "configmap",
      "namespace": "demo"
    },
    "deploy_k8s_environment": "dev",
    "deploy_k8s_stack": "deploy-k8s",
    "deploy_k8s_strategy": "rolling",
    "deploy_k8s_render_manifests": false,
    "deploy_k8s_restart_targets": [],
    "deploy_k8s_work_dir": "/tmp",
    "deploy_k8s_wait_timeout": 600
  }
}
```


Si el repositorio de artefactos exige autenticación, define `deploy_k8s_artifact_credential_ref` y añade al mapa una credencial `basic` o `bearer` mediante el lookup o la credencial de AAP. El paso 4 usa `file_ops.download_auth` con la entrada seleccionada.

```yaml
deploy_k8s_artifact_credential_ref: repositorio
deploy_k8s_credentials:
  cluster:
    type: bearer
    token: "{{ lookup('secret', 'cluster/ocp-dev/sa-deploy-app-demo') }}"
  repositorio:
    type: basic
    username: "{{ lookup('secret', 'artifacts/repo-user') }}"
    password: "{{ lookup('secret', 'artifacts/repo-password') }}"
```

Salida esperada resumida:

```text
1 preflight: parámetros, conectividad, sesión, lock y registro válidos
2 lock_ops.acquire: lease adquirido
3 deploy_record.start: registro abierto
4 file_ops.download: paquete descargado y checksum válido
5 archive_ops.extract: paquete extraído
6 k8s_ops.render_manifests: omitido
7 k8s_ops.classify: Deployment declarado validado
8 k8s_ops.check_access: permisos válidos
9 dry-run server-side: validado
10 k8s_ops.info: estado anterior guardado
11 k8s_ops.apply: objetos aplicados
12 k8s_ops.rollout_restart: omitido; hay workload
13 k8s_ops.rollout_status: Deployment disponible
14 rescue: omitido
15 always: temporales eliminados, registro cerrado y lock soltado; ok
```

| Código | Resultado |
| --- | --- |
| Credencial ausente | Revisa el proveedor externo y el método de autenticación. |
| Credencial vencida | Gestiona su rotación en el proveedor externo. |
| Token próximo a vencer | Configura la renovación y la escritura en el gestor de secretos en una estrategia separada. |
| `ERR_AUTH_REJECTED` | El repositorio rechaza la credencial en el único intento de descarga autenticada. |

El preflight informa el parámetro obligatorio o el host y puerto que fallaron. Ante un fallo posterior al inicio, `rescue` revierte cuando corresponde y `always` limpia y cierra el registro con `failed`.

Documentación pública de diseño. Todos los nombres, URL y valores son de ejemplo. Sin secretos.
