# archive_ops

Comprime y extrae archivos (tar.gz, zip y otros formatos).

**Manejo de errores:** rol primitivo, atómico e idempotente. Falla rápido y no lleva `block`/`rescue`: el error sube a la estrategia que lo incluyó, que es la única que hace rollback. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | Sí: un solo recurso; no llama a otros atómicos |
| Idempotente | Sí |
| Vuelta atrás | `file_ops` `delete` del archivo o del destino extraído. |


## Entry points

- `compress` (`tasks_from: compress`): Comprime rutas del nodo en un archivo; no lo recrea si el contenido no cambió.
- `extract` (`tasks_from: extract`): Extrae un archivo tar.gz o zip en un directorio; con creates no repite la extracción.

Las opciones de cada entry point, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`.

**Dependencia de `compress`:** usa el módulo `community.general.archive`. Esa colección no forma parte de la imagen del Execution Environment del golden path (`execution-environment.yml` y `requirements.yml`), así que `compress` solo funciona donde `community.general` esté instalada por separado; `extract` usa únicamente módulos de `ansible.builtin`.

## Ejemplo

```yaml
- name: Extraer el artefacto en su release
  ansible.builtin.include_role:
    name: archive_ops
    tasks_from: extract
  vars:
    archive_ops_src: /opt/apps/mi-app/releases/1.0.0/mi-app.tar.gz
    archive_ops_dest: /opt/apps/mi-app/releases/1.0.0
    archive_ops_remote_src: true
    archive_ops_creates: /opt/apps/mi-app/releases/1.0.0/index.html
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `compress`

Comprime rutas del nodo en un archivo; no lo recrea si el contenido no cambió.

**Cuándo usarla:** Para guardar una copia comprimida de una carpeta antes de cambiarla (por ejemplo la configuración actual) o para empaquetar logs.

**Salida:** archive_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Respaldar la configuración antes de desplegar
  ansible.builtin.include_role:
    name: archive_ops
    tasks_from: compress
  vars:
    archive_ops_src:
      - /opt/apps/pagos-api/config
    archive_ops_dest: /var/backups/pagos-api/config-1.4.1.tar.gz
    archive_ops_format: gz
    archive_ops_owner: pagos
    archive_ops_group: pagos
    archive_ops_mode: '0640'
```

### `extract`

Extrae un archivo tar.gz o zip en un directorio; con creates no repite la extracción.

**Cuándo usarla:** Para desempaquetar un artefacto (tar.gz o zip) ya descargado en la carpeta de la release.

**Salida:** archive_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Extraer el paquete de la release
  ansible.builtin.include_role:
    name: archive_ops
    tasks_from: extract
  vars:
    archive_ops_src: /opt/apps/pagos-api/releases/1.4.2/pagos-api-1.4.2.tar.gz
    archive_ops_dest: /opt/apps/pagos-api/releases/1.4.2
    archive_ops_remote_src: true
    archive_ops_creates: /opt/apps/pagos-api/releases/1.4.2/bin/pagos-api
    archive_ops_owner: pagos
    archive_ops_group: pagos
```
