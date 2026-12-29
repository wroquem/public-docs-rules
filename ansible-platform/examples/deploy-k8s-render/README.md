# Ejemplos strategy_deploy_k8s con render Helm activado

Once casos completos del Golden Path `strategy_deploy_k8s` con `deploy_k8s_render_manifests: true`. Cada caso trae las variables externas del playbook, los valores de render del chart `k8s-app` y el paquete `.tar.gz` ya construido, con su SHA-256 real. Todos los datos son simulados: dominios `example.com`, imágenes de un registro OCI privado (`registry.example.com`) y ningún valor real de secretos. Destino: documentación y pruebas locales; nivel: herramienta liviana; dueño: equipo de plataforma. Versión: 1.0.0.

## Cómo encaja el chart

El rol renderiza `{{ playbook_dir }}/../charts/k8s-app`. Con el playbook en `ansible-platform/playbooks/deploy-k8s.yml`, el chart es `ansible-platform/charts/k8s-app`: los ejemplos lo referencian y no lo duplican. El `values-<env>.yaml` va dentro del paquete, en su raíz, y el rol lo lee de `<directorio de trabajo>/extraido/values-<env>.yaml`. `<env>` es `deploy_k8s_environment`.

Flujo con el render activado: comprobar conectividad y conectar, descargar, verificar el SHA-256, extraer, `helm template` (release = `deploy_k8s_app_name`, namespace = `deploy_k8s_namespace`) hacia `renderizado/`, clasificar lo renderizado contra `deploy_k8s_manifest_kinds`, comprobar permisos, validar en el servidor, aplicar por grupos y esperar el rollout de las cargas.

## Qué soporta el chart y qué admite classify

| Recurso | Lo genera el chart | Lo admite `k8s_ops.classify` | Grupo de aplicación | Caso |
| --- | --- | --- | --- | --- |
| Deployment | siempre | sí | `workload` | todos |
| Service | `service.enabled` | sí | `service` | 02, 03, 06, 09, 11 |
| Route (OpenShift) | `route.enabled` (exige Service) | sí | `route` | 03, 11 |
| ConfigMap | `config.enabled` | sí | `config` | 04, 11 |
| Secret | `secret.enabled` | sí | `config` | 05, 11 |
| HorizontalPodAutoscaler | `autoscaling.enabled` | sí | `hpa` | 06, 11 |
| PodDisruptionBudget | `pdb.enabled` | sí | `base` | 07, 11 |
| ServiceAccount | `serviceAccount.enabled` | sí | `base` | 08, 11 |
| NetworkPolicy | `networkPolicy.enabled` | sí | `base` | 09, 11 |
| PersistentVolumeClaim | `pvc.enabled` | sí | `base` | 10, 11 |
| StatefulSet | no | sí | `workload` | sin caso: el chart no lo genera |
| Ingress | no | no | no aplica | fuera del chart y del catálogo |

El Deployment siempre se renderiza, por eso aparece en todos los casos. `deploy_k8s_manifest_kinds` debe listar exactamente los tipos renderizados: classify falla si falta uno o sobra otro. El grupo `base` se aplica antes que el resto, pasa por permisos y dry-run, pero no se espera como carga (solo el Deployment pasa por `rollout_status`).

## Casos

| Caso | Recursos | App y namespace | Entorno |
| --- | --- | --- | --- |
| `01-deployment` | Deployment | notificaciones-worker en demo | dev |
| `02-deployment-service` | Deployment, Service | clientes-web en demo | dev |
| `03-service-route` | Deployment, Service, Route (`pagos-api-dev.apps.example.com`) | pagos-api en demo | dev |
| `04-configmap` | Deployment, ConfigMap | notificaciones-worker en demo | dev |
| `05-secret` | Deployment, Secret | pagos-api en demo | dev |
| `06-hpa` | Deployment, Service, HorizontalPodAutoscaler | clientes-web en demo | dev |
| `07-pdb` | Deployment, PodDisruptionBudget | pagos-api en demo | dev |
| `08-serviceaccount` | Deployment, ServiceAccount | notificaciones-worker en demo | dev |
| `09-networkpolicy` | Deployment, Service, NetworkPolicy | clientes-web en demo | dev |
| `10-pvc` | Deployment, PersistentVolumeClaim | notificaciones-worker en demo | dev |
| `11-completo` | los diez tipos del chart, 4 réplicas (HPA de 4 a 10) | pagos-api en demo-prod | prod |

Estructura:

