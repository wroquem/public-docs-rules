# Golden Chart k8s-app

Renderiza un Deployment y los recursos habilitados con `helm template <release> charts/k8s-app -n <namespace> -f values-<env>.yaml`. El paquete de despliegue aporta el archivo de valores; declara en `k8s_manifest_kinds` todos los tipos renderizados.

Configure `image.repository` e `image.tag` con una imagen inmutable. `config.enabled` activa un ConfigMap con las demás claves de `config`. `secret.enabled` activa un Secret con `secret.data`; proporcione sus valores mediante un mecanismo seguro, sin guardarlos en el repositorio. `serviceAccount.enabled`, `service.enabled`, `route.enabled`, `autoscaling.enabled`, `pdb.enabled`, `networkPolicy.enabled` y `pvc.enabled` habilitan sus respectivos recursos. Una Route requiere un Service existente, incluso si el chart no lo crea. El PVC se crea sin montar automáticamente.

Los valores predeterminados incluyen probes, recursos y restricciones de seguridad. Ajuste los endpoints y recursos para cada aplicación. La NetworkPolicy predeterminada deniega tráfico entrante; configure `networkPolicy.ingress` antes de activarla. Valide el resultado con `helm lint` y `helm template` antes de desplegar.
