# Buenas prácticas de despliegue en OpenShift con oc mediante la API

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../../ansible/golden-path-deploy-k8s/index.md) · Versión HTML: [index.html](index.html)

> **Estado y límites.** Aplica estas recomendaciones tras validar permisos, versiones y resultados en tu entorno. Los ejemplos no se han probado en un clúster real; la automatización y la integración dependen de la implementación de destino.

**Índice**

1. [Autenticación con ServiceAccount](#autenticacion)
2. [RBAC de mínimo privilegio](#rbac)
3. [Manifiestos declarativos y server-side apply](#declarativo)
4. [Verificación y rollback](#rollout)
5. [Sondas de salud](#sondas)
6. [Requests y limits](#recursos)
7. [Imágenes por digest](#imagenes)
8. [Secrets fuera de Git](#secretos)
9. [Idempotencia](#idempotencia)
10. [Tipos de objetos YAML](#objetos)
11. [Flujo recomendado](#flujo)
12. [Referencias](#referencias)

<a id="autenticacion"></a>
## Autenticación con ServiceAccount

Usa una ServiceAccount dedicada por automatización; no utilices credenciales personales. Solicita tokens de duración limitada y audiencia adecuada; el servidor puede ajustar la duración. Protege la entrega y rotación mediante un gestor de secretos y verifica la CA TLS. El emisor necesita permiso para crear TokenRequest; el token obtenido es el de la ServiceAccount solicitada.

```bash
oc create token desplegador -n pagos-dev --duration=1h
oc login --token=<TOKEN> --server=https://api.ocp-dev.example.com:6443
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' -H 'Content-Type: application/json' -X POST 'https://api.ocp-dev.example.com:6443/api/v1/namespaces/pagos-dev/serviceaccounts/desplegador/token' --data '{"apiVersion":"authentication.k8s.io/v1","kind":"TokenRequest","spec":{"expirationSeconds":3600}}'
```

La cabecera de esta solicitud representa el token del emisor autorizado, no el token aún por emitir. No registres el resultado.

Fuente: [Kubernetes: Managing Service Accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/), [Kubernetes API: TokenRequest v1](https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-request-v1/), [OpenShift: OpenShift CLI (oc)](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/cli_tools/openshift-cli-oc), [OpenShift: Using service accounts in applications](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/using-service-accounts-in-applications), [OpenShift: Bound service account tokens](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/bound-service-account-tokens).

<a id="rbac"></a>
## RBAC de mínimo privilegio

Concede solo verbos y recursos necesarios mediante Role y RoleBinding en cada namespace. Los ClusterRole predeterminados view, edit y admin pueden vincularse al namespace; revisa sus permisos antes de usarlos: edit permite acceso a Secrets. Comprueba cada operación con la identidad efectiva.

```bash
oc auth can-i patch deployments -n pagos-dev
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' -H 'Content-Type: application/json' -X POST 'https://api.ocp-dev.example.com:6443/apis/authorization.k8s.io/v1/selfsubjectaccessreviews' --data '{"apiVersion":"authorization.k8s.io/v1","kind":"SelfSubjectAccessReview","spec":{"resourceAttributes":{"namespace":"pagos-dev","verb":"patch","group":"apps","resource":"deployments"}}}'
```

Consulta los ejemplos de [Role y RoleBinding](../../kubernetes/buenas-practicas-objetos-yaml/index.md#role) en el catálogo.

Fuente: [Kubernetes: Using RBAC Authorization](https://kubernetes.io/docs/reference/access-authn-authz/rbac/), [Kubernetes: Kubernetes API Concepts](https://kubernetes.io/docs/reference/using-api/api-concepts/), [OpenShift: Using RBAC to define and apply permissions](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/using-rbac).

<a id="declarativo"></a>
## Manifiestos declarativos y server-side apply

Declara el estado deseado y aplica con un gestor de campos estable. Investiga los conflictos de propiedad; no fuerces cambios de otros gestores sin una decisión explícita. La ruta PATCH identifica el objeto y el namespace debe coincidir con el manifiesto.

```bash
oc apply --server-side --field-manager=entrega-pagos -n pagos-dev -f deployment.yaml
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' -H 'Content-Type: application/apply-patch+yaml' -X PATCH 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/deployments/ms-pagos?fieldManager=entrega-pagos' --data-binary @deployment.yaml
```

Fuente: [Kubernetes: Server-Side Apply](https://kubernetes.io/docs/reference/using-api/server-side-apply/), [Kubernetes: Kubernetes API Concepts](https://kubernetes.io/docs/reference/using-api/api-concepts/), [OpenShift: Deployments](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/deployments).

<a id="rollout"></a>
## Verificación y rollback

Espera el rollout y falla ante timeout; inspecciona condiciones y eventos. Conserva la revisión y el digest anterior. El historial depende de ReplicaSets conservados; vuelve a una revisión conocida y verifica el resultado. La API no ofrece una operación única equivalente a undo: consulta revisiones y aplica de nuevo el manifiesto anterior completo.

```bash
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
oc rollout history deployment/ms-pagos -n pagos-dev
oc rollout undo deployment/ms-pagos -n pagos-dev --to-revision=2
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/deployments/ms-pagos'
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/replicasets?labelSelector=app%3Dms-pagos'
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' -H 'Content-Type: application/apply-patch+yaml' -X PATCH 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/deployments/ms-pagos?fieldManager=entrega-pagos' --data-binary @deployment-anterior.yaml
```

Al consultar la API, espera que observedGeneration alcance metadata.generation y que las réplicas actualizadas y disponibles alcancen las deseadas, sin condición de fallo; aplica timeout. ReplicaSets y anotaciones permiten identificar la revisión, pero no sustituyen el manifiesto anterior completo.

Fuente: [Kubernetes: Deployments](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/), [Kubernetes: Server-Side Apply](https://kubernetes.io/docs/reference/using-api/server-side-apply/), [OpenShift: Deployments](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/deployments).

<a id="sondas"></a>
## Sondas de salud

Configura readiness para retirar tráfico durante indisponibilidad, liveness para reiniciar procesos bloqueados y startup para proteger arranques lentos. Ajusta umbrales a la aplicación; liveness no debe depender de servicios externos.

```bash
oc apply --server-side --field-manager=entrega-pagos -n pagos-dev -f deployment.yaml
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' -H 'Content-Type: application/apply-patch+yaml' -X PATCH 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/deployments/ms-pagos?fieldManager=entrega-pagos' --data-binary @deployment.yaml
```

Fragmento para cada contenedor en `spec.template.spec.containers`:

```yaml
startupProbe:
  httpGet: {path: /health/startup, port: 8080}
  failureThreshold: 30
  periodSeconds: 10
readinessProbe:
  httpGet: {path: /health/ready, port: 8080}
  periodSeconds: 10
livenessProbe:
  httpGet: {path: /health/live, port: 8080}
  periodSeconds: 10
```

Fuente: [Kubernetes: Configure Liveness, Readiness and Startup Probes](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/), [Kubernetes: Server-Side Apply](https://kubernetes.io/docs/reference/using-api/server-side-apply/), [OpenShift: Application health](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/application-health).

<a id="recursos"></a>
## Requests y limits

Define requests para planificación y limits acordes con mediciones, cuotas y política del proyecto. Una memoria insuficiente puede terminar el contenedor; un límite de CPU restringe su ejecución.

```bash
oc describe deployment/ms-pagos -n pagos-dev
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/deployments/ms-pagos'
```

En cada contenedor:

```yaml
resources:
  requests: {cpu: 100m, memory: 128Mi}
  limits: {cpu: 500m, memory: 512Mi}
```

Fuente: [Kubernetes: Resource Management for Pods and Containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/), [OpenShift: Quotas](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/quotas).

<a id="imagenes"></a>
## Imágenes por digest

Fija la imagen por digest inmutable y conserva el digest anterior para recuperación. Sustituye el marcador por un digest SHA-256 real verificado del registro; no uses tags mutables como identidad de versión.

```bash
oc get deployment/ms-pagos -n pagos-dev -o yaml
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/deployments/ms-pagos'
```

```yaml
image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
```

Fuente: [Kubernetes: Images](https://kubernetes.io/docs/concepts/containers/images/).

<a id="secretos"></a>
## Secrets fuera de Git

No guardes valores de Secrets ni tokens en Git, logs o manifiestos versionados. Base64 no cifra. Usa un gestor de secretos y entrega los valores por un canal seguro; en configuración versionada conserva solo nombres de referencias. Restringe lectura y configura cifrado en reposo según el clúster.

```bash
oc get secret credencial-pagos -n pagos-dev -o name
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/api/v1/namespaces/pagos-dev/secrets/credencial-pagos'
```

La respuesta REST contiene datos sensibles: no la muestres ni registres en producción.

Fuente: [Kubernetes: Secrets](https://kubernetes.io/docs/concepts/configuration/secret/), [Kubernetes: Using RBAC Authorization](https://kubernetes.io/docs/reference/access-authn-authz/rbac/).

<a id="idempotencia"></a>
## Idempotencia

Reaplica el mismo estado deseado con nombres y gestor estables; evita generar nombres variables y reinicios incondicionales. Apply converge los campos declarados, pero controladores, valores por defecto y cambios concurrentes pueden modificar el resultado. Verifica diferencias y conflictos antes de actuar.

```bash
oc diff --server-side --field-manager=entrega-pagos -n pagos-dev -f deployment.yaml
oc apply --server-side --field-manager=entrega-pagos -n pagos-dev -f deployment.yaml
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' -H 'Content-Type: application/apply-patch+yaml' -X PATCH 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/deployments/ms-pagos?fieldManager=entrega-pagos&dryRun=All' --data-binary @deployment.yaml
```

El dry-run valida y devuelve el resultado previsto sin persistirlo; compáralo con el objeto actual. No equivale a una comparación textual de oc diff.

Fuente: [Kubernetes: Server-Side Apply](https://kubernetes.io/docs/reference/using-api/server-side-apply/), [Kubernetes: Kubernetes API Concepts](https://kubernetes.io/docs/reference/using-api/api-concepts/).

<a id="objetos"></a>
## Tipos de objetos YAML

Consulta el [catálogo de objetos y su aplicación](../../kubernetes/buenas-practicas-objetos-yaml/index.md) para descubrir los recursos, su ámbito y ejemplos mínimos.

<a id="flujo"></a>
## Flujo recomendado

1. Confirma destino, versión, CA, namespace, permisos y capacidad; prepara una ServiceAccount y token limitado.
2. Obtén credenciales por nombre desde el gestor sin registrar valores; verifica permisos con can-i.
3. Valida manifiestos, sondas, recursos, digest y compatibilidad; conserva manifiesto y digest anteriores.
4. Revisa diferencias y conflictos. Aplica primero configuración y referencias a Secrets ya gestionados, luego Service, workload y finalmente Route; espera las dependencias necesarias.
5. Espera el rollout, comprueba disponibilidad y salud; registra versión y resultado sin secretos.
6. Ante fallo, restaura una revisión conocida o aplica el manifiesto anterior con su digest; verifica de nuevo el rollout y documenta el resultado.

<a id="referencias"></a>
## Referencias

* [Kubernetes API: Namespace](https://kubernetes.io/docs/reference/kubernetes-api/core/namespace-v1/)
* [Kubernetes API: Deployment](https://kubernetes.io/docs/reference/kubernetes-api/apps/deployment-v1/)
* [Kubernetes API: StatefulSet](https://kubernetes.io/docs/reference/kubernetes-api/apps/stateful-set-v1/)
* [Kubernetes API: DaemonSet](https://kubernetes.io/docs/reference/kubernetes-api/apps/daemon-set-v1/)
* [Kubernetes API: Job](https://kubernetes.io/docs/reference/kubernetes-api/batch/job-v1/)
* [Kubernetes API: CronJob](https://kubernetes.io/docs/reference/kubernetes-api/batch/cron-job-v1/)
* [Kubernetes API: Pod](https://kubernetes.io/docs/reference/kubernetes-api/core/pod-v1/)
* [Kubernetes API: Service](https://kubernetes.io/docs/reference/kubernetes-api/core/service-v1/)
* [Kubernetes API: ConfigMap](https://kubernetes.io/docs/reference/kubernetes-api/core/config-map-v1/)
* [Kubernetes API: Secret](https://kubernetes.io/docs/reference/kubernetes-api/core/secret-v1/)
* [Kubernetes API: PersistentVolumeClaim](https://kubernetes.io/docs/reference/kubernetes-api/core/persistent-volume-claim-v1/)
* [Kubernetes API: ServiceAccount](https://kubernetes.io/docs/reference/kubernetes-api/core/service-account-v1/)
* [Kubernetes API: Role](https://kubernetes.io/docs/reference/kubernetes-api/rbac/role-v1/)
* [Kubernetes API: RoleBinding](https://kubernetes.io/docs/reference/kubernetes-api/rbac/role-binding-v1/)
* [Kubernetes API: ClusterRole](https://kubernetes.io/docs/reference/kubernetes-api/rbac/cluster-role-v1/)
* [Kubernetes API: NetworkPolicy](https://kubernetes.io/docs/reference/kubernetes-api/networking/network-policy-v1/)
* [Kubernetes API: HorizontalPodAutoscaler](https://kubernetes.io/docs/reference/kubernetes-api/autoscaling/horizontal-pod-autoscaler-v2/)
* [Kubernetes API: PodDisruptionBudget](https://kubernetes.io/docs/reference/kubernetes-api/policy/pod-disruption-budget-v1/)
* [Kubernetes API: ResourceQuota](https://kubernetes.io/docs/reference/kubernetes-api/core/resource-quota-v1/)
* [Kubernetes API: LimitRange](https://kubernetes.io/docs/reference/kubernetes-api/core/limit-range-v1/)
* [OpenShift: Using service accounts in applications](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/using-service-accounts-in-applications)
* [OpenShift: Bound service account tokens](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/bound-service-account-tokens)
* [OpenShift: Using RBAC to define and apply permissions](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/using-rbac)
* [OpenShift: Deployments](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/deployments)
* [OpenShift: Application health](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/application-health)
* [OpenShift: Quotas](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/quotas)
* [OpenShift: Managing security context constraints](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/authentication_and_authorization/managing-security-context-constraints)
* [OpenShift: Routes](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/networking/routes)
* [OpenShift: Projects](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/projects)
* [OpenShift: Templates](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/templates)
* [Kubernetes: Kubernetes API Concepts](https://kubernetes.io/docs/reference/using-api/api-concepts/)
* [Kubernetes: Managing Service Accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/)
* [Kubernetes API: TokenRequest v1](https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-request-v1/)
* [Kubernetes: Using RBAC Authorization](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)
* [Kubernetes: Server-Side Apply](https://kubernetes.io/docs/reference/using-api/server-side-apply/)
* [Kubernetes: Deployments](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)
* [Kubernetes: Configure Liveness, Readiness and Startup Probes](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)
* [Kubernetes: Resource Management for Pods and Containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)
* [Kubernetes: Images](https://kubernetes.io/docs/concepts/containers/images/)
* [Kubernetes: Secrets](https://kubernetes.io/docs/concepts/configuration/secret/)
* [Kubernetes API Reference](https://kubernetes.io/docs/reference/kubernetes-api/)
* [OpenShift: REST API index](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/rest_api_index)
* [OpenShift: OpenShift CLI (oc)](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/cli_tools/openshift-cli-oc)
* [OpenShift: Deployments](https://docs.redhat.com/en/documentation/openshift_container_platform/4.18/html/building_applications/deployments)

Datos de ejemplo ficticios. Última revisión: 2026-12-17.