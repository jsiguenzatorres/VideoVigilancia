"""Constantes de topics MQTT. Ver docs/mqtt-contract.md para el contrato completo.

Regla: `frigate/*` es de solo lectura para los servicios propios. Todo lo que
publicamos va bajo el prefijo `vigilancia/`.
"""


class Topics:
    # --- Frigate (solo lectura) ---
    FRIGATE_EVENTS = "frigate/events"
    FRIGATE_REVIEWS = "frigate/reviews"
    FRIGATE_STATS = "frigate/stats"
    FRIGATE_AVAILABLE = "frigate/available"

    @staticmethod
    def frigate_audio_transcription(camera: str) -> str:
        return f"frigate/{camera}/audio/transcription"

    # --- weapon-detector ---
    @staticmethod
    def weapon_detection(camera: str) -> str:
        return f"vigilancia/weapon-detector/{camera}/detection"

    @staticmethod
    def weapon_status(camera: str) -> str:
        return f"vigilancia/weapon-detector/{camera}/status"

    WEAPON_DETECTION_WILDCARD = "vigilancia/weapon-detector/+/detection"

    # --- audio-risk ---
    @staticmethod
    def audio_risk_alert(camera: str) -> str:
        return f"vigilancia/audio-risk/{camera}/alert"

    @staticmethod
    def audio_risk_status(camera: str) -> str:
        return f"vigilancia/audio-risk/{camera}/status"

    AUDIO_RISK_ALERT_WILDCARD = "vigilancia/audio-risk/+/alert"

    # --- alert-orchestrator ---
    ALERTS = "vigilancia/alert-orchestrator/alerts"

    # --- gdrive-backup ---
    GDRIVE_BACKUP_STATUS = "vigilancia/gdrive-backup/status"

    # --- salud general ---
    @staticmethod
    def health(service: str) -> str:
        return f"vigilancia/system/health/{service}"
