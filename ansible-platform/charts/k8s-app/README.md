# Golden Chart k8s-app

Renderiza un Deployment y los recursos habilitados con valores externos por entorno. Declare en `k8s_manifest_kinds` todos los tipos renderizados. El esquema valida los campos obligatorios y los necesarios para cada recurso habilitado.

Configure una imagen inmutable, probes, recursos y restricciones de seguridad adecuados para la aplicación. `config.enabled` activa un ConfigMap; `secret.enabled` activa un Secret cuyos valores deben suministrarse de forma segura, sin guardarlos en el repositorio. Una Route requiere un Service existente. El PVC se crea sin montar automáticamente. Configure `networkPolicy.ingress` para controlar el tráfico entrante.

Desde la raíz del repositorio, valide el ejemplo de desarrollo:

```sh
helm lint ansible-platform/charts/k8s-app -f ansible-platform/vars/deploy-k8s/values-dev.yaml
helm template app-demo ansible-platform/charts/k8s-app -f ansible-platform/vars/deploy-k8s/values-dev.yaml
```

El paquete de despliegue debe proporcionar su propio archivo `values-<env>.yaml`.

## Recursos que genera y su clasificación

| Recurso | Se activa con | Grupo en `k8s_ops.classify` |
| --- | --- | --- |
| Deployment | siempre | `workload` |
| Service | `service.enabled` | `service` |
| Route (OpenShift) | `route.enabled` | `route` |
| ConfigMap | `config.enabled` | `config` |
| Secret | `secret.enabled` | `config` |
| HorizontalPodAutoscaler | `autoscaling.enabled` | `hpa` |
| PodDisruptionBudget | `pdb.enabled` | `base` |
| ServiceAccount | `serviceAccount.enabled` | `base` |
| NetworkPolicy | `networkPolicy.enabled` | `base` |
| PersistentVolumeClaim | `pvc.enabled` | `base` |

El catálogo de `classify` también admite StatefulSet, que este chart no genera, y no admite Ingress. Con `deploy_k8s_render_manifests: true`, `deploy_k8s_manifest_kinds` debe listar exactamente los tipos que produce el `values-<env>.yaml` del paquete.

Los casos completos, uno por recurso y uno con todos, están en `ansible-platform/examples/deploy-k8s-render/`.
