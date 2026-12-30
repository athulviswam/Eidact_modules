# One image for the web app and the worker. Builds on Arm (Oracle's free
# Ampere VMs) and x86 alike.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    EIDACT_ENV=production \
    EIDACT_DATA=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY eidact ./eidact
COPY web ./web
COPY config ./config
COPY contracts ./contracts
COPY semantic ./semantic
COPY sql ./sql
COPY migrations ./migrations
COPY demo ./demo

# Never run as root inside the container.
RUN useradd --uid 10001 --create-home eidact && mkdir -p /data && chown eidact:eidact /data
USER eidact

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

CMD ["uvicorn", "eidact.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-server-header"]
