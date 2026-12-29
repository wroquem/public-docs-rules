# deploy_record_ops

Capa 1. `start` guarda un estado inicial y `finish` publica únicamente ID,
commit y estado mediante `set_stats`; tolera que el inicio no haya terminado.
No implementa almacenamiento persistente.
