# inventory_guard_ops

Valida el inventario y excluye hosts que no pertenezcan al destino antes de
conectar. Invocar al comienzo del play, con `gather_facts: false`, antes de
cualquier tarea remota. `inventory_guard_ops_inventory_environment` debe provenir
de una fuente confiable del inventario, independiente de la solicitud; el llamador
debe impedir que se sobrescriba desde la interfaz de solicitudes.

Variables obligatorias: `gp_environment`,
`inventory_guard_ops_inventory_environment` e `inventory_guard_ops_target_hosts`.
