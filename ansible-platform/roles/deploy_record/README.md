# deploy_record

Registro de despliegues: `deploy_record_facts_dir/deploy_<app>.fact` y `deploy_record_log_dir/<app>.log`. En los ejemplos, `deploy_record_facts_dir` vale `/etc/ansible/facts.d` y `deploy_record_log_dir` vale `/var/log/despliegues`.

`/etc/ansible/facts.d` es la ubicación estándar de custom facts locales de Ansible: acepta JSON y lo lee durante `gather_facts` como `ansible_local`. El contenido es propio del rol: `run_id`, `app`, `stack`, `version`, `artifact_checksum`, `estrategia`, `entorno`, `usuario`, `control_node`, `inicio`, `fin`, `resultado`, `version_anterior`, `estado_nodo` y, si se informa, `secretos_origen`. El fact guarda la versión y checksum activos. El log es propio del rol y guarda una línea JSON por registro escrito con la versión y checksum intentados; su nombre y ruta dependen de `deploy_record_app` y `deploy_record_log_dir`. No se escribe una línea en una ejecución idéntica sin cambios.

**Manejo de errores:** rol transversal e idempotente, sin `block`/`rescue`. Su entry point `finish` va en el `always` de las estrategias, así el registro se cierra con `ok`, `rollback`, `fallido` o `rollback_fallido` pase lo que pase. Ver [Modelo de manejo de errores](../README.md#modelo-de-manejo-de-errores).

## Propiedades

| Propiedad | Valor |
|---|---|
| Atómico | No: rol transversal; para el registro usa `file_ops` (en Windows, `win_file_ops`) |
| Idempotente | No (cada corrida deja su registro) |
| Vuelta atrás | No aplica: registra el resultado, incluido `rollback` y `rollback_fallido`. |


## Robustez del cierre

- `finish` no depende de `start`: relee el fact y, si `start` no corrió en esta corrida (o corrió para otra
  aplicación, `deploy_record_started_app`), usa la hora del cierre como inicio.
- Un fact anterior ilegible (escritura cortada o edición a mano) no rompe el cierre: se avisa, se trata como
  si no hubiera registro anterior (`deploy_record_fact_corrupt`) y se reescribe.
- El fact y la línea del registro llevan `estado_nodo`: `consistente` con `ok` o `rollback` (el nodo quedó en
  una versión conocida) e `incierto` con `fallido` o `rollback_fallido` (puede haber cambios a medias). Un
  fact `incierto` se reescribe en la próxima corrida aunque la versión no cambie, para no dejarlo así para
  siempre.
- Idempotencia: con `ok`, la misma versión y un fact `consistente` no escribe nada (segunda pasada
  `changed=0`). Con otro resultado siempre agrega una línea: cada intento fallido queda auditado.

## Windows

Rol compartido (ADR-010). En un nodo del grupo `windows` el fact es `deploy_<app>.json` (el setup de Windows lee `*.json` de su `fact_path`), las rutas llevan letra de unidad, el fact anterior se comprueba con `win_stat` (`validate_windows.yml`) y la escritura va por `win_file_ops` y `win_uri` (`finish_windows.yml`). El contenido del registro es el mismo en las dos plataformas. `deploy_record_ship_ca_path` no aplica en Windows. Las tareas Windows van siempre después de las Linux: una tarea saltada con `register` pisa la variable.

## Rotación y envío

Antes de escribir, el rol rota el registro cuando supera `deploy_record_log_max_bytes` (10485760 bytes por defecto) y conserva `deploy_record_log_keep` archivos (5 por defecto). La última línea puede superar el umbral hasta la siguiente escritura. La operación usa `lineinfile` para conservar su comportamiento idempotente; la rotación limita el tamaño que debe reescribir. En Windows se aplica el mismo criterio.

En Linux, `deploy_record_logrotate: true` instala una configuración de logrotate con los mismos límites y desactiva la rotación propia. Configure `deploy_record_logrotate_dir: /etc/logrotate.d`. El envío usa HTTPS; también admite HTTP dirigido a 127.0.0.1 para un colector local. Los avisos muestran solo el esquema, el host y el puerto, sin credenciales ni ruta.

## Entry points

- `start` (`tasks_from: start`): Marca el inicio y lee la versión anterior del fact local (deploy_record_previous_version).
- `finish` (`tasks_from: finish`): Escribe fact y registro solo si hubo cambio de versión o el resultado no fue ok.

Las opciones de cada entry point, su tipo, si son obligatorias y su descripción están en `meta/argument_specs.yml`.

## Ejemplo

```yaml
- name: Marcar el inicio
  ansible.builtin.include_role:
    name: deploy_record
    tasks_from: start
  vars:
    deploy_record_app: lab-war
    deploy_record_stack: java-war
    deploy_record_strategy: rolling
    deploy_record_environment: "{{ strategy_x_environment }}"
    deploy_record_facts_dir: "{{ strategy_x_facts_dir }}"
    deploy_record_log_dir: "{{ strategy_x_record_dir }}"
    deploy_record_version: "1.0.0"
    deploy_record_artifact_checksum: "{{ checksum }}"
```

## Ejemplos por operación

Valores reales de ejemplo con una aplicación ficticia (`pagos-api`, usuario `pagos`, carpeta `/opt/apps/pagos-api`). En una estrategia esos valores llegan desde el YAML de valores (`strategy_*`), nunca escritos en el rol. El detalle de cada opción está en `meta/argument_specs.yml` y en el comentario de cabecera de `tasks/<operación>.yml`.

### `start`

Marca el inicio y lee la versión anterior del fact local (deploy_record_previous_version).

**Cuándo usarla:** Al inicio de toda estrategia de despliegue, antes de tocar nada, para saber qué versión había y poder volver a ella.

**Salida:** deploy_record_previous_version (versión activa antes de este despliegue; vacía en el primero) y deploy_record_started (hora UTC de inicio).

```yaml
- name: Pagos | Registrar el inicio del despliegue
  ansible.builtin.include_role:
    name: deploy_record
    tasks_from: start
  vars:
    deploy_record_app: pagos-api
    deploy_record_stack: java
    deploy_record_strategy: rolling
    deploy_record_environment: dev
    deploy_record_version: 1.4.2
    deploy_record_artifact_checksum: '{{ pagos_artifact_checksum }}'
    deploy_record_facts_dir: /etc/ansible/facts.d
    deploy_record_log_dir: /var/log/despliegues
```

### `finish`

Escribe fact y registro solo si hubo cambio de versión o el resultado no fue ok.

**Cuándo usarla:** En el always de la estrategia, para dejar escrito cómo terminó el despliegue (ok, fallido, rollback).

**Salida:** Escribe /etc/ansible/facts.d/deploy_<app>.fact y una línea JSON en <log_dir>/<app>.log; con deploy_record_ship_url envía la misma línea al colector (un fallo solo avisa salvo deploy_record_ship_required).

```yaml
- name: Pagos | Registrar el fin del despliegue
  ansible.builtin.include_role:
    name: deploy_record
    tasks_from: finish
  vars:
    deploy_record_app: pagos-api
    deploy_record_stack: java
    deploy_record_strategy: rolling
    deploy_record_environment: dev
    deploy_record_version: 1.4.2
    deploy_record_artifact_checksum: '{{ pagos_artifact_checksum }}'
    deploy_record_result: ok
    deploy_record_secret_sources:
      db_password: ansible_vault
    deploy_record_facts_dir: /etc/ansible/facts.d
    deploy_record_log_dir: /var/log/despliegues
    deploy_record_log_max_bytes: 10485760
    deploy_record_log_keep: 5
    deploy_record_logrotate: true
    deploy_record_logrotate_dir: /etc/logrotate.d
    deploy_record_ship_url: https://splunk.example.com:8088/services/collector/event
    deploy_record_ship_format: splunk_hec
    deploy_record_ship_headers:
      Authorization: Splunk {{ app_secrets.splunk_hec_token }}
```
