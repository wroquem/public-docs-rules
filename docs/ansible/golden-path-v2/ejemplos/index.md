# Ejemplos de .deploy/ para Golden Path v2

> **Implementación v2.** Los valores son ilustrativos. Los digests son ficticios.

[Diseño v2](../index.md) · [Inicio](../../../../index.html) · [Versión HTML](index.html)

Cada ejemplo es independiente. El índice identifica proyecto, familia y adaptador cuando corresponde bajo `.deploy/`. Las referencias a secretos y destinos deben estar autorizadas por la plataforma. Los archivos incluidos transitivamente también se validan dentro de `.deploy/`.

Para ejecutar cada ejemplo con `ansible-navigator`, `ansible-playbook` o AAP, consulta los [ejemplos de ejecución](../../../../ansible-platform-v2/examples/README.md).

## Node.js en Linux

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: linux
  adapter: nodejs
```

```yaml
# .deploy/linux.yaml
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

## WebLogic con EAR

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: linux
  adapter: weblogic
```

```yaml
# .deploy/linux.yaml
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

## Kubernetes con Helm

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: k8s
```

```yaml
# .deploy/values.yaml
replicaCount: 3
image:
  repository: registry.example.com/apps/orders
  digest: sha256:3333333333333333333333333333333333333333333333333333333333333333
service:
  port: 8080
secretRefs:
  DATABASE_URL: orders/database
```

## PostgreSQL

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: database
  adapter: postgresql
```

```yaml
# .deploy/database.yaml
database_type: relational
engine: postgresql
migration:
  tool: flyway
  scripts:
  - migrations/V1__create_orders.sql
target_ref: orders-primary
rollback_policy: manual
execution:
  command: /usr/local/bin/db-migrate
  history: orders_migration_history
```

```sql
-- .deploy/migrations/V1__create_orders.sql
CREATE TABLE orders (id BIGINT NOT NULL PRIMARY KEY);
```

Flyway Community aplica los scripts `V<versión>__<descripción>.sql` en orden numérico y valida su checksum antes de migrar. La ruta de búsqueda es `.deploy/`.

## Teradata

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: database
  adapter: teradata
```

```yaml
# .deploy/database.yaml
database_type: relational
engine: teradata
migration:
  tool: bteq
  scripts:
  - migrations/V1__create_orders.sql
target_ref: orders-warehouse
rollback_policy: manual
execution:
  command: /usr/local/bin/db-migrate
  history: orders_migration_history
```

```sql
-- .deploy/migrations/V1__create_orders.sql
CREATE TABLE orders (id BIGINT NOT NULL PRIMARY KEY);
```

BTEQ no mantiene historial: el migrador crea la tabla `execution.history` con versión, descripción, checksum SHA-256, estado y fecha, rechaza un checksum modificado y registra la versión como pendiente antes de ejecutar y la marca aplicada solo si su script terminó sin error.

## MongoDB

```yaml
# .deploy/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: database
  adapter: mongodb
```

```yaml
# .deploy/database.yaml
database_type: nonrelational
engine: mongodb
migration:
  tool: flyway
  scripts:
  - migrations/V1__create_orders.js
target_ref: orders-document
rollback_policy: manual
execution:
  command: /usr/local/bin/db-migrate
  history: orders_migration_history
```

```javascript
// .deploy/migrations/V1__create_orders.js
db.createCollection("orders");
```

Flyway Community ejecuta los scripts JavaScript versionados y conserva su historial en la colección `execution.history`.

## API

La definición OpenAPI es un recurso referenciado dentro de `.deploy/`.

```yaml
# .deploy/golden-path.yaml
---
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: api
```

```yaml
# .deploy/api.yaml
---
api:
  definition: openapi.yaml
  route: /orders
  policy: standard
  rate_limit: 100
  authentication: jwt
target_ref: gateway-dev
healthcheck:
  url: https://gateway-dev.example.com/health
  status_codes:
  - 200
  timeout: 30
```

```yaml
# .deploy/openapi.yaml
---
openapi: 3.0.3
info:
  title: Orders API
  version: 1.0.0
paths:
  /orders:
    get:
      responses:
        '200':
          description: OK
```
