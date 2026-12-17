# Documentación de despliegue

Referencia para desplegar en OpenShift con `oc` mediante la API, aplicar objetos YAML y ejecutar el golden path de Ansible. Los datos de ejemplo son ficticios.

| Documento | Descripción |
| --- | --- |
| [OpenShift con oc y la API](docs/openshift/buenas-practicas-despliegue-oc-api/index.html) ([versión Markdown](docs/openshift/buenas-practicas-despliegue-oc-api/index.md)) | Autenticación, RBAC, despliegue y verificación. |
| [Objetos YAML](docs/kubernetes/buenas-practicas-objetos-yaml/index.html) ([versión Markdown](docs/kubernetes/buenas-practicas-objetos-yaml/index.md)) | Aplicación declarativa y catálogo de 29 recursos. |
| [Golden path con Ansible](docs/ansible/golden-path-deploy-k8s/index.html) ([versión Markdown](docs/ansible/golden-path-deploy-k8s/index.md)) | Capas, inventario, estrategia, validación de manifiestos, conectividad, escenarios, recuperación y renderizado opcional con Helm. |

La portada es `index.html`, los documentos están en `docs/` y la plantilla de inventario acompaña al golden path. Abre `index.html` con doble clic para consultar el conjunto sin servidor ni internet. Los enlaces externos requieren conexión.

Responsable: Warren Roque (GitHub: wroquem). Última revisión: 2026-12-17. Licencia: [CC BY 4.0](LICENSE).
