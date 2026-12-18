# strategy_deploy_k8s

Despliega un paquete tar.gz de manifiestos en varios namespaces. Las entradas del Job Template `target`, `app_name`, `namespace`, `artifact_url`, `artifact_sha256` y `k8s_manifest_kinds` son obligatorias y constituyen una excepción al prefijo habitual. `k8s_manifest_kinds` declara tipos que deben aparecer en el paquete; no filtra objetos. Se aplican también los tipos permitidos no declarados con un aviso. Los tipos ausentes o fuera del catálogo se rechazan antes de aplicar. `k8s_restart_after_config` habilita el reinicio tras cambios exclusivos de configuración.

La clasificación del paquete se completa antes de conectar al clúster; `check_rules.py` admite la conexión dentro del bloque para esta estrategia porque el rescue solo revierte objetos aplicados; si falla, el registro conserva el resultado `fallido` sin vuelta atrás. La declaración abarca todos los namespaces del paquete. El orden por namespace es configuración, servicios, cargas, escaladores y rutas.

Cada host usa el directorio de trabajo `work_dir/app/sha/<host>`, con su nombre de inventario, para aislar sus archivos. El ajuste `artifact_workspace_min_mb` exige espacio libre en MiB en `strategy_deploy_k8s_work_dir`, en el nodo donde corre el playbook, para descargar y extraer el artefacto; no mide espacio en el destino ni en el clúster. Los demás ajustes usan el prefijo `strategy_deploy_k8s_`; consulte `vars/deploy-k8s/dev.yml`. Las credenciales provienen del entorno o de `secrets_ops`, nunca de variables de ejecución. La guarda rechaza toda variable visible con valor cuyo nombre contenga, sin distinguir mayúsculas, password, passwd, token, secret, api_key, client_key o kubeconfig, excepto las variables propias de `secrets_ops`, e incluye las de inventario como `ansible_become_password`; por eso esas variables no deben estar definidas para los hosts objetivo de esta estrategia. El adaptador CyberArk requiere integración.

La estrategia comprueba conectividad al repositorio, clúster y CyberArk y lee los secretos configurados con `secrets_ops.read`. Descarga el paquete con `file_ops.download` y verifica su SHA-256. Si `strategy_deploy_k8s_secrets` incluye `jfrog_repo`, usa `download_auth` con su usuario y token; ante 401 o 403 lee de nuevo ese secreto y reintenta una vez. Un segundo rechazo produce `ERR_AUTH_REJECTED`.

Tras extraer el paquete, `strategy_deploy_k8s_render_manifests: true` ejecuta `k8s_ops.render_manifests` con el Golden Chart y `values-<entorno>.yaml`; con `false` clasifica los manifiestos extraídos. `k8s_ops.classify` valida tipos y rechaza marcadores Jinja antes de conectar. Después de comprobar permisos, `k8s_ops.dry_run` valida los objetos en el servidor antes de aplicar. Tras un cambio exclusivo de configuración se reinician las cargas afectadas; `strategy_deploy_k8s_restart_targets` permite añadir cargas externas. La vuelta atrás restaura el estado previo o elimina objetos nuevos.

## Precedencia de variables

El target debe ser un único nodo de ejecución local con acceso al API; el lock y el registro se escriben en ese nodo.

Los valores específicos de cada entorno pueden definirse en `group_vars` o `host_vars`. En el lab se usa `vars/deploy-k8s/<entorno>.yml`, pasado con `-e @` como en las demás estrategias. Las opciones obligatorias de conexión y entorno se suministran en el inventario o el archivo de entorno; las opciones opcionales se resuelven dentro del rol en las tareas o mediante `vars/main.yml`; el lab prohíbe directorios `defaults/` mediante `check_rules.py`.

Las extra_vars del Job Template tienen la máxima precedencia. El archivo pasado con `-e @` también aporta extra_vars: si se suministran varias fuentes de extra_vars, el valor definido en último lugar prevalece. Configure el Job Template para que sus entradas se apliquen después del archivo de entorno.

