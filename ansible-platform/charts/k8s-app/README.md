# Golden Chart k8s-app

Renderiza un Deployment y los recursos habilitados con valores externos por entorno. Declare en `k8s_manifest_kinds` todos los tipos renderizados. El esquema valida los campos obligatorios y los necesarios para cada recurso habilitado.

Configure una imagen inmutable, probes, recursos y restricciones de seguridad adecuados para la aplicación. `config.enabled` activa un ConfigMap; `secret.enabled` activa un Secret cuyos valores deben suministrarse de forma segura, sin guardarlos en el repositorio. Una Route requiere un Service existente. El PVC se crea sin montar automáticamente. Configure `networkPolicy.ingress` para controlar el tráfico entrante.

Desde la raíz del repositorio, valide el ejemplo de desarrollo:

```sh
helm lint ansible-platform/charts/k8s-app -f ansible-platform/vars/deploy-k8s/values-dev.yaml
helm template app-demo ansible-platform/charts/k8s-app -f ansible-platform/vars/deploy-k8s/values-dev.yaml
```

El paquete de despliegue debe proporcionar su propio archivo `values-<env>.yaml`.
