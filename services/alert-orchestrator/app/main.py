from __future__ import annotations

from vigilancia_common.logging_setup import setup_logging

from .config import Settings
from .db import init_engine
from .mqtt_client import build_mqtt_client
from .rules.engine import RuleEngine

logger = setup_logging("alert-orchestrator")


def main() -> None:
    settings = Settings()
    logger.info("Iniciando alert-orchestrator")

    init_engine(settings.database_url)
    engine = RuleEngine(settings.rules_path)
    client = build_mqtt_client(settings, engine)

    try:
        client.loop_forever()
    except KeyboardInterrupt:
        logger.info("Apagando alert-orchestrator")
        client.disconnect()


if __name__ == "__main__":
    main()
