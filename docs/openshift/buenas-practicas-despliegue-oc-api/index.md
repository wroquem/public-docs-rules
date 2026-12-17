# Buenas prácticas de despliegue en OpenShift con oc mediante la API

[Inicio](../../../index.html) · [OpenShift y API](../../openshift/buenas-practicas-despliegue-oc-api/index.md) · [Objetos YAML](../../kubernetes/buenas-practicas-objetos-yaml/index.md) · [Golden path Ansible](../../ansible/golden-path-deploy-k8s/index.md) · Versión HTML: [index.html](index.html)

> **Estado y límites.** Aplica estas recomendaciones tras validar permisos, versiones y resultados en tu entorno. Los ejemplos no se han probado en un clúster real; la automatización y la integración dependen de la implementación de destino.

**Índice**

1. [Autenticación con ServiceAccount](#autenticacion)
2. [RBAC de mínimo privilegio](#rbac)
3. [Manifiestos declarativos y server-side apply](#declarativo)
4. [Qué manifiesto aplicar: ejemplos y combinaciones](#manifiestos)
5. [Verificación y rollback](#rollout)
6. [Sondas de salud](#sondas)
7. [Requests y limits](#recursos)
8. [Imágenes por digest](#imagenes)
9. [Secrets fuera de Git](#secretos)
10. [Idempotencia](#idempotencia)
11. [Tipos de objetos YAML](#objetos)
12. [Flujo recomendado](#flujo)
13. [Referencias](#referencias)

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

<a id="manifiestos"></a>
## Qué manifiesto aplicar: ejemplos y combinaciones

`oc apply -f` envía objetos declarados en un archivo, varios archivos, un YAML con documentos separados por `---` o los archivos de un directorio. Cada documento declara un recurso: elige los tipos según la configuración, ejecución y exposición que necesita la aplicación. Los ejemplos son alternativas; no apliques todos sobre los mismos nombres sin revisar sus diferencias.

**Escenarios de manifiestos y aplicación**

| Escenario | Objetos incluidos | Archivos | Comando oc | Cuándo usarlo |
| --- | --- | --- | --- | --- |
| Solo Deployment | Deployment | deployment.yaml | `oc apply -f deployment.yaml` | Ejecutar una carga independiente. |
| Solo ConfigMap | ConfigMap | configmap.yaml | `oc apply -f configmap.yaml` | Gestionar configuración no sensible. |
| Solo Service | Service | service.yaml | `oc apply -f service.yaml` | Exponer pods existentes internamente. |
| Configuración y carga | ConfigMap, Deployment | configmap.yaml, deployment-config.yaml | `oc apply -f configmap.yaml -f deployment-config.yaml` | Inyectar configuración en la carga. |
| Publicación | Deployment, Service, Route | publicacion.yaml | `oc apply -f publicacion.yaml` | Publicar una aplicación en OpenShift. |
| Aplicación completa | ServiceAccount, ConfigMap, Secret, PVC, Deployment, Service, Route | paquete.yaml | `oc apply -f paquete.yaml` | Preparar una aplicación con identidad, configuración y almacenamiento. |

Prepara primero el Project o namespace `pagos-dev` y los permisos necesarios. Aplica ServiceAccount, ConfigMap y Secret; después PVC, Deployment, Service y finalmente Route. No dependas del orden de archivos ni de documentos de un único `apply`: cuando una dependencia deba existir antes, aplica por etapas y espera su disponibilidad; los controladores reconcilian las referencias pendientes. Para PVC con enlace `WaitForFirstConsumer`, no esperes a `Bound` antes de crear el Deployment, pues el planificador necesita un pod consumidor.

Las etiquetas `app.kubernetes.io/name` y `app.kubernetes.io/instance` coinciden en `metadata.labels`, `spec.selector.matchLabels` y `spec.template.metadata.labels` del Deployment; el selector del Service coincide con las etiquetas del pod. La Route apunta al Service por `spec.to.name`, no por etiquetas. Conserva estos selectores estables y usa otras etiquetas recomendadas `app.kubernetes.io/*` para metadatos adicionales.

En OpenShift publica mediante Route; Ingress también está admitido y el controlador de Ingress de OpenShift crea una Route correspondiente. La imagen debe aceptar UID arbitrario, escribir solo en rutas con permisos adecuados y escuchar en un puerto no privilegiado. Los contextos mostrados son compatibles con la SCC `restricted-v2`: `runAsNonRoot`, sin `runAsUser` fijo, sin escalada de privilegios, sin capacidades y con seccomp `RuntimeDefault`. La admisión depende de la configuración del clúster. Sustituye `<DIGEST>` por el SHA-256 real de 64 caracteres, ajusta sondas, recursos, rutas, host y capacidad a la aplicación y verifica que el registro sea accesible.

### Solo Deployment

Guarda como `deployment.yaml` para ejecutar una carga que no necesita configuración externa. [Deployment en el catálogo](../../kubernetes/buenas-practicas-objetos-yaml/index.md#deployment).

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: ms-pagos
      app.kubernetes.io/instance: pagos-dev
  template:
    metadata:
      labels:
        app.kubernetes.io/name: ms-pagos
        app.kubernetes.io/instance: pagos-dev
    spec:
      securityContext:
        runAsNonRoot: true
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: ms-pagos
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
          ports:
            - name: http
              containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop: [ALL]
          resources:
            requests: {cpu: 100m, memory: 128Mi}
            limits: {cpu: 500m, memory: 512Mi}
          readinessProbe:
            httpGet: {path: /ready, port: http}
          livenessProbe:
            httpGet: {path: /health, port: http}
```

```bash
oc apply -f deployment.yaml
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
oc get deployment ms-pagos -n pagos-dev
oc describe deployment ms-pagos -n pagos-dev
```

### Solo ConfigMap

Guarda como `configmap.yaml` para administrar configuración no sensible de forma independiente. [ConfigMap en el catálogo](../../kubernetes/buenas-practicas-objetos-yaml/index.md#configmap).

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: ms-pagos-config
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
data:
  LOG_LEVEL: info
```

```bash
oc apply -f configmap.yaml
oc get configmap ms-pagos-config -n pagos-dev
oc describe configmap ms-pagos-config -n pagos-dev
```

### Solo Service

Guarda como `service.yaml` para dar una dirección interna estable a pods existentes con las etiquetas y el puerto `http` indicados. [Service en el catálogo](../../kubernetes/buenas-practicas-objetos-yaml/index.md#service).

```yaml
apiVersion: v1
kind: Service
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  selector:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
  ports:
    - name: http
      port: 80
      targetPort: http
```

```bash
oc apply -f service.yaml
oc get service ms-pagos -n pagos-dev
oc describe service ms-pagos -n pagos-dev
```

### ConfigMap y Deployment

Guarda el ConfigMap anterior como `configmap.yaml` y el siguiente Deployment como `deployment-config.yaml`. `envFrom` copia sus claves al entorno al iniciar el contenedor; tras cambiar el ConfigMap, despliega de nuevo los pods para consumir los valores. Los archivos separados facilitan gestionar configuración y carga por separado.

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: ms-pagos
      app.kubernetes.io/instance: pagos-dev
  template:
    metadata:
      labels:
        app.kubernetes.io/name: ms-pagos
        app.kubernetes.io/instance: pagos-dev
    spec:
      securityContext:
        runAsNonRoot: true
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: ms-pagos
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
          ports:
            - name: http
              containerPort: 8080
          envFrom:
            - configMapRef:
                name: ms-pagos-config
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop: [ALL]
          resources:
            requests: {cpu: 100m, memory: 128Mi}
            limits: {cpu: 500m, memory: 512Mi}
          readinessProbe:
            httpGet: {path: /ready, port: http}
          livenessProbe:
            httpGet: {path: /health, port: http}
```

Aplica primero la configuración y después ambos archivos para declarar el conjunto:

```bash
oc apply -f configmap.yaml
oc apply -f configmap.yaml -f deployment-config.yaml
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
oc get configmap,deployments -n pagos-dev
oc describe deployment ms-pagos -n pagos-dev
```

### Deployment, Service y Route

Guarda los tres documentos siguientes como `publicacion.yaml`. El multidocumento agrupa recursos de una publicación; para una primera instalación con dependencias estrictas, separa y aplica por etapas como se indica arriba.

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: ms-pagos
      app.kubernetes.io/instance: pagos-dev
  template:
    metadata:
      labels:
        app.kubernetes.io/name: ms-pagos
        app.kubernetes.io/instance: pagos-dev
    spec:
      securityContext:
        runAsNonRoot: true
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: ms-pagos
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
          ports:
            - name: http
              containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop: [ALL]
          resources:
            requests: {cpu: 100m, memory: 128Mi}
            limits: {cpu: 500m, memory: 512Mi}
          readinessProbe:
            httpGet: {path: /ready, port: http}
          livenessProbe:
            httpGet: {path: /health, port: http}
---
apiVersion: v1
kind: Service
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  selector:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
  ports:
    - name: http
      port: 80
      targetPort: http
---
apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  host: pagos.example.com
  to:
    kind: Service
    name: ms-pagos
  port:
    targetPort: http
  tls:
    termination: edge
    insecureEdgeTerminationPolicy: Redirect
```

```bash
oc apply -f publicacion.yaml
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
oc get deployment,service -n pagos-dev
oc get route ms-pagos -n pagos-dev
oc describe route ms-pagos -n pagos-dev
```

### Paquete completo de aplicación

Guarda como `paquete.yaml`. El Secret contiene únicamente un marcador: genera el archivo efectivo en un entorno protegido a partir de un gestor de secretos, sin guardar valores reales en Git ni mostrarlos en registros. Sustituye `<DB_PASSWORD>` antes de aplicar. El PVC usa la StorageClass predeterminada; verifica su disponibilidad, permisos de escritura y capacidad. Este ejemplo usa una réplica y estrategia Recreate para un volumen ReadWriteOnce; evalúa la disponibilidad y el acceso concurrente antes de escalar. La aplicación debe admitir las variables y la ruta de volumen indicadas.

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: ms-pagos
  namespace: pagos-dev
automountServiceAccountToken: false
---
apiVersion: v1
kind: ConfigMap
metadata:
  name: ms-pagos-config
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
data:
  LOG_LEVEL: info
---
apiVersion: v1
kind: Secret
metadata:
  name: ms-pagos-secret
  namespace: pagos-dev
type: Opaque
stringData:
  DB_PASSWORD: "<DB_PASSWORD>"
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: ms-pagos-datos
  namespace: pagos-dev
spec:
  accessModes: [ReadWriteOnce]
  resources:
    requests:
      storage: 1Gi
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  replicas: 1
  strategy:
    type: Recreate
  selector:
    matchLabels:
      app.kubernetes.io/name: ms-pagos
      app.kubernetes.io/instance: pagos-dev
  template:
    metadata:
      labels:
        app.kubernetes.io/name: ms-pagos
        app.kubernetes.io/instance: pagos-dev
    spec:
      serviceAccountName: ms-pagos
      securityContext:
        runAsNonRoot: true
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: ms-pagos
          image: registry.example.com/pagos/ms-pagos@sha256:<DIGEST>
          ports:
            - name: http
              containerPort: 8080
          envFrom:
            - configMapRef:
                name: ms-pagos-config
          env:
            - name: DB_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: ms-pagos-secret
                  key: DB_PASSWORD
          volumeMounts:
            - name: datos
              mountPath: /var/lib/pagos
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop: [ALL]
          resources:
            requests: {cpu: 100m, memory: 128Mi}
            limits: {cpu: 500m, memory: 512Mi}
          readinessProbe:
            httpGet: {path: /ready, port: http}
          livenessProbe:
            httpGet: {path: /health, port: http}
      volumes:
        - name: datos
          persistentVolumeClaim:
            claimName: ms-pagos-datos
---
apiVersion: v1
kind: Service
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  selector:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
  ports:
    - name: http
      port: 80
      targetPort: http
---
apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: ms-pagos
  namespace: pagos-dev
  labels:
    app.kubernetes.io/name: ms-pagos
    app.kubernetes.io/instance: pagos-dev
spec:
  host: pagos.example.com
  to:
    kind: Service
    name: ms-pagos
  port:
    targetPort: http
  tls:
    termination: edge
    insecureEdgeTerminationPolicy: Redirect
```

Para la primera instalación separa estos documentos por etapas: `identidad-config.yaml` (ServiceAccount, ConfigMap y Secret), `pvc.yaml`, `deployment.yaml`, `service.yaml` y `route.yaml`. Aplica cada etapa en ese orden. En reaplicaciones, el archivo agrupado es útil si las dependencias ya existen y los controladores pueden reconciliarlas:

```bash
oc apply -f identidad-config.yaml
oc apply -f pvc.yaml
oc apply -f deployment.yaml
oc apply -f service.yaml
oc apply -f route.yaml
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
oc get deployment,service,pvc -n pagos-dev
oc get route ms-pagos -n pagos-dev
oc describe deployment ms-pagos -n pagos-dev
```

### Directorios, Kustomize y validación

Para un directorio plano con archivos YAML de una misma etapa usa `oc apply -f etapa/`; añade `--recursive` para incluir subdirectorios. Agrupa las etapas en directorios distintos y aplícalas por orden; no guardes en ellos manifiestos alternativos para los mismos objetos.

```bash
oc apply -f etapa/
oc apply -f etapa/ --recursive
```

Kustomize permite componer recursos y variantes. Por ejemplo, guarda este `kustomization.yaml` en `publicacion/` junto a `deployment.yaml`, `service.yaml` y `route.yaml` de la publicación anterior. Úsalo cuando las dependencias ya estén preparadas o aplica antes las etapas necesarias.

```yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - deployment.yaml
  - service.yaml
  - route.yaml
```

```bash
oc apply -k publicacion/
```

Antes de cada etapa, valida en el servidor y revisa los cambios; `oc diff` devuelve código 1 si encuentra diferencias. Usa el mismo gestor estable al validar y aplicar con server-side apply. No ejecutes `diff` sobre Secrets reales en una salida o registro accesible: puede revelar valores.

```bash
oc apply --server-side --field-manager=entrega-pagos --dry-run=server -f deployment.yaml
oc diff --server-side --field-manager=entrega-pagos -f deployment.yaml
oc apply --server-side --field-manager=entrega-pagos -f deployment.yaml
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
```

<a id="rollout"></a>
## Verificación y rollback

Espera el rollout y falla ante timeout; inspecciona condiciones y eventos. Conserva la revisión y el digest anterior. El historial depende de ReplicaSets conservados; vuelve a una revisión conocida y verifica el resultado. La API no ofrece una operación única equivalente a undo: consulta revisiones y aplica de nuevo el manifiesto anterior completo.

```bash
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
oc rollout history deployment/ms-pagos -n pagos-dev
oc rollout undo deployment/ms-pagos -n pagos-dev --to-revision=2
oc rollout status deployment/ms-pagos -n pagos-dev --timeout=5m
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/deployments/ms-pagos'
curl --cacert ca.crt -H 'Authorization: Bearer <TOKEN>' 'https://api.ocp-dev.example.com:6443/apis/apps/v1/namespaces/pagos-dev/replicasets?labelSelector=app.kubernetes.io%2Fname%3Dms-pagos'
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
4. Revisa diferencias y conflictos. Aplica ServiceAccount, configuración y referencias a Secrets ya gestionados; después PVC, Deployment, Service y Route; espera las dependencias necesarias.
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
