FROM python:3.12-slim

# FFmpeg (utilidades de video)
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
ARG REQUIREMENTS=requirements.txt
COPY requirements.txt ./
RUN pip install --no-cache-dir -r ${REQUIREMENTS}

COPY . .
ENV PYTHONPATH=/app/backend PYTHONUNBUFFERED=1

# Solo la API. El trabajador se construye con Dockerfile.worker
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
