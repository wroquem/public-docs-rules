# file_ops

Operaciones de archivos: copiar, mover, borrar, directorios, enlaces, permisos, descarga verificada, edición de líneas o bloques y consultas de solo lectura (stat, find, read) para que las estrategias no usen módulos sueltos.

**Manejo de errores:** rol primitivo, atómico e idempotente. Falla rápido y no lleva `block`/`rescue`: el error sube a la estrategia que lo incluyó, que es la única que hace rollback. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | Sí: un solo recurso; no llama a otros atómicos |
| Idempotente | Sí |
| Vuelta atrás | `delete`, `copy` del respaldo o `release_ops` `rollback`. |


## Entry points

- `copy` (`tasks_from: copy`): Copia un archivo del controlador al nodo, o escribe un texto, comparando checksum, propietario y modo.
- `copy_remote` (`tasks_from: copy_remote`): Copia un archivo dentro del propio nodo; falla si el origen no existe.
- `mkdir` (`tasks_from: mkdir`): Crea directorios (con sus padres) con propietario y modo.
- `delete` (`tasks_from: delete`): Borra archivos o directorios; no falla si ya no existen.
- `move` (`tasks_from: move`): Mueve un archivo o directorio dentro del nodo; es idempotente si el destino ya existe y el origen no.
- `symlink` (`tasks_from: symlink`): Crea o reemplaza un enlace simbólico de forma atómica.
- `permissions` (`tasks_from: permissions`): Cambia propietario, grupo y modo de una ruta existente.
- `download` (`tasks_from: download`): Descarga un archivo por HTTP y exige su SHA-256.
- `lineinfile` (`tasks_from: lineinfile`): Asegura una línea en un archivo (o la elimina).
- `blockinfile` (`tasks_from: blockinfile`): Asegura un bloque de texto delimitado por marcas en un archivo (o lo elimina).
- `replace` (`tasks_from: replace`): Reemplaza con una expresión regular todas las coincidencias de un archivo.
- `stat` (`tasks_from: stat`): Consulta rutas del nodo (existencia, tipo, enlace, checksum) sin cambiar nada; deja un resultado por ruta en `file_ops_result.results`.
- `find` (`tasks_from: find`): Busca archivos por patrón sin cambiar nada; deja la lista en `file_ops_result.files`.
- `read` (`tasks_from: read`): Lee un archivo del nodo sin cambiar nada; el contenido queda en base64 en `file_ops_result.content`.

Las opciones de cada entry point, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`.

## Ejemplo

```yaml
- name: Crear el directorio de la aplicación
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: mkdir
  vars:
    file_ops_paths: [/opt/apps/mi-app]
    file_ops_mode: "0755"
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `copy`

Copia un archivo del controlador al nodo, o escribe un texto, comparando checksum, propietario y modo.

**Cuándo usarla:** Para dejar en el nodo un archivo que está en el controlador, o para escribir un texto corto en un archivo.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Copiar la configuración de la aplicación
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: copy
  vars:
    file_ops_src: /srv/ansible/files/pagos-api/application-dev.yml
    file_ops_dest: /opt/apps/pagos-api/config/application.yml
    file_ops_owner: pagos
    file_ops_group: pagos
    file_ops_mode: '0640'
    file_ops_backup: true
```

### `copy_remote`

Copia un archivo dentro del propio nodo; falla si el origen no existe.

**Cuándo usarla:** Para copiar un archivo que ya está en el nodo a otra ruta del mismo nodo.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Copiar la configuración base a la release
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: copy_remote
  vars:
    file_ops_src: /opt/apps/pagos-api/config/application.yml
    file_ops_dest: /opt/apps/pagos-api/releases/1.4.2/application.yml
    file_ops_owner: pagos
    file_ops_group: pagos
    file_ops_mode: '0640'
```

### `mkdir`

Crea directorios (con sus padres) con propietario y modo.

**Cuándo usarla:** Para crear las carpetas de la aplicación (con sus padres) antes de copiar archivos.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Crear las carpetas de la aplicación
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: mkdir
  vars:
    file_ops_paths:
      - /opt/apps/pagos-api/config
      - /opt/apps/pagos-api/logs
    file_ops_owner: pagos
    file_ops_group: pagos
    file_ops_mode: '0750'
```

### `delete`

Borra archivos o directorios; no falla si ya no existen.

**Cuándo usarla:** Para borrar archivos o carpetas que sobran; si ya no existen, no pasa nada.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Borrar los temporales de la instalación
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: delete
  vars:
    file_ops_paths:
      - /opt/apps/pagos-api/tmp/instalacion
```

### `move`

Mueve un archivo o directorio dentro del nodo; es idempotente si el destino ya existe y el origen no.

**Cuándo usarla:** Para mover o renombrar un archivo o carpeta dentro del nodo.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Archivar el log anterior
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: move
  vars:
    file_ops_src: /opt/apps/pagos-api/logs/pagos-api.log
    file_ops_dest: /opt/apps/pagos-api/logs/pagos-api-1.4.1.log
```

### `symlink`

Crea o reemplaza un enlace simbólico de forma atómica.

**Cuándo usarla:** Para crear o cambiar un enlace simbólico (por ejemplo un enlace estable a la carpeta de logs).

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Enlazar la carpeta de logs
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: symlink
  vars:
    file_ops_src: /opt/apps/pagos-api/logs
    file_ops_dest: /var/log/pagos-api
    file_ops_force: true
```

