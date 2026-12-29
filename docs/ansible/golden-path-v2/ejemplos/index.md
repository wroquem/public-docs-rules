# Ejemplos de deployment/ para Golden Path v2

> **Diseño propuesto, pendiente de implementación.** Los archivos y valores son ilustrativos; los esquemas y adaptadores aún no existen. Los digests son ficticios.

[Diseño v2](../index.md) · [Inicio](../../../../index.html) · [Versión HTML](index.html)

Cada ejemplo es independiente. El índice identifica proyecto, familia, adaptador y archivos bajo `deployment/`. Las referencias a secretos y destinos deben estar autorizadas por la plataforma. Los archivos incluidos transitivamente también se validan dentro de `deployment/`.

## Node.js en Linux

```yaml
# deployment/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: linux
  adapter: nodejs
  files:
    - linux.yaml
```

```yaml
# deployment/linux.yaml
artifact:
  type: tgz
  ref: oci://registry.example.com/apps/orders:1.4.0
  digest: sha256:1111111111111111111111111111111111111111111111111111111111111111
runtime:
  process_manager: pm2
  entrypoint: server.js
  port: 8080
env:
  NODE_ENV: production
secret_refs:
  DATABASE_URL: orders/database
```

## WebLogic con EAR

```yaml
# deployment/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: linux
  adapter: weblogic
  files:
    - linux.yaml
```

```yaml
# deployment/linux.yaml
artifact:
  type: ear
  ref: oci://registry.example.com/apps/orders-java:2.0.0
  digest: sha256:2222222222222222222222222222222222222222222222222222222222222222
target_ref: orders-cluster
```

## Kubernetes con Helm

```yaml
# deployment/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: k8s
  adapter: helm
  chart: k8s-app
  files:
    - values.yaml
```

```yaml
# deployment/values.yaml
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
# deployment/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: database
  adapter: postgresql
  database_type: relational
  files:
    - database.yaml
    - changelog/db.changelog-master.yaml
    - changelog/001-create-orders.yaml
```

```yaml
# deployment/database.yaml
database_type: relational
engine: postgresql
migration:
  tool: liquibase
  changelog: changelog/db.changelog-master.yaml
  contexts: [prod]
target_ref: orders-primary
```

```yaml
# deployment/changelog/db.changelog-master.yaml
databaseChangeLog:
  - include:
      file: changelog/001-create-orders.yaml
      relativeToChangelogFile: false
```

```yaml
# deployment/changelog/001-create-orders.yaml
databaseChangeLog:
  - changeSet:
      id: 001-create-orders
      author: team
      context: prod
      changes:
        - createTable:
            tableName: orders
            columns:
              - column:
                  name: id
                  type: BIGINT
                  constraints: {primaryKey: true, nullable: false}
      rollback:
        - dropTable: {tableName: orders}
```

El ejemplo muestra la forma de un changelog, no decide la herramienta de migración. La ruta de búsqueda es `deployment/` y se verifican todas las inclusiones.

## Teradata

```yaml
# deployment/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: database
  adapter: teradata
  database_type: relational
  files:
    - database.yaml
    - migrations/001-create-orders.sql
```

```yaml
# deployment/database.yaml
database_type: relational
engine: teradata
migration:
  tool: bteq
  scripts: [migrations/001-create-orders.sql]
target_ref: orders-warehouse
```

```sql
-- deployment/migrations/001-create-orders.sql
CREATE TABLE orders (id BIGINT NOT NULL PRIMARY KEY);
```

`migration.tool: bteq` es ilustrativo y depende de la decisión abierta sobre herramientas. BTEQ no aporta historial de migraciones: el diseño necesita una tabla propia de versión y checksum.

## MongoDB

```yaml
# deployment/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: database
  adapter: mongodb
  database_type: nonrelational
  files:
    - database.yaml
    - migrations/001-create-index.js
```

```yaml
# deployment/database.yaml
database_type: nonrelational
engine: mongodb
migration:
  tool: native
  scripts: [migrations/001-create-index.js]
target_ref: orders-document
```

```javascript
// deployment/migrations/001-create-index.js
db.orders.createIndex({ orderId: 1 }, { unique: true });
```

`migration.tool: native` es ilustrativo y depende de la decisión abierta sobre herramientas. La ejecución nativa y el historial propio son opciones sujetas a diseño y prueba.

## Windows IIS

```yaml
# deployment/golden-path.yaml
apiVersion: goldenpath.example.com/v2alpha1
kind: GoldenPathDeployment
metadata:
  name: orders
spec:
  family: windows
  adapter: iis
  files:
    - windows.yaml
```

```yaml
# deployment/windows.yaml
artifact:
  type: zip
  ref: oci://registry.example.com/apps/orders-web:1.0.0
  digest: sha256:4444444444444444444444444444444444444444444444444444444444444444
site:
  name: orders
  application_pool: orders-pool
  port: 8080
target_ref: orders-iis
```
