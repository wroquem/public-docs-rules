# Plantilla del controlador

`job-template.yml` aplica una plantilla de AAP/AWX mediante el módulo oficial `awx.awx.job_template`. El proyecto del controlador debe tener `ansible-platform` como raíz, para que `playbooks/deploy-k8s.yml` y `ansible.cfg` sean visibles. Un administrador instala la colección `awx.awx`, configura la autenticación del controlador mediante su mecanismo admitido y proporciona `controller_organization`, `controller_inventory`, `controller_project` y `controller_execution_environment`, `controller_template_name` y `controller_vars_file` desde un archivo de configuración administrativo. Desde `ansible-platform`:

```bash
ansible-playbook aap/job-template.yml --extra-vars @/ruta/configuracion-controlador.yml
```

El archivo administrativo es para configurar el controlador, no para lanzar el despliegue. Para cada ambiente, asigna un nombre distinto a `controller_template_name`, su inventario a `controller_inventory` y la ruta absoluta del archivo de aplicación a `controller_vars_file` (por ejemplo `/ruta/ansible-platform/vars/deploy-k8s/dev.yml`). La plantilla carga ese archivo como variables de aplicación; revisa el archivo y ejecuta el checker antes de aplicarla. Ajusta el inventario, las credenciales, el Execution Environment y el archivo para cada ambiente. La survey solo permite `deploy_k8s_app_name`; los demás valores de aplicación se actualizan en el archivo y se vuelve a aplicar la plantilla. Restringe la edición de la plantilla, del proyecto y del inventario. Comprueba la integración en el controlador antes de usarla: este repositorio no incluye credenciales ni una instalación de AAP/AWX.
