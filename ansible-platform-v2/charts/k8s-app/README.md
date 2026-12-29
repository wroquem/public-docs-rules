# k8s-app

Chart genérico de aplicación. Los valores se validan con `values.schema.json`:
réplicas, repositorio y digest de imagen, puerto y referencias de secretos.
Las referencias deben estar autorizadas y los secretos existir previamente en el
namespace; las claves del mapa identifican variables de entorno y sus valores
identifican secretos de Kubernetes con la clave `value`. No incluir valores sensibles.

```sh
helm lint charts/k8s-app
helm template orders charts/k8s-app -f deployment/values.yaml
```
