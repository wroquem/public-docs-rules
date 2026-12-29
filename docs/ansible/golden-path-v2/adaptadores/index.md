# Catálogo de adaptadores Golden Path v2

> **Diseño propuesto, pendiente de implementación.** Los fragmentos son ilustrativos, no esquemas definitivos; referencias y destinos requieren autorización.

[Diseño v2](../index.md) · [Ejemplos completos](../ejemplos/index.md)

## Kubernetes Helm

```yaml
replicaCount: 3
image: {repository: registry.example.com/apps/orders, digest: "sha256:3333333333333333333333333333333333333333333333333333333333333333"}
```

El chart valida estos valores con su esquema nativo. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Linux Node.js

```yaml
artifact: {type: tgz, ref: "oci://registry.example.com/apps/orders:1", digest: "sha256:1111111111111111111111111111111111111111111111111111111111111111"}
runtime: {process_manager: pm2, entrypoint: server.js, port: 8080}
```

El adaptador entrega el paquete y configura el proceso. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Linux Python

```yaml
artifact: {type: wheel, ref: "oci://registry.example.com/apps/orders:1", digest: "sha256:1111111111111111111111111111111111111111111111111111111111111111"}
runtime: {server: gunicorn, entrypoint: "orders:app", port: 8080}
```

El adaptador prepara el entorno y el servicio. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Linux IBM WebSphere

```yaml
artifact: {type: war, ref: "oci://registry.example.com/apps/orders:1", digest: "sha256:1111111111111111111111111111111111111111111111111111111111111111"}
target_ref: orders-websphere
```

El destino autorizado identifica el servidor licenciado; Open Liberty requeriría otro adaptador. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Linux Oracle WebLogic

```yaml
artifact: {type: ear, ref: "oci://registry.example.com/apps/orders:1", digest: "sha256:1111111111111111111111111111111111111111111111111111111111111111"}
target_ref: orders-cluster
```

El adaptador despliega EAR o WAR; WildFly requeriría otro adaptador. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Windows IIS

```yaml
artifact: {type: zip, ref: "oci://registry.example.com/apps/orders:1", digest: "sha256:1111111111111111111111111111111111111111111111111111111111111111"}
site: {name: orders, application_pool: orders, port: 8080}
```

El destino y las credenciales son externos. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Windows servicio

```yaml
artifact: {type: zip, ref: "oci://registry.example.com/apps/worker:1", digest: "sha256:1111111111111111111111111111111111111111111111111111111111111111"}
service: {name: orders-worker, executable: worker.exe}
```

El adaptador administra el servicio y su recuperación. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## API gateway

```yaml
api: {definition: openapi.yaml, route: /orders, policy: standard}
target_ref: gateway-prod
```

Publica definición y políticas después de comprobar el backend; no lo despliega. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

En los ejemplos de migración, `tool` es ilustrativo y depende de la decisión abierta sobre herramientas.

## Base de datos Oracle

```yaml
database_type: relational
engine: oracle
migration: {tool: liquibase, changelog: changelog/db.changelog-master.yaml}
target_ref: orders-oracle
```

Ejecuta cambios versionados sobre un motor existente licenciado. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Base de datos PostgreSQL

```yaml
database_type: relational
engine: postgresql
migration: {tool: liquibase, changelog: changelog/db.changelog-master.yaml}
target_ref: orders-primary
```

Ejecuta una sola vez por base con la herramienta que se decida. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Base de datos Teradata

```yaml
database_type: relational
engine: teradata
migration: {tool: bteq, scripts: [migrations/001-create-orders.sql]}
target_ref: orders-warehouse
```

El almacén analítico licenciado requiere validar herramienta y driver. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

## Base de datos MongoDB

```yaml
database_type: nonrelational
engine: mongodb
migration: {tool: native, scripts: [migrations/001-create-index.js]}
target_ref: orders-document
```

Los cambios de colecciones e índices requieren herramienta e historial acordados. Los valores sensibles se entregan resueltos desde fuera y no se incluyen en estos archivos.

