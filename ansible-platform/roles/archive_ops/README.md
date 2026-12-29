# archive_ops

Extrae archivos (tar.gz, zip y otros formatos). La compresión no forma parte del golden path y requeriría una colección que la imagen del Execution Environment no incluye.

**Manejo de errores:** rol primitivo, atómico e idempotente. Falla rápido y no lleva `block`/`rescue`: el error sube a la estrategia que lo incluyó, que es la única que hace rollback. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | Sí: un solo recurso; no llama a otros atómicos |
| Idempotente | Sí |
| Vuelta atrás | `file_ops` `delete` del archivo o del destino extraído. |


## Entry points

- `extract` (`tasks_from: extract`): Extrae un archivo tar.gz o zip en un directorio; con creates no repite la extracción.

Las opciones de cada entry point, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`.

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
