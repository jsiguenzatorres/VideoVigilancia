# Contexto de build: ./services (ver docker-compose.yml)
FROM python:3.12-slim

WORKDIR /app

COPY common /common
COPY zigbee-bridge/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY zigbee-bridge/app ./app

CMD ["python", "-m", "app.main"]
