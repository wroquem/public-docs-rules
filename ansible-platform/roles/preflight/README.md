# preflight

Comprobaciones previas al despliegue: disco, puertos, runtime, repositorio y artefacto. Abortan antes de tocar nada.

**Manejo de errores:** rol transversal sin `block`/`rescue`. Las estrategias lo llaman fuera de su `block`: si falla, la corrida se detiene antes de tocar nada y no hay nada que revertir. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | No: rol transversal; agrupa las comprobaciones previas de una estrategia y no llama a otros atómicos |
| Idempotente | Sí (solo comprueba) |
| Vuelta atrás | No aplica: va antes del block; si falla no se tocó nada. |

## Entry points

- `disk` (`tasks_from: disk`): Exige un mínimo de espacio libre en el sistema de archivos de una ruta.
- `ports` (`tasks_from: ports`): Exige que los puertos estén libres o los ocupe el servicio esperado.
- `runtime` (`tasks_from: runtime`): Ejecuta el comando de versión del runtime y comprueba su salida.
- `repository` (`tasks_from: repository`): Comprueba que el repositorio de artefactos responde.
- `artifact` (`tasks_from: artifact`): Comprueba que el artefacto existe y que su .sha256 publicado coincide con el declarado.
- `window` (`tasks_from: window`): Exige que la hora del nodo caiga en la ventana de cambios y fuera de los congelamientos.
- `signature` (`tasks_from: signature`): Verifica la firma de un artefacto (GPG) o de una imagen de contenedor (cosign).
- `image` (`tasks_from: image`): Comprueba que la imagen existe en el registro y que su digest es el esperado (ECR, ACR, Artifact Registry, OCIR, OpenShift o genérico).
- `platform` (`tasks_from: platform`): Exige que el nodo sea de la plataforma de la estrategia (grupo del inventario y sistema real) y de una versión de la matriz.

**Windows (ADR-010):** rol compartido. Cada operación elige su camino por el grupo `windows` del inventario: en Linux corre como siempre y en Windows incluye `<op>_windows.yml` (win_powershell, win_service_info, win_wait_for, win_command, win_uri). En Windows, `disk` exige una ruta con letra de unidad, `window` lee la hora en el controlador (Windows PowerShell 5.1 no conoce las zonas IANA) y `signature` e `image` fallan con un mensaje claro porque no aplican. `platform` cruza el grupo del inventario con el sistema real y sirve en las dos plataformas.

Las opciones de cada entry point, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`.

Los tiempos de espera no van fijos en las tareas. `artifact` y `repository` aceptan `preflight_http_timeout`
(entero mayor que 0; si se omite, rige 10) y `ports` acepta `preflight_port_timeout` (entero mayor que 0;
si se omite, rige 1). Esos valores por defecto están declarados en `argument_specs` (el rol no tiene
`defaults/` ni un `default(...)` en las tareas). Ansible no los inyecta al ejecutar el rol;
`tasks/validate.yml` lee `meta/argument_specs.yml` y las tareas de `ports`, `repository` y `artifact`
usan ese valor cuando la opción no viene en la llamada. Se pueden sustituir desde las vars de la
estrategia o del inventario. `tasks/validate.yml` comprueba también los patrones de URL, checksum y
ruta, y rechaza un timeout menor o igual a 0.

## Ejemplo

```yaml
- name: Exigir espacio en disco
  ansible.builtin.include_role:
    name: preflight
    tasks_from: disk
  vars:
    preflight_disk_path: "{{ strategy_x_disk_path }}"
    preflight_disk_min_mb: "{{ strategy_x_min_disk_mb }}"
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `disk`

Exige un mínimo de espacio libre en el sistema de archivos de una ruta.

**Cuándo usarla:** Al inicio de la estrategia, para no empezar si no hay espacio en disco.

**Salida:** Ninguna; falla si hay menos espacio del pedido.

```yaml
- name: Pagos | Exigir espacio libre en /opt
  ansible.builtin.include_role:
    name: preflight
    tasks_from: disk
  vars:
    preflight_disk_path: /opt/apps
    preflight_disk_min_mb: 2048
```

### `ports`

Exige que los puertos estén libres o los ocupe el servicio esperado.

**Cuándo usarla:** Al inicio, para no empezar si otro proceso ocupa el puerto de la aplicación.

**Salida:** Ninguna; falla si el puerto lo ocupa un proceso que no es el servicio esperado.

```yaml
- name: Pagos | Exigir el puerto libre o del propio servicio
  ansible.builtin.include_role:
    name: preflight
    tasks_from: ports
  vars:
    preflight_ports:
      - 8080
    preflight_service: pagos-api
    preflight_host: 127.0.0.1
```

### `runtime`

Ejecuta el comando de versión del runtime y comprueba su salida.

