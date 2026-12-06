FROM python:3.12-slim

# FFmpeg (con libass para subtítulos) y fuentes
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
ARG REQUIREMENTS=requirements-worker.txt
COPY requirements.txt requirements-worker.txt ./
RUN pip install --no-cache-dir -r ${REQUIREMENTS}

COPY . .
ENV PYTHONPATH=/app/backend PYTHONUNBUFFERED=1

# Por defecto: API. El trabajador usa: python -m app.cli worker
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