### `permissions`

Cambia propietario, grupo y modo de una ruta existente.

**Cuándo usarla:** Para corregir propietario, grupo o modo de una ruta que ya existe.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Ajustar los permisos de la configuración
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: permissions
  vars:
    file_ops_path: /opt/apps/pagos-api/config
    file_ops_owner: pagos
    file_ops_group: pagos
    file_ops_mode: '0750'
    file_ops_recurse: true
```

### `download`

Descarga un archivo por HTTP y exige su SHA-256.

**Cuándo usarla:** Para bajar un archivo por HTTP(S) verificando su SHA-256 (nunca sin checksum).

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

**Duración:** `file_ops_timeout` es el timeout de la conexión y no limita una descarga lenta. `file_ops_total_timeout` acota la duración total (la tarea se interrumpe y falla al vencer); sin él no hay límite total. `download_auth` acepta las mismas dos opciones.

```yaml
- name: Pagos | Descargar el agente de monitoreo
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: download
  vars:
    file_ops_url: https://artefactos.example.com/agentes/monitor-agent-2.3.0.jar
    file_ops_dest: /opt/apps/pagos-api/lib/monitor-agent.jar
    file_ops_checksum: '{{ pagos_artifact_checksum }}'
    file_ops_owner: pagos
    file_ops_group: pagos
    file_ops_mode: '0644'
```

### `lineinfile`

Asegura una línea en un archivo (o la elimina).

**Cuándo usarla:** Para asegurar una sola línea en un archivo de configuración (agregarla, cambiarla o quitarla).

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Fijar el puerto en la configuración
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: lineinfile
  vars:
    file_ops_path: /opt/apps/pagos-api/config/app.properties
    file_ops_regexp: ^server\.port=
    file_ops_line: server.port=8080
    file_ops_state: present
```

### `blockinfile`

Asegura un bloque de texto delimitado por marcas en un archivo (o lo elimina).

**Cuándo usarla:** Para asegurar un bloque de varias líneas entre marcas, sin tocar el resto del archivo.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Agregar los límites de la aplicación
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: blockinfile
  vars:
    file_ops_path: /etc/security/limits.d/pagos-api.conf
    file_ops_block: |
      pagos soft nofile 65536
      pagos hard nofile 65536
    file_ops_create: true
    file_ops_mode: '0644'
```

### `replace`

Reemplaza con una expresión regular todas las coincidencias de un archivo.

**Cuándo usarla:** Para cambiar todas las apariciones de un texto (con expresión regular) dentro de un archivo.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Apuntar la aplicación a la base de desarrollo
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: replace
  vars:
    file_ops_path: /opt/apps/pagos-api/config/app.properties
    file_ops_regexp: db-prod\.example\.com
    file_ops_replace: db-dev.example.com
    file_ops_backup: true
```

### `stat`

Consulta rutas del nodo (existencia, tipo, enlace, checksum) sin cambiar nada.

**Cuándo usarla:** Para preguntar si existen rutas (y su tipo o checksum) antes de decidir, sin cambiar nada.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Consultar el enlace current y la configuración
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: stat
  vars:
    file_ops_paths:
      - /opt/apps/pagos-api/current
      - /opt/apps/pagos-api/config/application.yml
    file_ops_checksum_algorithm: sha256
```

### `find`

Busca archivos por patrón en directorios del nodo sin cambiar nada.

**Cuándo usarla:** Para listar archivos que cumplen un patrón (por ejemplo logs antiguos) sin cambiar nada.

**Salida:** file_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Buscar los logs comprimidos
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: find
  vars:
    file_ops_paths:
      - /opt/apps/pagos-api/logs
    file_ops_patterns:
      - '*.gz'
```

### `read`

Lee un archivo del nodo (contenido en base64) sin cambiar nada; falla si no existe.

**Cuándo usarla:** Para leer el contenido de un archivo del nodo (por ejemplo un archivo de versión) y usarlo en la estrategia.

**Salida:** file_ops_result.content con el contenido en base64; use file_ops_result.content | b64decode.

```yaml
- name: Pagos | Leer el archivo de versión
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: read
  vars:
    file_ops_path: /opt/apps/pagos-api/current/VERSION
```

## Validar antes de reemplazar

`copy` y `copy_remote` aceptan `file_ops_validate`: la orden corre sobre el temporal (`%s`) y, si
falla, el destino no se toca.

```yaml
- name: Instalar la regla de sudoers validada
  ansible.builtin.include_role:
    name: file_ops
    tasks_from: copy
  vars:
    file_ops_content: "svc-app ALL=(root) NOPASSWD: /usr/bin/systemctl restart lab-jar\n"
    file_ops_dest: /etc/sudoers.d/svc-app
    file_ops_mode: "0440"
    file_ops_validate: visudo -cf %s
```

## Descarga autenticada

Use `download_auth` con `file_ops_url`, `file_ops_dest`, `file_ops_checksum` SHA-256,
`file_ops_url_username` y `file_ops_url_password` para autenticación básica HTTP, o `file_ops_url_token` para enviar `Authorization: Bearer <token>`. Los esquemas son excluyentes; todos los valores deben estar resueltos antes de invocar el rol. La cabecera de autorización no se reenvía en redirecciones.