## Ejemplos de Job Template

Solo ConfigMap. Los siguientes cuerpos muestran las entradas obligatorias; el checksum representa el SHA-256 del paquete.

```json
{"target":"localhost","app_name":"app-demo","namespace":"demo","artifact_url":"https://artifacts.example.com/app.tar.gz","artifact_sha256":"0000000000000000000000000000000000000000000000000000000000000000","k8s_manifest_kinds":["ConfigMap"],"k8s_restart_after_config":false}
```

Solo Deployment:

```json
{"target":"localhost","app_name":"app-demo","namespace":"demo","artifact_url":"https://artifacts.example.com/app.tar.gz","artifact_sha256":"0000000000000000000000000000000000000000000000000000000000000000","k8s_manifest_kinds":["Deployment"]}
```

ConfigMap y Deployment:

```json
{"target":"localhost","app_name":"app-demo","namespace":"demo","artifact_url":"https://artifacts.example.com/app.tar.gz","artifact_sha256":"0000000000000000000000000000000000000000000000000000000000000000","k8s_manifest_kinds":["ConfigMap","Deployment"]}
```

Varios namespaces, declarados en los propios manifiestos:

```json
{"target":"localhost","app_name":"app-demo","namespace":"demo","artifact_url":"https://artifacts.example.com/app.tar.gz","artifact_sha256":"0000000000000000000000000000000000000000000000000000000000000000","k8s_manifest_kinds":["ConfigMap","Deployment"]}
```

El registro representa la versión como tres enteros decimales obtenidos de los primeros doce dígitos hexadecimales del SHA-256, en grupos de cuatro. `artifact_checksum` conserva el SHA-256 completo y es el identificador real del artefacto.

Los secretos `token`, `client_key` y `password` se obtienen mediante `secrets_ops`; también se admiten `K8S_AUTH_API_KEY`, `K8S_AUTH_KEY_FILE` y `K8S_AUTH_PASSWORD` desde el entorno de la credencial.

## Token de conexión

Con autenticación por token, la estrategia consulta el clúster en solo lectura y comprueba localmente el vencimiento antes de conectar para desplegar. `strategy_deploy_k8s_token_check` activa la comprobación por defecto; `strategy_deploy_k8s_token_min_days` fija el umbral, por defecto 15 días. Si el token funciona pero vence pronto, se solicita otro para el ServiceAccount propio indicado por `strategy_deploy_k8s_token_serviceaccount` (namespace y name). `strategy_deploy_k8s_token_duration` solicita 2592000 segundos por defecto; el servidor puede acortar esa duración. El token nuevo se comprueba y guarda en el mismo gestor y ubicación de origen antes de usarlo.

El administrador del clúster debe conceder una sola vez al ServiceAccount permiso `create` sobre `serviceaccounts/token` de sí mismo, restringido por `resourceNames` a su propio nombre. TokenRequest no revoca el token anterior. No hay una rutina programada aparte. Los tokens opacos que funcionan continúan con un aviso: no se pueden renovar automáticamente sin un vencimiento legible.

Si el token está vencido o no funciona, no puede renovarse con él. Si falta el gestor de origen o el ServiceAccount, o falla la solicitud, la comprobación del token nuevo o su escritura, el despliegue termina antes de conectar y modificar objetos, registra el fallo y libera el lock. Un token procedente del entorno no tiene gestor de origen para guardar una renovación.

Si el servidor acorta la duración del token renovado por debajo del umbral, se avisa y se continúa si funciona, tiene vencimiento legible y vence después del anterior. En modo check solo se comprueba el token y no se renueva.

El flujo valida conectividad, lee secretos CCP y realiza dry-run antes de aplicar. `strategy_deploy_k8s_render_manifests` habilita el chart opcional.
