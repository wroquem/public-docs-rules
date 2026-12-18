# flow_ops

Esperas de flujo: puertos, rutas y respuestas HTTP con reintentos.

**Manejo de errores:** rol primitivo, atómico e idempotente. Falla rápido y no lleva `block`/`rescue`: el error sube a la estrategia que lo incluyó, que es la única que hace rollback. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | Sí: un solo recurso; no llama a otros atómicos |
| Idempotente | Sí (solo espera y comprueba) |
| Vuelta atrás | No aplica (solo comprueba). |


## Entry points

- `wait_port` (`tasks_from: wait_port`): Espera a que un puerto TCP quede abierto o cerrado.
- `wait_path` (`tasks_from: wait_path`): Espera a que una ruta exista o desaparezca.
- `http_health` (`tasks_from: http_health`): Reintenta una petición GET hasta que el estado y el contenido sean los esperados; falla si no lo logra.

Las opciones de cada entry point, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`.

`http_health` acepta `flow_ops_ca_path` para validar certificados emitidos por una CA propia.

## Ejemplo

```yaml
- name: Esperar a que la aplicación responda
  ansible.builtin.include_role:
    name: flow_ops
    tasks_from: http_health
  vars:
    flow_ops_url: "http://{{ strategy_x_health_host }}:{{ strategy_x_port }}{{ strategy_x_health_path }}"
    flow_ops_status_code: "{{ strategy_x_health_status_code }}"
    flow_ops_content: "{{ strategy_x_health_content }}"
    flow_ops_retries: "{{ strategy_x_health_retries }}"
    flow_ops_delay: "{{ strategy_x_health_delay }}"
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `wait_port`

Espera a que un puerto TCP quede abierto o cerrado.

**Cuándo usarla:** Después de arrancar o detener un servicio, para esperar a que su puerto se abra o se cierre.

**Salida:** flow_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Esperar a que la aplicación escuche
  ansible.builtin.include_role:
    name: flow_ops
    tasks_from: wait_port
  vars:
    flow_ops_host: 127.0.0.1
    flow_ops_port: 8080
    flow_ops_state: started
    flow_ops_timeout: 120
```

### `wait_path`

Espera a que una ruta exista o desaparezca.

**Cuándo usarla:** Para esperar a que aparezca o desaparezca un archivo (por ejemplo un marcador de despliegue).

**Salida:** flow_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Esperar el marcador de arranque
  ansible.builtin.include_role:
    name: flow_ops
    tasks_from: wait_path
  vars:
    flow_ops_path: /opt/apps/pagos-api/run/started
    flow_ops_state: present
    flow_ops_timeout: 180
```

### `http_health`

Reintenta una petición GET hasta que el estado y el contenido sean los esperados; falla si no lo logra.

**Cuándo usarla:** Para esperar a que una URL responda bien (código y contenido) y fallar si no lo hace a tiempo.

**Salida:** flow_ops_result (resultado del módulo: changed, failed y los datos que devuelve).

```yaml
- name: Pagos | Esperar a que la salud responda UP
  ansible.builtin.include_role:
    name: flow_ops
    tasks_from: http_health
  vars:
    flow_ops_url: http://127.0.0.1:8080/actuator/health
    flow_ops_status_code:
      - 200
    flow_ops_content: '"status":"UP"'
    flow_ops_retries: 30
    flow_ops_delay: 5
```
