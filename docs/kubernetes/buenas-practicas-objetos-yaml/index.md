# Buenas prácticas para objetos YAML

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../../ansible/golden-path-deploy-k8s/index.md) · Versión HTML: [index.html](index.html)

> **Estado y límites.** Usa este catálogo como referencia; valida las API disponibles, permisos y manifiestos en tu clúster. Los ejemplos son mínimos y no se han probado en un clúster real.

## Aplicación y validación

Aplica el estado deseado de forma declarativa y reutiliza nombres y gestor de campos estables. Investiga los conflictos de propiedad de server-side apply antes de resolverlos. Ordena las dependencias: Namespace o Project; ServiceAccount y RBAC; Secrets y ConfigMaps; almacenamiento; workloads; Services; y Route. Ajusta el orden a las dependencias y políticas del clúster.

```bash
oc apply --dry-run=client -f manifiestos/
oc apply --dry-run=server -f manifiestos/
kubeconform -strict -summary manifiestos/
oc diff -f manifiestos/
oc apply -f manifiestos/
oc apply --server-side --field-manager=entrega -f manifiestos/
```

La validación cliente y kubeconform no sustituyen la validación del servidor; incorpora esquemas de CRD y recursos de OpenShift compatibles. Revisa el resultado de `oc diff` antes de aplicar. Un mismo manifiesto aplicado repetidamente debe converger; evita reinicios incondicionales. Fija imágenes por digest y conserva Secrets fuera de Git. Consulta las reglas y ejemplos de [autenticación, RBAC, rollout, sondas y recursos](../../openshift/buenas-practicas-despliegue-oc-api/index.md).

