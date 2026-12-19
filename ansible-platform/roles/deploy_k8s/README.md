# deploy_k8s

Despliega un paquete de manifiestos Kubernetes desde JFrog Artifactory. El playbook recibe `target` y el rol recibe únicamente entradas con prefijo `deploy_k8s_`; el contrato y sus tipos están en `meta/argument_specs.yml`. El archivo `vars/deploy-k8s/dev.yml` contiene un ejemplo completo.

El rol valida entradas, comprueba conectividad y obtiene secretos de CyberArk. Descarga y verifica el artefacto, extrae el paquete y, si `deploy_k8s_render_manifests` está activo, renderiza el chart. Clasifica los manifiestos, comprueba permisos y ejecuta un dry-run antes de aplicar los objetos. Espera los rollouts y puede comprobar una URL de salud. Ante un fallo revierte los objetos aplicados y publica `deploy_k8s_result`.

La configuración estable se agrupa en `deploy_k8s_cluster`, `deploy_k8s_secrets`, `deploy_k8s_lock`, `deploy_k8s_token`, `deploy_k8s_record` y, opcionalmente, `deploy_k8s_health`. `deploy_k8s_secrets.names` admite `jfrog_repo` para descargas autenticadas. Las credenciales se obtienen del entorno o de `secrets_ops`; no se introducen como variables de ejecución. Para CyberArk configure `CYBERARK_APP_ID` y, para escritura mediante PVWA, `CYBERARK_PVWA_USERNAME` y `CYBERARK_PVWA_AUTH`.

Desde `ansible-platform`:

```sh
export CYBERARK_APP_ID=app-demo-ccp
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @vars/deploy-k8s/dev.yml
```
