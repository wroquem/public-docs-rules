# Documentación de despliegue

Referencia para desplegar en OpenShift con `oc` mediante la API, aplicar objetos YAML y ejecutar el golden path de Ansible. Los datos de ejemplo son ficticios.

| Documento | Descripción |
| --- | --- |
| [OpenShift con oc y la API](docs/openshift/buenas-practicas-despliegue-oc-api/index.html) ([versión Markdown](docs/openshift/buenas-practicas-despliegue-oc-api/index.md)) | Autenticación, RBAC, despliegue y verificación. |
| [Objetos YAML](docs/kubernetes/buenas-practicas-objetos-yaml/index.html) ([versión Markdown](docs/kubernetes/buenas-practicas-objetos-yaml/index.md)) | Aplicación declarativa y catálogo de 29 recursos. |
| [Golden path con Ansible](docs/ansible/golden-path-deploy-k8s/index.html) ([versión Markdown](docs/ansible/golden-path-deploy-k8s/index.md)) | Capas, inventario, estrategia, validación de manifiestos, conectividad, recuperación y renderizado opcional con Helm. |
| [Golden Path v2](docs/ansible/golden-path-v2/index.html) ([versión Markdown](docs/ansible/golden-path-v2/index.md)) | Entrada común para las familias de despliegue. |
| [Golden Path v2 para principiantes](docs/ansible/golden-path-v2/guia-principiantes.html) ([versión Markdown](docs/ansible/golden-path-v2/guia-principiantes.md)) | Guía del nivel playbook: playbook, estrategia, rol atómico, variables, dispatcher, ejecución local, fallos y un ejercicio en Kubernetes y OpenShift. |
| [Estrategia de credenciales y secretos](docs/ansible/estrategia-credenciales-secretos/index.html) ([versión Markdown](docs/ansible/estrategia-credenciales-secretos/index.md)) | Arquitectura de tres planos, integración con un proveedor central de credenciales y ciclo de vida de secretos. |

La portada es `index.html`, los documentos están en `docs/` y la plantilla de inventario acompaña al golden path. Abre `index.html` con doble clic para consultar el conjunto sin servidor ni internet. Los enlaces externos requieren conexión.

Responsable: equipo de plataforma. Última revisión: 2026-12-17. Licencia: [CC BY 4.0](LICENSE).

[Versiones anteriores: v1](docs/ansible/v1/README.md)

`ansible-platform/` contiene la implementación v1, respaldada por el tag `golden-path-v1.0.0` y su Release. `ansible-platform-v2/` contiene la implementación v2.

La v2 dispone únicamente del inventario `dev`.
