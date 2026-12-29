# lock_ops

Lock de despliegue: impide que dos corridas desplieguen la misma aplicación a la vez.

**Manejo de errores:** rol primitivo y atómico. Falla rápido y no lleva `block`/`rescue`. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | Sí: un solo recurso; no llama a otros atómicos |
| Idempotente | Sí |
| Vuelta atrás | `release` en el always. |


## Entry points

- `acquire` (`tasks_from: acquire`): Toma el lock (mkdir atómico) o falla diciendo qué corrida lo tiene.
- `release` (`tasks_from: release`): Suelta el lock si lo tiene el dueño indicado.

Las opciones están en `meta/argument_specs.yml`.

## Cómo funciona

- El lock es un directorio (`mkdir` es atómico: de dos corridas simultáneas solo una lo crea)
  con un archivo `owner` que guarda el `run_id` de la corrida.
- Vive en un solo nodo para toda la aplicación (en el lab, el nodo del balanceador), no en cada
  nodo: con `serial` un lock por nodo dejaría que dos corridas se intercalen entre lotes.
- Las estrategias lo toman en el primer host del play antes del `block` (si falla, no se tocó
  nada) y lo sueltan en el `always` del último host o del host que falló.
- Es transitorio: tomarlo y soltarlo no cuenta como cambio, así una segunda corrida idéntica
  sigue dando `changed=0`.
- Solo excluye entre ejecuciones que ven el mismo directorio de locks. Con contenedores de Execution
  Environment efímeros y conexión local, `/tmp` no se comparte entre jobs: para excluir entre
  contenedores, el directorio del lock debe ser un volumen compartido y persistente, montado en la
  misma ruta en todos los contenedores EE que ejecutan jobs.
- Reemplaza un lock con más de `lock_ops_stale_seconds` de antigüedad sin comprobar si la corrida
  dueña sigue activa: `lock_ops_stale_seconds` debe superar la duración máxima esperada de un
  despliegue, o dos corridas podrían ejecutarse a la vez.
- Si un nodo queda inalcanzable, Ansible no ejecuta su `always` y el lock queda tomado. Se
  reemplaza solo pasados `lock_ops_stale_seconds` (avisando) o se borra a mano.

## Ejemplo

```yaml
- name: Tomar el lock del despliegue
  ansible.builtin.include_role:
    name: lock_ops
    tasks_from: acquire
    apply:
      delegate_to: "{{ strategy_x_lock_host }}"
  vars:
    lock_ops_path: "{{ strategy_x_lock_dir }}/{{ strategy_x_app }}.lock"
    lock_ops_owner: "{{ __strategy_x_run_id }}"
    lock_ops_stale_seconds: "{{ strategy_x_lock_stale_seconds }}"
  when: inventory_hostname == ansible_play_hosts_all[0]
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `acquire`

Toma el lock (mkdir atómico) o falla diciendo qué corrida lo tiene.

**Cuándo usarla:** Al inicio de un despliegue, para que dos corridas no toquen la misma aplicación a la vez.

**Salida:** lock_ops_acquired (true cuando esta corrida tomó el lock).

```yaml
- name: Pagos | Tomar el lock del despliegue
  ansible.builtin.include_role:
    name: lock_ops
    tasks_from: acquire
  vars:
    lock_ops_path: /var/lock/despliegues/pagos-api
    lock_ops_owner: run-20261129-2315
    lock_ops_stale_seconds: 3600
```

### `release`

Suelta el lock si lo tiene el dueño indicado.

**Cuándo usarla:** En el always de la estrategia, para soltar el lock que tomó esta corrida.

**Salida:** Ninguna; borra el lock si es de este dueño.

```yaml
- name: Pagos | Soltar el lock del despliegue
  ansible.builtin.include_role:
    name: lock_ops
    tasks_from: release
  vars:
    lock_ops_path: /var/lock/despliegues/pagos-api
    lock_ops_owner: run-20261129-2315
```

## Prueba en el laboratorio

Escenario "dos despliegues concurrentes" de `tests/lab/run-lab-tests.sh strategies`: dos
corridas de `python-api` a la vez; una despliega y la otra falla en el lock sin tocar nada.
