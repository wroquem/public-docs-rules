# postflight

Verificaciones posteriores al despliegue: salud, humo y versión por HTTP, y un comando de solo lectura.

**Manejo de errores:** rol transversal sin `block`/`rescue`. Falla rápido cuando la verificación no pasa, y ese fallo es el que dispara el `rescue` (rollback) de la estrategia. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | No: rol transversal; delega en `flow_ops` y `shell_ops` (en Windows, `win_flow_ops` y `win_shell_ops`) |
| Idempotente | Sí (solo comprueba) |
| Vuelta atrás | No aplica: si falla, la estrategia hace la vuelta atrás. |

**Windows (ADR-010):** rol compartido. En un nodo del grupo `windows` cada operación incluye `<op>_windows.yml`, que llama a `win_flow_ops` (win_uri desde el nodo) en vez de `flow_ops`, con las mismas opciones; `command` llama a `win_shell_ops` (kind command) en vez de `shell_ops`, sin `postflight_command_become_user`. Los atómicos `win_flow_ops` y `win_shell_ops` solo hacen falta en proyectos con nodos Windows. `postflight_ca_path` no aplica en Windows: win_uri usa el almacén de certificados del sistema, donde la CA interna se instala con `win_cert_ops`.

## Entry points

- `command` (`tasks_from: command`): Exige un texto en la salida de un comando de solo lectura.
- `health` (`tasks_from: health`): Exige que la URL de salud responda con el estado esperado.
- `smoke` (`tasks_from: smoke`): Exige que una URL funcional devuelva el contenido esperado.
- `version` (`tasks_from: version`): Exige que el endpoint de versión devuelva exactamente la versión esperada.

Las opciones de cada entry point, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`.

`health` y `version` aceptan `postflight_ca_path`, que se pasa a `flow_ops` para verificar por HTTPS con una CA propia.

## Ejemplo

```yaml
- name: Comprobar la versión desplegada
  ansible.builtin.include_role:
    name: postflight
    tasks_from: version
  vars:
    postflight_url: "http://{{ strategy_x_health_host }}:{{ strategy_x_port }}{{ strategy_x_version_path }}"
    postflight_expected_version: "{{ strategy_x_version }}"
    postflight_status_code: "{{ strategy_x_health_status_code }}"
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `command`

Exige un texto en la salida de un comando de solo lectura.

**Cuándo usarla:** Al final de la estrategia, para comprobar un comando de solo lectura.

**Salida:** Ninguna; falla si la salida no contiene el texto esperado.

```yaml
- name: Pagos | Verificar la versión instalada
  ansible.builtin.include_role:
    name: postflight
    tasks_from: command
  vars:
    postflight_command_argv:
      - nginx
      - -v
    postflight_command_match: nginx
    postflight_command_exact_line: false
```

### `health`

Exige que la URL de salud responda con el estado esperado.

**Cuándo usarla:** Al final de la estrategia, para exigir que la aplicación quedó sana; si falla, la estrategia hace rollback.

**Salida:** Ninguna; falla si la URL no responde como se espera.

```yaml
- name: Pagos | Verificar la salud tras el despliegue
  ansible.builtin.include_role:
    name: postflight
    tasks_from: health
  vars:
    postflight_url: http://127.0.0.1:8080/actuator/health
    postflight_status_code:
      - 200
    postflight_content: '"status":"UP"'
    postflight_retries: 30
    postflight_delay: 5
```

### `smoke`

Exige que una URL funcional devuelva el contenido esperado.

**Cuándo usarla:** Después de la salud, para probar una función real de la aplicación (prueba de humo).

**Salida:** Ninguna; falla si la respuesta no trae el texto esperado.

```yaml
- name: Pagos | Prueba de humo de la consulta de pagos
  ansible.builtin.include_role:
    name: postflight
    tasks_from: smoke
  vars:
    postflight_url: http://127.0.0.1:8080/api/v1/pagos/ping
    postflight_expected: pong
    postflight_retries: 10
    postflight_delay: 3
    postflight_status_code:
      - 200
```

### `version`

Exige que el endpoint de versión devuelva exactamente la versión esperada.

**Cuándo usarla:** Para confirmar que la versión que responde es exactamente la que se desplegó.

**Salida:** Ninguna; falla si la versión no coincide.

```yaml
- name: Pagos | Verificar la versión desplegada
  ansible.builtin.include_role:
    name: postflight
    tasks_from: version
  vars:
    postflight_url: http://127.0.0.1:8080/actuator/info/version
    postflight_expected_version: 1.4.2
    postflight_retries: 10
    postflight_delay: 3
    postflight_status_code:
      - 200
```
