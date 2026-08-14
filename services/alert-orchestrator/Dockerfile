# Contexto de build: ./services (ver docker-compose.yml) para poder
# copiar el paquete común "vigilancia_common".
FROM python:3.12-slim

WORKDIR /app

COPY common /common
COPY alert-orchestrator/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alert-orchestrator/app ./app

CMD ["python", "-m", "app.main"]
