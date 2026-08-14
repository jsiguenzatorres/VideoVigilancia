# audio-risk

Cubre el requisito 6 (análisis de audio de riesgo) combinando dos caminos:

1. **Clases de audio no verbales de alto riesgo** (`gunshot`, `explosion`, `scream`, `glass`, `alarm`, `siren`, etc. — ya detectadas nativamente por `audio_detection` de Frigate vía YAMNet): se publican de inmediato con un score fijo por clase (`app/config.py: HIGH_RISK_AUDIO_WEIGHTS`), sin pasar por transcripción.
2. **Eventos `speech`**: Frigate no transcribe automáticamente, así que este servicio dispara la transcripción bajo demanda, espera el resultado (con timeout) y aplica keyword-matching en español (`app/keywords.yml`) sobre el texto.

## Ajustar las palabras clave

Edita `app/keywords.yml` (se reconstruye la imagen al cambiarlo, o móntalo como volumen si prefieres iterar sin rebuild). Cada palabra tiene un `weight`; los matches se suman y se acotan a 1.0 como `risk_score`.

## Pendiente / siguiente iteración — verificar contra Frigate real

- **`app/frigate_client.py`**: el endpoint exacto para disparar la transcripción bajo demanda (`POST /api/events/<id>/transcribe`) es una suposición razonable basada en el patrón de la API de Frigate, pero no fue confirmado byte-a-byte contra una instancia real. Verifícalo y ajústalo.
- **`app/main.py` (`on_transcription`)**: asume que el payload de `frigate/<camera>/audio/transcription` trae un campo `id`/`event_id` y `text`/`transcript`. Confírmalo con:
  ```powershell
  mosquitto_sub -h localhost -p 1883 -t "frigate/+/audio/transcription" -v
  ```
- Si tu versión de Frigate dispara la transcripción por MQTT en vez de HTTP, adapta `trigger_transcription` para publicar en el topic de comando correspondiente en vez de hacer el POST.