```text
examples/deploy-k8s-render/
├── construir_paquetes.py      # construye artefactos/ y escribe el SHA-256 en vars/; con --resolver sustituye secretref://
├── test_construir_paquetes.py # pruebas de la herramienta (unittest)
├── package/<caso>/values-<env>.yaml   # contenido del paquete (valores de render completos)
├── artefactos/<caso>.tar.gz   # paquete construido (values-<env>.yaml en la raíz)
├── vars/<caso>.yml            # variables externas del playbook
└── README.md
```

## Limitaciones del render

- **No es verificable con `--check`.** Con `deploy_k8s_render_manifests: true`, `helm_template` y la extracción del paquete no producen salida en check mode, así que una corrida con `--check` no valida el flujo con render. Verifique con `--syntax-check`, con `helm lint`, `helm template` y `kubeconform` (ver "Validar sin clúster") y con el dry-run server-side del rol.
- **El chart y `helm` deben existir en el Execution Environment**, donde corre localmente el host lógico de `k8s_deploy_targets`. Allí también corren la descarga, extracción y clasificación.
- **El PVC se crea, pero el chart no lo monta en el Deployment.** Los casos `10-pvc` y `11-completo` demuestran el render y la aplicación del PVC, no el consumo del volumen por el Pod.
- **Recalcule el SHA-256 tras sustituir las referencias `secretref://`.** Al sustituirlas y volver a empaquetar cambia el contenido del `.tar.gz`: use en `deploy_k8s_artifact_sha256` el SHA-256 del artefacto definitivo, el que se carga, que `construir_paquetes.py --resolver` muestra y guarda en `<caso>.sha256`. El que trae `vars/` corresponde al paquete con las referencias sin sustituir.

Los once casos usan el namespace definido en el inventario del ambiente seleccionado; ajusta ese inventario antes de ejecutar.

## Secretos

- Las credenciales se resuelven con `lookup('secret', ...)` al ejecutar. Las referencias de los ejemplos (`cluster/ocp-prod/sa-deploy-pagos-api`, `registro/robot-despliegues`) son rutas genéricas (`<ámbito>/<entorno>/<nombre>` o `<ámbito>/<objeto>`) que sirven para el proveedor central de credenciales y para el gestor compatible con KV v2 (`central_provider` y `kv_v2`): cada adaptador las traduce a su sintaxis nativa por dentro, así que cambiar `ANSIBLE_SECRET_BACKEND` basta. Con el backend de variables de entorno (`env`) el término es el nombre de una variable de entorno (`[A-Z_][A-Z0-9_]*`). Los requisitos de cada backend están en `plugins/lookup/README.md`.
- Todos los casos piden al gestor de secretos el token del clúster (`deploy_k8s_credentials.cluster`). La credencial `artifacts` (`deploy_k8s_credentials.artifacts`) autentica la descarga del paquete desde `deploy_k8s_artifact_url` (servidor de artefactos), no la extracción de imágenes desde el registro, y solo la usa `11-completo`; los demás casos descargan el paquete de forma anónima.
- El Secret del chart (casos 05 y 11) se genera desde `secret.data`, que viaja dentro del paquete. Por eso el archivo versionado solo lleva referencias `secretref://gestor-secretos/...`, y `construir_paquetes.py --resolver` las sustituye por el valor resuelto antes de empaquetar (ver "Construir el paquete con secretos resueltos"), sin dejar el valor en el repositorio. Aplicado tal cual, el paquete versionado contendría la referencia, no un secreto utilizable.

## Construir el paquete y calcular el SHA-256

Desde `ansible-platform`:

```sh
# Construir todos los paquetes y actualizar deploy_k8s_artifact_sha256 en vars/
python3 examples/deploy-k8s-render/construir_paquetes.py
# Un solo caso
python3 examples/deploy-k8s-render/construir_paquetes.py --caso 11-completo
# Comprobar sin escribir que paquetes y SHA coinciden
python3 examples/deploy-k8s-render/construir_paquetes.py --verificar
```

La construcción es determinista: el mismo contenido da siempre el mismo SHA-256. Sin el script, empaquete a mano y calcule el SHA-256 del archivo que va a cargar (el valor puede diferir del que escribe el script, porque depende del formato del tar):

```sh
cd examples/deploy-k8s-render/package/11-completo
tar --sort=name --mtime='@0' --owner=0 --group=0 --numeric-owner -cf - values-prod.yaml | gzip -n -9 > ../../artefactos/11-completo.tar.gz
sha256sum ../../artefactos/11-completo.tar.gz
```

El `values-<env>.yaml` debe quedar en la raíz del `.tar.gz`, sin directorio contenedor. Cargue el paquete en el servidor de artefactos y use esa URL en `deploy_k8s_artifact_url`; el SHA-256 de `deploy_k8s_artifact_sha256` debe ser el del archivo cargado.

