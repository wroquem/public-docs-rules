# lock_ops

Adquiere y libera leases locales con registro persistente de solicitudes. El backend
`file_lease` sirve únicamente para laboratorio local: no comparte estado entre pods.
La adquisición espera hasta 300 segundos y reintenta cada 5 segundos; el agotamiento
produce un error explícito. El lease local no se renueva y su TTL debe superar la
duración del trabajo.

Destino: controlador Ansible. Nivel: rol compartido de producción. Dueño: equipo de plataforma.
Entradas y puntos de entrada: véase `meta/argument_specs.yml`. Usar mediante `include_role` con `tasks_from`.
