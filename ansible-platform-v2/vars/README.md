# Plantillas del contrato de proyecto

Cada YAML de esta carpeta contiene dos documentos separados por `---`: primero
`.deploy/golden-path.yaml` y después el archivo nativo identificado en el comentario.
Copie cada documento a su archivo correspondiente en `.deploy/` y ajuste los valores
para el proyecto. Los ejemplos incluyen también las claves opcionales; sustituya o
elimine las que no necesite. Los esquemas JSON son la fuente de verdad y las pruebas
verifican la cobertura de atributos y sus comentarios.

Estas son plantillas de configuración del proyecto, no variables que Ansible deba
cargar. Esta carpeta raíz es distinta de `roles/<rol>/vars/`, que contiene variables
internas de cada rol. Ningún playbook, inventario ni configuración de v2 debe incluir
esta carpeta. Los recursos OpenAPI y de migración referenciados permanecen dentro de
`.deploy/`, pero no son archivos de configuración adicionales.
