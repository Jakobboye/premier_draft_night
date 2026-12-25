ARG BUILD_FROM=ghcr.io/home-assistant/base:latest
FROM ${BUILD_FROM}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PREMIER_DRAFT_DATA_DIR=/data \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app

RUN apk add --no-cache python3 py3-pip

COPY requirements.txt .
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static
COPY run.sh ./run.sh
RUN chmod +x ./run.sh

EXPOSE 8989

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8989/api/health', timeout=3)"]

CMD ["./run.sh"]

