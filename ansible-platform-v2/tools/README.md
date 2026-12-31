# Validadores de plataforma v2

Herramientas Python de nivel liviano para validar contratos, capas y variables de conexión en la cadena de entrega. Destino: repositorio de la plataforma v2. Dueño: equipo mantenedor de la plataforma. Versión: 1.0.0.

Con las dependencias de `requirements-dev.txt` instaladas, ejecutar desde la raíz:

```text
python ansible-platform-v2/tools/check_playbook_layers.py
python ansible-platform-v2/tools/check_connection_vars.py
python ansible-platform-v2/tools/validate_v2_contracts.py
```

Jinja se rechaza en datos de despliegue; las tareas Ansible y las plantillas Helm lo necesitan para funcionar.

## Verificación de la firma del entorno de ejecución

`verify_ee_signature.py` exige que `ansible-navigator.yml` y `aap/container-group.yml` usen la misma imagen inmutable por digest (rechaza etiquetas y el digest de ejemplo), ejecuta `cosign verify --key <clave pública>` sobre esa referencia y comprueba que el payload firmado nombre el mismo digest. Con `--run PLAYBOOK` ejecuta `ansible-navigator run` por sí mismo, con la referencia verificada como imagen (`--eei`), de modo que no puede usarse otra; solo se admiten las opciones `--mode`, `-i/--inventory`, `-e/--extra-vars` y `-l/--limit`, `--syntax-check`, `--list-tasks` y `--check`; cualquier otra, incluida `--eei`, se rechaza:

```text
python ansible-platform-v2/tools/verify_ee_signature.py --key /etc/golden-path/ee-signing.pub \
  --run ansible-platform-v2/playbooks/golden-path.yml
```

Al ejecutar con `--run`, el proceso usa explícitamente el archivo `ansible-navigator.yml` del directorio de plataforma indicado por `--root`, que debe ser de confianza y estar protegido contra modificaciones. Este es el único camino de ejecución local soportado. El aprovisionamiento soportado usa `provision_ee.py`, que verifica antes de aplicar el EE y el grupo de contenedores. AAP descarga la imagen por su cuenta; falta imponer la firma mediante una política de admisión en el clúster. Las pruebas usan un `cosign` falso; la verificación contra el registro y la clave reales debe hacerse en el entorno.

Las rutas relativas del playbook y de `ansible.cfg` se resuelven desde el directorio actual. El motor de contenedores y su configuración también deben ser de confianza. Por seguridad no se admiten valores de opciones que comiencen con `-`.

## Paridad de guías

`check_doc_parity.py` compara las guías Markdown con sus pares HTML fuera del archivo v1. Revisa encabezados, ejemplos cercados, filas de tablas, párrafos y elementos de listas por orden y sección, destinos de enlaces en orden, y la cantidad de diagramas. Normaliza las extensiones locales Markdown/HTML y el par histórico `v1/README.md` e `index.html`; no verifica que exista cada destino. Requiere `Markdown`, incluido en `requirements-dev.txt`. Las zonas de navegación se tratan por separado. El control no compara el formato en línea ni el significado de los diagramas; esas diferencias necesitan revisión adicional.

`check_ee_policy.py` comprueba los comandos documentados, las referencias por digest coincidentes y la opción obligatoria de clave. Se ejecuta también en las pruebas de integración continua. `provision_ee.py` exige la firma antes de aprovisionar el EE y el grupo; sus requisitos y uso están en `aap/README.md`.
