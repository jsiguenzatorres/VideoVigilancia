from __future__ import annotations

from vigilancia_common.logging_setup import setup_logging

from .config import Settings
from .db import get_session, init_engine
from .mqtt_client import build_mqtt_client
from .telegram_clips import ClipBot
from .rules.catalog import sync_catalog
from .rules.engine import RuleEngine

logger = setup_logging("alert-orchestrator")


def _sync_catalog(engine: RuleEngine) -> None:
    # Sin la migración 003 el catálogo no se puede sincronizar, pero el orquestador
    # debe seguir alertando (con todas las reglas activas): no es motivo para caerse.
    session = get_session()
    try:
        sync_catalog(session, engine.rules)
    except Exception:
        session.rollback()
        logger.exception(
            "No se pudo sincronizar el catálogo de reglas; ¿aplicaste postgres/init/003_alert_rules_audit.sql? "
            "Se sigue con todas las reglas activas."
        )
    finally:
        session.close()


def main() -> None:
    settings = Settings()
    logger.info("Iniciando alert-orchestrator")

    init_engine(settings.database_url)
    engine = RuleEngine(settings.rules_path)
    _sync_catalog(engine)
    client = build_mqtt_client(settings, engine)
    if settings.telegram_clip_button and settings.telegram_bot_token and settings.telegram_default_chat_id:
        ClipBot(settings, client.handler.media).start()

    try:
        client.loop_forever()
    except KeyboardInterrupt:
        logger.info("Apagando alert-orchestrator")
        client.disconnect()


if __name__ == "__main__":
    main()
