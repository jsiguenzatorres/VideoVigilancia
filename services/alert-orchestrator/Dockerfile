# Contexto de build: ./services (ver docker-compose.yml) para poder
# copiar el paquete común "vigilancia_common".
FROM python:3.12-slim

WORKDIR /app

COPY common /common
COPY alert-orchestrator/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alert-orchestrator/app ./app

# No corre como root: no necesita ningún privilegio (solo habla MQTT/Postgres
# por red y lee rules.yml de solo lectura) — ver docs/seguridad.md.
RUN useradd --system --no-create-home --uid 10001 appuser
USER appuser

CMD ["python", "-m", "app.main"]
