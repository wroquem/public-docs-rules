# websphere_ops

Requiere un adaptador ejecutable instalado por el operador para el servidor correspondiente. Recibe por argv la operación y los parámetros en el orden indicado en cada tarea; recibe por stdin JSON con `username` y `password`. `rollback` restaura el snapshot previamente creado por el llamador. El adaptador debe devolver un código distinto de cero ante fallos y tratar los secretos de forma segura.

Las variables obligatorias y sus tipos están en `meta/argument_specs.yml`. El llamador gestiona snapshots, credenciales y coordinación; los errores se propagan. No hay valores predeterminados.
