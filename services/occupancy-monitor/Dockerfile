# Contexto de build: ./services (ver docker-compose.yml)
FROM python:3.12-slim

WORKDIR /app

COPY common /common
COPY occupancy-monitor/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY occupancy-monitor/app ./app

RUN useradd --system --no-create-home --uid 10001 appuser
USER appuser

CMD ["python", "-m", "app.main"]
