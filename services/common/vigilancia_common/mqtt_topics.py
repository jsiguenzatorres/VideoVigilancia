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

    HEALTH_WILDCARD = "vigilancia/system/health/+"
    # Coincide con vigilancia/weapon-detector/<camara>/status y
    # vigilancia/audio-risk/<camara>/status (LWT por-cámara de cada detector).
    SERVICE_STATUS_WILDCARD = "vigilancia/+/+/status"

    # --- botón de pánico (manual, disparado desde api-backend) ---
    MANUAL_PANIC = "vigilancia/manual/panic"

    # --- occupancy-monitor (aforo por zona) ---
    @staticmethod
    def occupancy_alert(zone: str) -> str:
        return f"vigilancia/occupancy-monitor/{zone}/alert"

    OCCUPANCY_ALERT_WILDCARD = "vigilancia/occupancy-monitor/+/alert"

    # Cola / tiempo de espera (mismo servicio). Termina en "queue-alert", NO en "/alert",
    # para no confundirse con las alertas de aforo.
    @staticmethod
    def queue_alert(zone: str) -> str:
        return f"vigilancia/occupancy-monitor/{zone}/queue-alert"

    QUEUE_ALERT_WILDCARD = "vigilancia/occupancy-monitor/+/queue-alert"

    # --- abandoned-object-detector ---
    @staticmethod
    def abandoned_object_detection(camera: str) -> str:
        return f"vigilancia/abandoned-object-detector/{camera}/detection"

    ABANDONED_OBJECT_WILDCARD = "vigilancia/abandoned-object-detector/+/detection"

    # --- camera-tamper-detector (sabotaje de cámara) ---
    @staticmethod
    def camera_tamper_detection(camera: str) -> str:
        return f"vigilancia/camera-tamper-detector/{camera}/detection"

    CAMERA_TAMPER_WILDCARD = "vigilancia/camera-tamper-detector/+/detection"

    # --- fire-smoke-detector (fuego y humo) ---
    @staticmethod
    def fire_smoke_detection(camera: str) -> str:
        return f"vigilancia/fire-smoke-detector/{camera}/detection"

    FIRE_SMOKE_WILDCARD = "vigilancia/fire-smoke-detector/+/detection"

    # --- face-cover-detector (rostro cubierto: pasamontañas, casco integral...) ---
    @staticmethod
    def face_cover_detection(camera: str) -> str:
        return f"vigilancia/face-cover-detector/{camera}/detection"

    FACE_COVER_WILDCARD = "vigilancia/face-cover-detector/+/detection"

    # --- behavior-detector (pelea probable, persona en el suelo, dos personas juntas en el cajero) ---
    @staticmethod
    def behavior_detection(camera: str) -> str:
        return f"vigilancia/behavior-detector/{camera}/detection"

    BEHAVIOR_WILDCARD = "vigilancia/behavior-detector/+/detection"

    # --- zigbee-bridge (contactos de puerta y sensores físicos; el pánico físico usa MANUAL_PANIC) ---
    @staticmethod
    def physical_event(device: str) -> str:
        return f"vigilancia/physical/{device}/event"

    PHYSICAL_WILDCARD = "vigilancia/physical/+/event"
