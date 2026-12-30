# k8s_ops

`deploy` instala o actualiza un chart con un archivo values nativo; `rollback`
restaura una revisión Helm; `project` crea el namespace (Kubernetes) o el
Project (OpenShift, con `ProjectRequest`) si no existe. Ejecutar en un host con
Helm, la colección `kubernetes.core`, acceso al chart y al archivo de
configuración de Kubernetes. El llamador proporciona las variables obligatorias
descritas en `meta/argument_specs.yml` y protege el archivo kubeconfig.

OpenShift se soporta con el mismo rol y el mismo chart, sin adaptador propio.
La plataforma decide en el destino de `gp_platform.targets.k8s`:

- `distribution: openshift` (por defecto `kubernetes`) elige Project en lugar de namespace.
- `ensure_namespace: true` (por defecto `false`) ejecuta `project` antes de `deploy`.
  Lo fija la plataforma, no el repositorio del proyecto, porque crear un
  namespace o Project exige permisos que el repositorio no debe poder pedir.

No se usa `DeploymentConfig`: el chart crea un `Deployment`.
