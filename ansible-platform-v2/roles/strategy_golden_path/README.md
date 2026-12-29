# strategy_golden_path

Capa 2. Valida la solicitud, adquiere el lock, registra y despacha la familia.
Recibe las cinco claves `gp_*` de la solicitud, `gp_platform` y `gp_credentials`;
la guardia de inventario también requiere sus variables operativas. La limpieza
intenta cada operación de cierre aun si otra falla.
