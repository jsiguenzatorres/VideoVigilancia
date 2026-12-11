"""Tipos de organización que el cliente elige en el dashboard. Cada regla de
services/alert-orchestrator/app/rules/rules.yml declara en `profiles` para
cuáles de estos tipos se sugiere activada por defecto."""

BUSINESS_TYPES: dict[str, str] = {
    "transporte_publico": "Transporte público",
    "centro_educativo": "Centro educativo",
    "cooperativa_banco": "Cooperativa / Banco",
    "casa_habitacion": "Casa de habitación",
    "tienda": "Tienda",
    "negocio": "Negocio (general)",
    "otro": "Otro",
}
