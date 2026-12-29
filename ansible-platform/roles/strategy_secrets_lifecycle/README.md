# strategy_secrets_lifecycle

Audita y rota secretos en el nodo de control. Nivel: herramienta liviana. Dueño: equipo de plataforma. Versión: 1.0.0.

Ejecute `ansible-navigator run playbooks/secrets-lifecycle.yml -i inventories/dev/hosts.yml --extra-vars @vars/secrets-lifecycle/example-multivault.yml --penv SECRETS_ADMIN_USERNAME --penv SECRETS_ADMIN_PASSWORD`. Las variables obligatorias y los campos de cada ítem están en `meta/argument_specs.yml`. El informe `strategy_secrets_lifecycle_report` contiene únicamente metadatos. Proporcione credenciales mediante variables de entorno protegidas.
