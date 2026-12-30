# strategy_gp_k8s

Capa 2. Orquesta la familia `k8s` con despacho cerrado. Requiere
`strategy_gp_k8s_context`, `strategy_gp_k8s_config`, `strategy_gp_k8s_resources`,
`strategy_gp_k8s_targets` y `strategy_gp_k8s_credentials`; el dispatcher las arma.
Los roles `credentials_ops`, `k8s_ops` y `artifact_ops` deben estar disponibles en la plataforma.

Sirve para Kubernetes y OpenShift con el mismo flujo. Si el destino de la plataforma
trae `ensure_namespace: true`, crea el namespace o el Project (`distribution: openshift`)
antes de desplegar el chart.
