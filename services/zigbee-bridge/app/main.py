from __future__ import annotations

import logging
import sys
import time

from .bridge import ZigbeeBridge
from .config import Settings
from .devices import load_config
from .mqtt_client import SERVICE, build_mqtt_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(SERVICE)


def main() -> None:
    settings = Settings()
    try:
        config = load_config(settings.zigbee_devices_file)
    except ValueError as exc:
        # Un botón de pánico mal descrito no debe fallar en silencio: mejor no arrancar y que el watchdog lo avise.
        logger.error("%s", exc)
        sys.exit(1)

    logger.info("%d dispositivos: %s; sirena por reglas %s",
                len(config.devices), ", ".join(sorted(config.devices)),
                sorted(config.siren.on_rules) if config.sirens else "(sin sirena)")
    client = build_mqtt_client(settings, lambda publish: ZigbeeBridge(config, publish))
    bridge: ZigbeeBridge = client.bridge  # type: ignore[attr-defined]
    client.loop_start()
    try:
        while True:
            time.sleep(1)
            bridge.tick(time.monotonic())
    except KeyboardInterrupt:
        pass
    finally:
        client.publish(f"vigilancia/system/health/{SERVICE}", "offline", retain=True).wait_for_publish(2)
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
