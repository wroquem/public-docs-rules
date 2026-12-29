# lock_ops

Exclusión entre despliegues mediante un lease con dueño, vencimiento y adquisición atómica. El backend `lease` usa un Lease de Kubernetes y control de concurrencia por `resourceVersion`; `shared_volume` publica generaciones con enlaces duros en un volumen persistente compartido. Se conservan todas las generaciones: eliminarlas mientras hay procesos activos permitiría publicar una generación antigua. Dimensione y mantenga el volumen; retire los archivos solo cuando no haya ejecuciones activas.

`acquire` falla sin esperar si otro dueño tiene un lease vigente. `renew` renueva solo el lease del dueño y falla si se perdió; el tiempo de vida debe superar el paso más largo entre renovaciones. `release` libera solo el lease de esta corrida. El preflight comprueba el acceso al backend y los requisitos del volumen. Consulte la [guía golden path](../../../docs/ansible/golden-path-deploy-k8s/index.md#lock-despliegue).

Las opciones obligatorias comunes son `lock_ops_backend`, `lock_ops_name` y `lock_ops_holder`, único por corrida. `acquire` exige además `lock_ops_lease_duration_seconds`. Con `lease` se necesitan `lock_ops_namespace` y `lock_ops_connection`; con `shared_volume`, `lock_ops_dir`. Los detalles están en `meta/argument_specs.yml`.

```yaml
- name: Tomar el lease
  ansible.builtin.include_role:
    name: lock_ops
    tasks_from: acquire
  vars:
    lock_ops_backend: lease
    lock_ops_name: app-demo-deploy
    lock_ops_namespace: demo
    lock_ops_holder: job-1234-ab12cd34
    lock_ops_lease_duration_seconds: 900
    lock_ops_connection: "{{ k8s_ops_session }}"
```

Los entry points `renew` y `release` reciben las mismas opciones de backend, nombre y dueño. Las salidas incluyen `lock_ops_acquired`, `lock_ops_lost`, `lock_ops_expires_at` y `lock_ops_released` según la operación.
