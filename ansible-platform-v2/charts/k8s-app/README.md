# k8s-app

Chart genérico de aplicación. Los valores se validan con `values.schema.json`:
réplicas, repositorio y digest de imagen, puerto y referencias de secretos.
Las referencias deben estar autorizadas y los secretos existir previamente en el
namespace; las claves del mapa identifican variables de entorno y sus valores
identifican secretos de Kubernetes con la clave `value`. No incluir valores sensibles.

Compatibilidad con OpenShift:

- El pod corre como no root, sin escalada de privilegios, sin capacidades y con
  `seccompProfile: RuntimeDefault`, y no fija `runAsUser` ni `fsGroup`: la SCC
  `restricted-v2` asigna un UID arbitrario con GID 0. La imagen debe correr como
  no root, con permisos de grupo 0 en sus directorios de escritura y con un
  puerto mayor que 1024.
- `route.enabled: true` crea una `Route` (`route.openshift.io/v1`) hacia el
  servicio, con TLS (`edge` o `passthrough`) y redirección de HTTP. Con `passthrough` la aplicación debe servir TLS en el puerto del servicio y presentar su certificado; el chart no lo verifica. Solo para
  OpenShift: en Kubernetes puro la Route falla porque no existe el CRD.
- El chart no usa `DeploymentConfig`.

```sh
helm lint charts/k8s-app
helm template orders charts/k8s-app -f .deploy/values.yaml
```
