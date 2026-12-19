# deploy_k8s

Despliega un paquete Kubernetes desde JFrog Artifactory. Las entradas y sus tipos se definen en `meta/argument_specs.yml` y `vars/deploy-k8s/dev.yml` ofrece un ejemplo.

Proporcione `deploy_k8s_credentials` con `cluster_token`, `cluster_password` o `cluster_client_key` según el método de autenticación. Para descargas autenticadas proporcione `registry_username` y `registry_token`. Configure `deploy_k8s_connectivity_timeout` en segundos. Resuelva las credenciales con el lookup `secret` o mediante AAP.

Configure `deploy_k8s_token.renewal` con `backend`, `backend_options`, `map` y `name` para escribir un token renovado mediante `secrets_ops`. El rol verifica el artefacto, aplica los manifiestos y revierte los objetos ante fallos.