**Cuándo usarla:** Al inicio, para exigir que el runtime (Java, Node, Python) esté instalado y en la versión correcta.

**Salida:** Ninguna; falla si la salida no contiene el texto pedido.

```yaml
- name: Pagos | Exigir Java 21
  ansible.builtin.include_role:
    name: preflight
    tasks_from: runtime
  vars:
    preflight_runtime_argv:
      - java
      - -version
    preflight_runtime_match: version "21
```

### `repository`

Comprueba que el repositorio de artefactos responde.

**Cuándo usarla:** Al inicio, para comprobar que el repositorio de artefactos responde desde el nodo.

**Salida:** Ninguna; falla si no responde.

```yaml
- name: Pagos | Comprobar el repositorio de artefactos
  ansible.builtin.include_role:
    name: preflight
    tasks_from: repository
  vars:
    preflight_repository_url: https://artefactos.example.com/
    preflight_http_timeout: 10
```

### `artifact`

Comprueba que el artefacto existe y que su .sha256 publicado coincide con el declarado.

**Cuándo usarla:** Al inicio, para comprobar que el artefacto existe y que su .sha256 publicado coincide con el declarado.

**Salida:** Ninguna; falla si no existe o el checksum no coincide.

```yaml
- name: Pagos | Comprobar el artefacto y su checksum
  ansible.builtin.include_role:
    name: preflight
    tasks_from: artifact
  vars:
    preflight_artifact_url: https://artefactos.example.com/pagos/pagos-api-1.4.2.jar
    preflight_artifact_checksum: '{{ pagos_artifact_checksum }}'
```

### `window`

Exige que la hora del nodo caiga en la ventana de cambios y fuera de los congelamientos.

**Cuándo usarla:** Al inicio, para no desplegar fuera de la ventana de cambios acordada ni en un congelamiento (cierre de mes, campaña).

**Salida:** Ninguna; falla fuera de la ventana, en un día no permitido o en un congelamiento.

```yaml
- name: Pagos | Exigir la ventana de cambios nocturna
  ansible.builtin.include_role:
    name: preflight
    tasks_from: window
  vars:
    preflight_window_timezone: America/Lima
    preflight_window_start: '22:00'
    preflight_window_end: 05:00
    preflight_window_days:
      - mon
      - tue
      - wed
      - thu
    preflight_window_freeze:
      - start: '2026-12-20'
        end: '2027-01-05'
        motivo: congelamiento de fin de año
```

### `signature`

Verifica la firma de un artefacto (GPG) o de una imagen de contenedor (cosign).

**Cuándo usarla:** Al inicio, para no desplegar un artefacto o una imagen que no firmó el equipo de build.

**Salida:** Ninguna; falla si la firma no es válida o no es de la llave o identidad esperada.

```yaml
- name: Pagos | Verificar la firma del artefacto
  ansible.builtin.include_role:
    name: preflight
    tasks_from: signature
  vars:
    preflight_signature_method: gpg
    preflight_signature_artifact: https://artefactos.example.com/pagos/pagos-api-1.4.2.jar
    preflight_signature_keyring: /etc/ansible-deploy/keyrings/build.gpg
    preflight_signature_fingerprint: '{{ vault_build_signing_fingerprint }}'
```

### `image`

Comprueba que la imagen existe en el registro y que su digest es el esperado.

**Cuándo usarla:** Al inicio de una estrategia de Kubernetes, para comprobar que la imagen existe en el registro y tiene el digest que se va a desplegar.

**Salida:** Ninguna; falla si la imagen no existe o su digest no es el esperado.

```yaml
- name: Pagos | Comprobar la imagen en el registro
  ansible.builtin.include_role:
    name: preflight
    tasks_from: image
  vars:
    preflight_image_ref: 123456789012.dkr.ecr.us-east-1.amazonaws.com/pagos/pagos-api:1.4.2
    preflight_image_digest: sha256:0000000000000000000000000000000000000000000000000000000000000000
    preflight_image_registry_type: ecr
    preflight_image_region: us-east-1
```

### `platform`

Exige que el nodo sea de la plataforma de la estrategia (grupo del inventario y sistema real) y de una versión de la matriz.

**Cuándo usarla:** Primera comprobación de una estrategia Windows (o Linux), para que un nodo mal clasificado en el CMDB falle antes de tocar nada.

**Salida:** Ninguna; falla si la plataforma o la versión del nodo no son las esperadas.

```yaml
- name: Pagos | Exigir Windows Server de la matriz
  ansible.builtin.include_role:
    name: preflight
    tasks_from: platform
  vars:
    preflight_platform: windows
    preflight_platform_versions:
      - '2022'
      - '2025'
```

### connectivity

Valida `preflight_required_vars` y comprueba cada destino `{host, port, label}` de `preflight_endpoints` con `preflight_connectivity_timeout` segundos.
