# k8s_ops

`deploy` instala o actualiza un chart con un archivo values nativo; `rollback`
restaura una revisión Helm. Ejecutar en un host con Helm, la colección
`kubernetes.core`, acceso al chart y al archivo de configuración de Kubernetes.
El llamador proporciona las variables obligatorias descritas en
`meta/argument_specs.yml` y protege el archivo kubeconfig.