## Construir el paquete con secretos resueltos

Los casos `05-secret` y `11-completo` llevan referencias `secretref://gestor-secretos/...` en `secret.data`. Para generar el paquete que se carga, `construir_paquetes.py` acepta `--resolver`:

```sh
# El archivo de valores vive fuera del repositorio; la ruta también puede venir de DEPLOY_K8S_RESOLVER
python3 examples/deploy-k8s-render/construir_paquetes.py \
  --resolver /ruta/privada/valores.json --salida /ruta/privada/paquetes --caso 05-secret
```

- `valores.json` es un objeto JSON `{"secretref://gestor-secretos/pagos/dev/pagos-api#db_password": "<valor>", ...}` con una entrada por referencia. Lo produce su paso privado de resolución (por ejemplo, leyendo el backend con `lookup('secret', ...)`); nunca se versiona.
- La herramienta sustituye las referencias en una copia temporal (cada valor queda como escalar YAML entre comillas), construye el paquete y lo escribe, junto con `<caso>.sha256`, en `--salida` (o `DEPLOY_K8S_SALIDA`) con permisos `0600`. Muestra la ruta y el SHA-256 sin mostrar valores.
- Falla si alguna referencia queda sin resolver, si `--resolver` o `--salida` caen dentro del repositorio, si un destino de `--salida` es un enlace simbólico (no se sigue), o si se combina con `--verificar`. Si el paquete o el `.sha256` ya existen, se reemplazan y quedan también con permisos `0600`. No modifica `artefactos/` ni `vars/`.
- Cargue el paquete de `--salida` y use su SHA-256 en `deploy_k8s_artifact_sha256` (por ejemplo con `-e`), no el de `vars/`.

Pruebas de la herramienta, desde `ansible-platform/examples/deploy-k8s-render`: `python3 -m unittest test_construir_paquetes`.

## Invocaciones

Desde `ansible-platform`, un comando por caso:

```sh
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/01-deployment.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/02-deployment-service.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/03-service-route.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/04-configmap.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/05-secret.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/06-hpa.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/07-pdb.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/08-serviceaccount.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/09-networkpolicy.yml
ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/10-pvc.yml
ansible-playbook -i inventories/prod/hosts.yml playbooks/deploy-k8s.yml -e @examples/deploy-k8s-render/vars/11-completo.yml
```

El caso `11-completo` es de prod: en un despliegue real use el inventario y las credenciales de prod. El host lógico usa conexión local y `helm` debe estar en el PATH del Execution Environment.

## Validar sin clúster

1. Render y esquema, por caso (ejemplo con el completo):

   ```sh
   helm lint charts/k8s-app -f examples/deploy-k8s-render/package/11-completo/values-prod.yaml
   helm template pagos-api charts/k8s-app -n pagos-prod -f examples/deploy-k8s-render/package/11-completo/values-prod.yaml | kubeconform -strict -summary -skip Route
   ```

   `kubeconform` no trae el esquema de la Route de OpenShift: se omite con `-skip Route`.
2. Para comprobar la sintaxis sin contactar un clúster, desde `ansible-platform`:

   ```sh
   ansible-playbook -i inventories/dev/hosts.yml playbooks/deploy-k8s.yml --syntax-check -e @examples/deploy-k8s-render/vars/01-deployment.yml
   ```

   La ejecución normal conecta con el clúster antes de descargar; para probar el flujo completo se necesita un clúster de pruebas y un inventario propio.
3. Para probar la descarga, integridad, extracción y render por separado sin clúster, sirva los paquetes en otra terminal:

   ```sh
   python3 -m http.server 8099 --bind 127.0.0.1 --directory examples/deploy-k8s-render/artefactos
   ```

   Desde `ansible-platform`, descargue el caso 02 en un directorio temporal y compare su suma con la del archivo de aplicación antes de extraerlo:

   ```sh
   tmpdir=$(mktemp -d)
   python3 -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])' \
     http://127.0.0.1:8099/02-deployment-service.tar.gz "$tmpdir/paquete.tar.gz"
   sha256sum "$tmpdir/paquete.tar.gz"
   # Compare el SHA-256 mostrado con deploy_k8s_artifact_sha256 en vars/02-deployment-service.yml.
   tar -xzf "$tmpdir/paquete.tar.gz" -C "$tmpdir"
   helm template clientes-web charts/k8s-app -n demo -f "$tmpdir/values-dev.yaml"
   ```

   Detenga la prueba si las sumas no coinciden. Elimine el directorio temporal al terminar. Esta prueba independiente no ejecuta el rol ni simula la API.
