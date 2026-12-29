# strategy_gp_dispatcher

Capa 2. Valida la solicitud, adquiere el lock, registra y despacha la familia.
Recibe las claves comunes `gp_*` de la solicitud, `gp_platform` y `gp_credentials`;
la guardia de inventario también requiere sus variables operativas. La limpieza
intenta cada operación de cierre aun si otra falla.
