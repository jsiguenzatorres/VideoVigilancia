# Contexto de build: ./services (ver docker-compose.yml)
FROM python:3.12-slim

WORKDIR /app

COPY common /common
COPY api-backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api-backend/app ./app

# No corre como root — solo sirve HTTP en :8000 y habla con Postgres/MQTT por
# red, ningún privilegio adicional necesario (ver docs/seguridad.md).
RUN useradd --system --no-create-home --uid 10001 appuser
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
