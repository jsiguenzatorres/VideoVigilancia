# Contexto de build: ./services (ver docker-compose.yml)
FROM python:3.12-slim

# libgl1/libglib2.0-0: dependencias de opencv-python-headless en Debian slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY common /common
COPY abandoned-object-detector/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY abandoned-object-detector/app ./app

CMD ["python", "-m", "app.main"]
