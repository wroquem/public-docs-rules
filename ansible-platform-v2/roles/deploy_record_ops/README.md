# deploy_record_ops

Capa 1. `start` guarda el estado inicial y `finish` publica ID, commit y estado mediante `set_stats`; ambos anexan además un evento al registro central y toleran que el inicio no haya terminado.

El registro central es un bucket compatible con S3 (`gp_platform.record_backend`: `endpoint` https, `bucket`, `region`, `prefix`). `files/record_event.py` firma con SigV4 y crea un objeto por evento con `If-None-Match: *`: `<prefix>/<request_id>/0001-started.json` y `0002-succeeded.json` o `0002-failed.json`. Nunca sobrescribe ni borra: un reintento idéntico se acepta (`duplicate`) y uno con otro contenido falla. El evento solo lleva campos de una lista permitida (solicitud, proyecto, familia, adaptador, ambiente, commit, ID, usuario y plantilla del job de AAP, y la hora), nunca secretos ni variables completas.

Las llaves llegan por el tipo de credencial `Golden Path registro de eventos` (`GP_RECORD_ACCESS_KEY` y `GP_RECORD_SECRET_KEY`), separado de las credenciales de despliegue. La inmutabilidad real depende del bucket: conceder solo `PutObject` y `GetObject` sobre el prefijo, denegar `DeleteObject` y activar bloqueo de objetos o versionado con retención; el cliente por sí solo no puede impedir que otro actor con permisos borre. Las pruebas usan un servidor local; la integración con el almacenamiento real debe validarse en el entorno.
