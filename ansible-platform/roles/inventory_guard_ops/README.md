# inventory_guard_ops

Valida la selección y el ambiente del inventario antes de resolver credenciales. Es una dependencia de los roles estratégicos de despliegue y gestión de secretos.

Se requieren `inventory_guard_ops_environment_var`, nombre de la variable de ambiente del despliegue, y `inventory_guard_ops_compare_environment`, que habilita la comparación. El grupo `k8s_deploy_targets` debe contener un único host incluido en el límite y declarar `k8s_inventory_environment`.
