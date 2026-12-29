# Validadores de plataforma v2

Herramientas Python de nivel liviano para validar contratos, capas y variables de conexión en la cadena de entrega. Destino: repositorio de la plataforma v2. Dueño: equipo mantenedor de la plataforma. Versión: 1.0.0.

Con las dependencias de `requirements-dev.txt` instaladas, ejecutar desde la raíz:

```text
python ansible-platform-v2/tools/check_playbook_layers.py
python ansible-platform-v2/tools/check_connection_vars.py
python ansible-platform-v2/tools/validate_v2_contracts.py
```

Jinja se rechaza en datos de despliegue; las tareas Ansible y las plantillas Helm lo necesitan para funcionar.