Consulta los [ejemplos de manifiestos y combinaciones con oc](../../openshift/buenas-practicas-despliegue-oc-api/index.md#manifiestos).

## Etiquetas y anotaciones

Identifica los objetos con etiquetas consistentes `app.kubernetes.io/name`, `app.kubernetes.io/instance`, `app.kubernetes.io/version` y `app.kubernetes.io/managed-by`; usa anotaciones para metadatos que no se utilicen en selección.

Fuentes: [Etiquetas recomendadas de Kubernetes](https://kubernetes.io/docs/concepts/overview/working-with-objects/common-labels/), [Configuración declarativa](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/), [Server-side apply](https://kubernetes.io/docs/reference/using-api/server-side-apply/), [apply y dry-run](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_apply/), [diff](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_diff/) y [anotaciones](https://kubernetes.io/docs/concepts/overview/working-with-objects/annotations/).

<a id="objetos"></a>
## Tipos de objetos YAML

Descubre los recursos disponibles y su ámbito; la disponibilidad depende de la versión y capacidades del clúster. La salida de api-resources muestra grupo, versión y nombre plural; combina esos datos con el descubrimiento REST para construir rutas. Los ejemplos son mínimos, independientes y pueden requerir dependencias, autorizaciones, almacenamiento o políticas de admisión. Sustituye el marcador de digest por un SHA-256 real verificado del registro.

```bash
oc api-resources
oc api-resources --namespaced=true
oc api-resources --namespaced=false
oc api-versions
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/apis/apps/v1'
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/api/v1'
```

Fuente: [Kubernetes API Reference](https://kubernetes.io/docs/reference/kubernetes-api/), [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index), [Kubernetes: Kubernetes API Concepts](https://kubernetes.io/docs/reference/using-api/api-concepts/).

**Resumen de recursos y rutas de colección**

| Objeto | apiVersion | Ámbito | Ruta de API |
| --- | --- | --- | --- |
| [Namespace](#namespace) | `v1` | clúster | `/api/v1/namespaces` |
| [Project (OpenShift)](#project) | `project.openshift.io/v1` | clúster | `/apis/project.openshift.io/v1/projects` |
| [Deployment](#deployment) | `apps/v1` | namespace | `/apis/apps/v1/namespaces/{namespace}/deployments` |
| [StatefulSet](#statefulset) | `apps/v1` | namespace | `/apis/apps/v1/namespaces/{namespace}/statefulsets` |
| [DaemonSet](#daemonset) | `apps/v1` | namespace | `/apis/apps/v1/namespaces/{namespace}/daemonsets` |
| [Job](#job) | `batch/v1` | namespace | `/apis/batch/v1/namespaces/{namespace}/jobs` |
| [CronJob](#cronjob) | `batch/v1` | namespace | `/apis/batch/v1/namespaces/{namespace}/cronjobs` |
| [Pod](#pod) | `v1` | namespace | `/api/v1/namespaces/{namespace}/pods` |
| [Service](#service) | `v1` | namespace | `/api/v1/namespaces/{namespace}/services` |
| [ConfigMap](#configmap) | `v1` | namespace | `/api/v1/namespaces/{namespace}/configmaps` |
| [Secret](#secret) | `v1` | namespace | `/api/v1/namespaces/{namespace}/secrets` |
| [PersistentVolumeClaim](#persistentvolumeclaim) | `v1` | namespace | `/api/v1/namespaces/{namespace}/persistentvolumeclaims` |
| [ServiceAccount](#serviceaccount) | `v1` | namespace | `/api/v1/namespaces/{namespace}/serviceaccounts` |
| [Role](#role) | `rbac.authorization.k8s.io/v1` | namespace | `/apis/rbac.authorization.k8s.io/v1/namespaces/{namespace}/roles` |
| [RoleBinding](#rolebinding) | `rbac.authorization.k8s.io/v1` | namespace | `/apis/rbac.authorization.k8s.io/v1/namespaces/{namespace}/rolebindings` |
| [ClusterRole](#clusterrole) | `rbac.authorization.k8s.io/v1` | clúster | `/apis/rbac.authorization.k8s.io/v1/clusterroles` |
| [NetworkPolicy](#networkpolicy) | `networking.k8s.io/v1` | namespace | `/apis/networking.k8s.io/v1/namespaces/{namespace}/networkpolicies` |
| [HorizontalPodAutoscaler](#horizontalpodautoscaler) | `autoscaling/v2` | namespace | `/apis/autoscaling/v2/namespaces/{namespace}/horizontalpodautoscalers` |
| [PodDisruptionBudget](#poddisruptionbudget) | `policy/v1` | namespace | `/apis/policy/v1/namespaces/{namespace}/poddisruptionbudgets` |
| [ResourceQuota](#resourcequota) | `v1` | namespace | `/api/v1/namespaces/{namespace}/resourcequotas` |
| [LimitRange](#limitrange) | `v1` | namespace | `/api/v1/namespaces/{namespace}/limitranges` |
| [Route](#route) | `route.openshift.io/v1` | namespace | `/apis/route.openshift.io/v1/namespaces/{namespace}/routes` |
| [DeploymentConfig](#deploymentconfig) | `apps.openshift.io/v1` | namespace | `/apis/apps.openshift.io/v1/namespaces/{namespace}/deploymentconfigs` |
| [ImageStream](#imagestream) | `image.openshift.io/v1` | namespace | `/apis/image.openshift.io/v1/namespaces/{namespace}/imagestreams` |
| [ImageStreamTag](#imagestreamtag) | `image.openshift.io/v1` | namespace | `/apis/image.openshift.io/v1/namespaces/{namespace}/imagestreamtags` |
| [BuildConfig](#buildconfig) | `build.openshift.io/v1` | namespace | `/apis/build.openshift.io/v1/namespaces/{namespace}/buildconfigs` |
| [Template](#template) | `template.openshift.io/v1` | namespace | `/apis/template.openshift.io/v1/namespaces/{namespace}/templates` |
| [ProjectRequest](#projectrequest) | `project.openshift.io/v1` | clúster | `/apis/project.openshift.io/v1/projectrequests (solo POST)` |
| [SecurityContextConstraints](#securitycontextconstraints) | `security.openshift.io/v1` | clúster | `/apis/security.openshift.io/v1/securitycontextconstraints` |

En las rutas, sustituye `{namespace}` por el nombre real. ProjectRequest solo admite POST en su colección. Project es un recurso de clúster; utiliza ProjectRequest para solicitar su creación cuando corresponda. ImageStreamTag es un recurso virtual de etiqueta, no un objeto genérico de carga de trabajo.

<a id="namespace"></a>
### Namespace

**Para qué sirve:** Permite aislar recursos y políticas de un espacio de trabajo. **Cuándo usarlo:** Cuando necesites separar recursos y políticas entre equipos o entornos. **apiVersion / kind:** `v1` / `Namespace`. **Ámbito:** clúster. Ruta de colección: `/api/v1/namespaces`. [Kubernetes API: Namespace](https://kubernetes.io/docs/reference/kubernetes-api/core/namespace-v1/). [OpenShift: Projects](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/projects).

```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: pagos-dev
```

<a id="project"></a>
### Project (OpenShift)

**Para qué sirve:** Permite representar un proyecto OpenShift administrado. **Cuándo usarlo:** Cuando administres un proyecto OpenShift existente. **apiVersion / kind:** `project.openshift.io/v1` / `Project`. **Ámbito:** clúster. Ruta de colección: `/apis/project.openshift.io/v1/projects`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index). [OpenShift: Projects](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/projects).

```yaml
apiVersion: project.openshift.io/v1
kind: Project
metadata:
  name: pagos-dev
```

<a id="deployment"></a>
### Deployment

**Para qué sirve:** Permite gestionar réplicas y actualizaciones de una aplicación sin estado. **Cuándo usarlo:** Cuando actualices una aplicación sin estado con réplicas. **apiVersion / kind:** `apps/v1` / `Deployment`. **Ámbito:** namespace. Ruta de colección: `/apis/apps/v1/namespaces/{namespace}/deployments`. [Kubernetes API: Deployment](https://kubernetes.io/docs/reference/kubernetes-api/apps/deployment-v1/). [OpenShift: Deployments](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/deployments).

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  replicas: 1
  selector:
    matchLabels: {app: ms-pagos}
  template:
    metadata:
      labels: {app: ms-pagos}
    spec:
      containers:
        - name: app
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

<a id="statefulset"></a>
### StatefulSet

**Para qué sirve:** Permite gestionar réplicas con identidad y almacenamiento estables. **Cuándo usarlo:** Cuando una aplicación requiera identidad de red o almacenamiento persistente estables. **apiVersion / kind:** `apps/v1` / `StatefulSet`. **Ámbito:** namespace. Ruta de colección: `/apis/apps/v1/namespaces/{namespace}/statefulsets`. [Kubernetes API: StatefulSet](https://kubernetes.io/docs/reference/kubernetes-api/apps/stateful-set-v1/).

```yaml
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  serviceName: ms-pagos
  replicas: 1
  selector:
    matchLabels: {app: ms-pagos}
  template:
    metadata:
      labels: {app: ms-pagos}
    spec:
      containers:
        - name: app
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

<a id="daemonset"></a>
### DaemonSet

**Para qué sirve:** Permite ejecutar una copia por nodo seleccionado. **Cuándo usarlo:** Cuando debas ejecutar un agente en cada nodo seleccionado. **apiVersion / kind:** `apps/v1` / `DaemonSet`. **Ámbito:** namespace. Ruta de colección: `/apis/apps/v1/namespaces/{namespace}/daemonsets`. [Kubernetes API: DaemonSet](https://kubernetes.io/docs/reference/kubernetes-api/apps/daemon-set-v1/).

```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  selector:
    matchLabels: {app: ms-pagos}
  template:
    metadata:
      labels: {app: ms-pagos}
    spec:
      containers:
        - name: app
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

<a id="job"></a>
### Job

**Para qué sirve:** Permite ejecutar trabajo hasta completarlo. **Cuándo usarlo:** Cuando debas ejecutar una tarea hasta que termine. **apiVersion / kind:** `batch/v1` / `Job`. **Ámbito:** namespace. Ruta de colección: `/apis/batch/v1/namespaces/{namespace}/jobs`. [Kubernetes API: Job](https://kubernetes.io/docs/reference/kubernetes-api/batch/job-v1/).

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: app
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

<a id="cronjob"></a>
### CronJob

**Para qué sirve:** Permite programar trabajos periódicos. **Cuándo usarlo:** Cuando debas ejecutar tareas en horarios recurrentes. **apiVersion / kind:** `batch/v1` / `CronJob`. **Ámbito:** namespace. Ruta de colección: `/apis/batch/v1/namespaces/{namespace}/cronjobs`. [Kubernetes API: CronJob](https://kubernetes.io/docs/reference/kubernetes-api/batch/cron-job-v1/).

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  schedule: "0 2 * * *"
  jobTemplate:
    spec:
      template:
        spec:
          restartPolicy: Never
          containers:
            - name: app
              image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

<a id="pod"></a>
### Pod

**Para qué sirve:** Permite ejecutar contenedores en una unidad de programación. **Cuándo usarlo:** Cuando necesites ejecutar uno o más contenedores juntos, normalmente mediante un controlador. **apiVersion / kind:** `v1` / `Pod`. **Ámbito:** namespace. Ruta de colección: `/api/v1/namespaces/{namespace}/pods`. [Kubernetes API: Pod](https://kubernetes.io/docs/reference/kubernetes-api/core/pod-v1/).

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  containers:
    - name: app
      image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

<a id="service"></a>
### Service

**Para qué sirve:** Permite exponer un conjunto estable de Pods. **Cuándo usarlo:** Cuando necesites un punto de acceso estable para un conjunto de Pods. **apiVersion / kind:** `v1` / `Service`. **Ámbito:** namespace. Ruta de colección: `/api/v1/namespaces/{namespace}/services`. [Kubernetes API: Service](https://kubernetes.io/docs/reference/kubernetes-api/core/service-v1/).

```yaml
apiVersion: v1
kind: Service
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  selector: {app: ms-pagos}
  ports:
    - port: 80
      targetPort: 8080
```

<a id="configmap"></a>
### ConfigMap

**Para qué sirve:** Permite proporcionar configuración no confidencial. **Cuándo usarlo:** Cuando debas separar configuración no confidencial de la imagen. **apiVersion / kind:** `v1` / `ConfigMap`. **Ámbito:** namespace. Ruta de colección: `/api/v1/namespaces/{namespace}/configmaps`. [Kubernetes API: ConfigMap](https://kubernetes.io/docs/reference/kubernetes-api/core/config-map-v1/).

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: ms-pagos
  namespace: pagos-dev
data:
  MODO: desarrollo
```

<a id="secret"></a>
### Secret

**Para qué sirve:** Permite referenciar datos confidenciales gestionados externamente. **Cuándo usarlo:** Cuando una carga necesite consumir datos confidenciales gestionados de forma segura. **apiVersion / kind:** `v1` / `Secret`. **Ámbito:** namespace. Ruta de colección: `/api/v1/namespaces/{namespace}/secrets`. [Kubernetes API: Secret](https://kubernetes.io/docs/reference/kubernetes-api/core/secret-v1/).

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: ms-pagos
  namespace: pagos-dev
type: Opaque
data: {}
```

<a id="persistentvolumeclaim"></a>
### PersistentVolumeClaim

**Para qué sirve:** Permite solicitar almacenamiento persistente. **Cuándo usarlo:** Cuando una carga necesite solicitar almacenamiento persistente. **apiVersion / kind:** `v1` / `PersistentVolumeClaim`. **Ámbito:** namespace. Ruta de colección: `/api/v1/namespaces/{namespace}/persistentvolumeclaims`. [Kubernetes API: PersistentVolumeClaim](https://kubernetes.io/docs/reference/kubernetes-api/core/persistent-volume-claim-v1/).

```yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  accessModes: [ReadWriteOnce]
  resources:
    requests: {storage: 1Gi}
```

<a id="serviceaccount"></a>
### ServiceAccount

**Para qué sirve:** Permite dar identidad a procesos y automatizaciones. **Cuándo usarlo:** Cuando un proceso o automatización necesite una identidad propia. **apiVersion / kind:** `v1` / `ServiceAccount`. **Ámbito:** namespace. Ruta de colección: `/api/v1/namespaces/{namespace}/serviceaccounts`. [Kubernetes API: ServiceAccount](https://kubernetes.io/docs/reference/kubernetes-api/core/service-account-v1/). [OpenShift: Using service accounts in applications](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/using-service-accounts-in-applications).

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: ms-pagos
  namespace: pagos-dev
```

<a id="role"></a>
### Role

**Para qué sirve:** Permite definir permisos dentro de un namespace. **Cuándo usarlo:** Cuando debas definir permisos limitados a un namespace. **apiVersion / kind:** `rbac.authorization.k8s.io/v1` / `Role`. **Ámbito:** namespace. Ruta de colección: `/apis/rbac.authorization.k8s.io/v1/namespaces/{namespace}/roles`. [Kubernetes API: Role](https://kubernetes.io/docs/reference/kubernetes-api/rbac/role-v1/). [OpenShift: Using RBAC to define and apply permissions](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/using-rbac).

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: ms-pagos
  namespace: pagos-dev
rules:
  - apiGroups: [apps]
    resources: [deployments]
    verbs: [get, list, watch, patch, create]
```

<a id="rolebinding"></a>
### RoleBinding

**Para qué sirve:** Permite asignar un Role o ClusterRole en un namespace. **Cuándo usarlo:** Cuando debas conceder un conjunto de permisos a sujetos en un namespace. **apiVersion / kind:** `rbac.authorization.k8s.io/v1` / `RoleBinding`. **Ámbito:** namespace. Ruta de colección: `/apis/rbac.authorization.k8s.io/v1/namespaces/{namespace}/rolebindings`. [Kubernetes API: RoleBinding](https://kubernetes.io/docs/reference/kubernetes-api/rbac/role-binding-v1/). [OpenShift: Using RBAC to define and apply permissions](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/using-rbac).

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: ms-pagos
  namespace: pagos-dev
subjects:
  - kind: ServiceAccount
    name: desplegador
    namespace: pagos-dev
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: Role
  name: ms-pagos
```

<a id="clusterrole"></a>
### ClusterRole

**Para qué sirve:** Permite definir permisos reutilizables o de clúster. **Cuándo usarlo:** Cuando necesites permisos para recursos de clúster o una definición reutilizable. **apiVersion / kind:** `rbac.authorization.k8s.io/v1` / `ClusterRole`. **Ámbito:** clúster. Ruta de colección: `/apis/rbac.authorization.k8s.io/v1/clusterroles`. [Kubernetes API: ClusterRole](https://kubernetes.io/docs/reference/kubernetes-api/rbac/cluster-role-v1/). [OpenShift: Using RBAC to define and apply permissions](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/using-rbac).

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: ms-pagos
rules:
  - apiGroups: [""]
    resources: [pods]
    verbs: [get, list]
```

<a id="networkpolicy"></a>
### NetworkPolicy

**Para qué sirve:** Permite restringir tráfico de red de Pods. **Cuándo usarlo:** Cuando debas controlar el tráfico permitido hacia o desde Pods y el proveedor de red lo soporte. **apiVersion / kind:** `networking.k8s.io/v1` / `NetworkPolicy`. **Ámbito:** namespace. Ruta de colección: `/apis/networking.k8s.io/v1/namespaces/{namespace}/networkpolicies`. [Kubernetes API: NetworkPolicy](https://kubernetes.io/docs/reference/kubernetes-api/networking/network-policy-v1/).

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  podSelector:
    matchLabels: {app: ms-pagos}
  policyTypes: [Ingress]
  ingress: []
```

<a id="horizontalpodautoscaler"></a>
### HorizontalPodAutoscaler

**Para qué sirve:** Permite ajustar réplicas según métricas. **Cuándo usarlo:** Cuando quieras escalar réplicas automáticamente a partir de métricas disponibles. **apiVersion / kind:** `autoscaling/v2` / `HorizontalPodAutoscaler`. **Ámbito:** namespace. Ruta de colección: `/apis/autoscaling/v2/namespaces/{namespace}/horizontalpodautoscalers`. [Kubernetes API: HorizontalPodAutoscaler](https://kubernetes.io/docs/reference/kubernetes-api/autoscaling/horizontal-pod-autoscaler-v2/).

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: ms-pagos
  minReplicas: 1
  maxReplicas: 3
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 70
```

<a id="poddisruptionbudget"></a>
### PodDisruptionBudget

**Para qué sirve:** Permite limitar interrupciones voluntarias. **Cuándo usarlo:** Cuando quieras preservar disponibilidad durante interrupciones voluntarias. **apiVersion / kind:** `policy/v1` / `PodDisruptionBudget`. **Ámbito:** namespace. Ruta de colección: `/apis/policy/v1/namespaces/{namespace}/poddisruptionbudgets`. [Kubernetes API: PodDisruptionBudget](https://kubernetes.io/docs/reference/kubernetes-api/policy/pod-disruption-budget-v1/).

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  minAvailable: 1
  selector:
    matchLabels: {app: ms-pagos}
```

<a id="resourcequota"></a>
### ResourceQuota

**Para qué sirve:** Permite limitar el consumo agregado del namespace. **Cuándo usarlo:** Cuando debas limitar el consumo agregado de un namespace. **apiVersion / kind:** `v1` / `ResourceQuota`. **Ámbito:** namespace. Ruta de colección: `/api/v1/namespaces/{namespace}/resourcequotas`. [Kubernetes API: ResourceQuota](https://kubernetes.io/docs/reference/kubernetes-api/core/resource-quota-v1/). [OpenShift: Quotas](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/quotas).

```yaml
apiVersion: v1
kind: ResourceQuota
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  hard:
    pods: "10"
```

<a id="limitrange"></a>
### LimitRange

**Para qué sirve:** Permite establecer valores y límites por objeto. **Cuándo usarlo:** Cuando debas establecer restricciones o valores predeterminados de recursos por objeto. **apiVersion / kind:** `v1` / `LimitRange`. **Ámbito:** namespace. Ruta de colección: `/api/v1/namespaces/{namespace}/limitranges`. [Kubernetes API: LimitRange](https://kubernetes.io/docs/reference/kubernetes-api/core/limit-range-v1/). [OpenShift: Quotas](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/quotas).

```yaml
apiVersion: v1
kind: LimitRange
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  limits:
    - type: Container
      default: {memory: 512Mi}
      defaultRequest: {memory: 128Mi}
```

<a id="route"></a>
### Route

**Para qué sirve:** Permite publicar un Service mediante el router de OpenShift. **Cuándo usarlo:** Cuando debas exponer externamente un Service mediante el router. **apiVersion / kind:** `route.openshift.io/v1` / `Route`. **Ámbito:** namespace. Ruta de colección: `/apis/route.openshift.io/v1/namespaces/{namespace}/routes`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index). [OpenShift: Routes](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/networking/routes).

```yaml
apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  to:
    kind: Service
    name: ms-pagos
```

<a id="deploymentconfig"></a>
### DeploymentConfig

**Para qué sirve:** Permite gestionar configuraciones de despliegue heredadas. **Cuándo usarlo:** Cuando mantengas una configuración de despliegue heredada; DeploymentConfig está obsoleto y para nuevos despliegues se prefiere Deployment. **apiVersion / kind:** `apps.openshift.io/v1` / `DeploymentConfig`. **Ámbito:** namespace. Ruta de colección: `/apis/apps.openshift.io/v1/namespaces/{namespace}/deploymentconfigs`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index). [OpenShift: Deployments](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/deployments).

```yaml
apiVersion: apps.openshift.io/v1
kind: DeploymentConfig
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  replicas: 1
  selector: {app: ms-pagos}
  template:
    metadata:
      labels: {app: ms-pagos}
    spec:
      containers:
        - name: app
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

<a id="imagestream"></a>
### ImageStream

**Para qué sirve:** Permite agrupar referencias y seguimiento de imágenes. **Cuándo usarlo:** Cuando necesites agrupar y seguir referencias de imágenes en OpenShift. **apiVersion / kind:** `image.openshift.io/v1` / `ImageStream`. **Ámbito:** namespace. Ruta de colección: `/apis/image.openshift.io/v1/namespaces/{namespace}/imagestreams`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index).

```yaml
apiVersion: image.openshift.io/v1
kind: ImageStream
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec: {}
```

<a id="imagestreamtag"></a>
### ImageStreamTag

**Para qué sirve:** Permite referenciar una etiqueta de ImageStream. **Cuándo usarlo:** Cuando necesites consultar o gestionar una etiqueta de ImageStream. **apiVersion / kind:** `image.openshift.io/v1` / `ImageStreamTag`. **Ámbito:** namespace. Ruta de colección: `/apis/image.openshift.io/v1/namespaces/{namespace}/imagestreamtags`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index).

```yaml
apiVersion: image.openshift.io/v1
kind: ImageStreamTag
metadata:
  name: ms-pagos:estable
  namespace: pagos-dev
tag:
  name: estable
  from:
    kind: DockerImage
    name: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

<a id="buildconfig"></a>
### BuildConfig

**Para qué sirve:** Permite definir una compilación de imagen. **Cuándo usarlo:** Cuando necesites definir cómo construir una imagen en OpenShift. **apiVersion / kind:** `build.openshift.io/v1` / `BuildConfig`. **Ámbito:** namespace. Ruta de colección: `/apis/build.openshift.io/v1/namespaces/{namespace}/buildconfigs`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index).

```yaml
apiVersion: build.openshift.io/v1
kind: BuildConfig
metadata:
  name: ms-pagos
  namespace: pagos-dev
spec:
  source:
    type: Git
    git:
      uri: https://git.example.com/pagos.git
  strategy:
    type: Docker
    dockerStrategy: {}
  output:
    to:
      kind: ImageStreamTag
      name: ms-pagos:estable
```

<a id="template"></a>
### Template

**Para qué sirve:** Permite parametrizar un conjunto de objetos. **Cuándo usarlo:** Cuando necesites generar objetos a partir de parámetros. **apiVersion / kind:** `template.openshift.io/v1` / `Template`. **Ámbito:** namespace. Ruta de colección: `/apis/template.openshift.io/v1/namespaces/{namespace}/templates`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index). [OpenShift: Templates](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/templates).

```yaml
apiVersion: template.openshift.io/v1
kind: Template
metadata:
  name: ms-pagos
  namespace: pagos-dev
objects: []
```

<a id="projectrequest"></a>
### ProjectRequest

**Para qué sirve:** Permite solicitar la creación de un proyecto. **Cuándo usarlo:** Cuando un usuario autorizado solicite la creación de un proyecto. **apiVersion / kind:** `project.openshift.io/v1` / `ProjectRequest`. **Ámbito:** clúster. Ruta de colección: `/apis/project.openshift.io/v1/projectrequests (solo POST)`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index). [OpenShift: Projects](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/projects).

```yaml
apiVersion: project.openshift.io/v1
kind: ProjectRequest
metadata:
  name: pagos-dev
```

<a id="securitycontextconstraints"></a>
### SecurityContextConstraints

**Para qué sirve:** Permite restringir contextos de seguridad de Pods. **Cuándo usarlo:** Cuando debas controlar los contextos de seguridad permitidos para Pods. **apiVersion / kind:** `security.openshift.io/v1` / `SecurityContextConstraints`. **Ámbito:** clúster. Ruta de colección: `/apis/security.openshift.io/v1/securitycontextconstraints`. [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index). [OpenShift: Managing security context constraints](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/managing-security-context-constraints).

```yaml
apiVersion: security.openshift.io/v1
kind: SecurityContextConstraints
metadata:
  name: ms-pagos
allowPrivilegedContainer: false
allowHostDirVolumePlugin: false
allowHostIPC: false
allowHostNetwork: false
allowHostPID: false
allowHostPorts: false
readOnlyRootFilesystem: false
runAsUser:
  type: MustRunAsRange
seLinuxContext:
  type: MustRunAs
fsGroup:
  type: MustRunAs
supplementalGroups:
  type: RunAsAny
users: []
groups: []
```