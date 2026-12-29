# Catálogo de adaptadores Golden Path v2

> **Implementación v2.** Las referencias y destinos requieren autorización.

[Diseño v2](../index.md) · [Ejemplos completos](../ejemplos/index.md)

Solo Linux y base de datos tienen adaptadores. Kubernetes y API usan roles atómicos directamente.

<a id="kubernetes-helm"></a>
## Kubernetes

```yaml
replicaCount: 3
image:
  repository: registry.example.com/apps/orders
  digest: sha256:3333333333333333333333333333333333333333333333333333333333333333
service:
  port: 8080
secretRefs:
  DATABASE_URL: orders/database
```

`k8s_ops` utiliza Helm como detalle interno; el chart valida estos valores con su esquema nativo. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Linux Node.js

```yaml
common:
  artifact:
    type: tgz
    ref: oci://registry.example.com/apps/orders@sha256:1111111111111111111111111111111111111111111111111111111111111111
    digest: sha256:1111111111111111111111111111111111111111111111111111111111111111
  target_ref: orders-nodejs
  service:
    name: orders
    user: appsvc
  ports:
    application: 8080
  healthcheck:
    url: https://nodejs-dev.example.com/health
    status_codes:
    - 200
    timeout: 30
  paths:
    deploy: /opt/orders/nodejs
nodejs:
  runtime:
    process_manager: pm2
    entrypoint: server.js
  env:
    NODE_ENV: production
  secret_refs:
    DATABASE_URL: orders/database
```

El adaptador entrega el paquete y configura el proceso. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Linux Python

```yaml
common:
  artifact:
    type: wheel
    ref: oci://registry.example.com/apps/orders@sha256:1111111111111111111111111111111111111111111111111111111111111111
    digest: sha256:1111111111111111111111111111111111111111111111111111111111111111
  target_ref: orders-python
  service:
    name: orders
    user: appsvc
  ports:
    application: 8080
  healthcheck:
    url: https://python-dev.example.com/health
    status_codes:
    - 200
    timeout: 30
  paths:
    deploy: /opt/orders/python
python:
  runtime:
    server: gunicorn
    entrypoint: orders:app
```

El adaptador prepara el entorno y el servicio. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Linux IBM WebSphere

```yaml
common:
  artifact:
    type: war
    ref: oci://registry.example.com/apps/orders@sha256:1111111111111111111111111111111111111111111111111111111111111111
    digest: sha256:1111111111111111111111111111111111111111111111111111111111111111
  target_ref: orders-websphere
  service:
    name: orders
    user: appsvc
  ports:
    application: 8080
  healthcheck:
    url: https://websphere-dev.example.com/health
    status_codes:
    - 200
    timeout: 30
  paths:
    deploy: /opt/orders/websphere
websphere:
  runtime:
    type: websphere
    command: /usr/local/bin/websphere-deploy
    cluster: orders
    admin_url: https://websphere-dev.example.com
```

El destino autorizado identifica el servidor licenciado; Open Liberty requeriría otro adaptador. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Linux Oracle WebLogic

```yaml
common:
  artifact:
    type: ear
    ref: oci://registry.example.com/apps/orders-java@sha256:2222222222222222222222222222222222222222222222222222222222222222
    digest: sha256:2222222222222222222222222222222222222222222222222222222222222222
  target_ref: orders-cluster
  service:
    name: orders
    user: appsvc
  ports:
    application: 8080
  healthcheck:
    url: https://weblogic-dev.example.com/health
    status_codes:
    - 200
    timeout: 30
  paths:
    deploy: /opt/orders/weblogic
weblogic:
  runtime:
    type: weblogic
    command: /usr/local/bin/weblogic-deploy
    cluster: orders
    admin_url: https://weblogic-dev.example.com
```

El adaptador despliega EAR o WAR; WildFly requeriría otro adaptador. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## API gateway

```yaml
api:
  definition: openapi.yaml
  route: /orders
  policy: standard
  rate_limit: 100
  authentication: jwt
target_ref: gateway-prod
healthcheck:
  url: https://gateway-dev.example.com/health
  status_codes:
  - 200
  timeout: 30
```

`api_gateway_ops` publica definición y políticas después de comprobar el backend; no lo despliega. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

En los ejemplos de migración, `tool` es ilustrativo y depende de la decisión abierta sobre herramientas.

## Base de datos Oracle

```yaml
database_type: relational
engine: oracle
migration:
  tool: liquibase
  changelog: changelog/db.changelog-master.yaml
  contexts:
  - prod
target_ref: orders-oracle
rollback_policy: manual
execution:
  command: /usr/local/bin/db-migrate
  history: orders_migration_history
```

Ejecuta cambios versionados sobre un motor existente licenciado. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Base de datos PostgreSQL

```yaml
database_type: relational
engine: postgresql
migration:
  tool: liquibase
  changelog: changelog/db.changelog-master.yaml
  contexts:
  - prod
target_ref: orders-primary
rollback_policy: manual
execution:
  command: /usr/local/bin/db-migrate
  history: orders_migration_history
```

Ejecuta una sola vez por base con la herramienta que se decida. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Base de datos Teradata

```yaml
database_type: relational
engine: teradata
migration:
  tool: bteq
  scripts:
  - migrations/001-create-orders.sql
target_ref: orders-warehouse
rollback_policy: manual
execution:
  command: /usr/local/bin/db-migrate
  history: orders_migration_history
```

El almacén analítico licenciado requiere validar herramienta y driver. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Base de datos MongoDB

```yaml
database_type: nonrelational
engine: mongodb
migration:
  tool: native
  scripts:
  - migrations/001-create-index.js
target_ref: orders-document
rollback_policy: manual
execution:
  command: /usr/local/bin/db-migrate
  history: orders_migration_history
```

Los cambios de colecciones e índices requieren herramienta e historial acordados. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

