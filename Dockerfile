FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates curl gcc && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN pip install --no-cache-dir ".[server]"

RUN mkdir -p /downloads

EXPOSE 18064

VOLUME ["/downloads"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:18064/api/v1/health || exit 1

ENTRYPOINT ["python", "run.py"]
CMD ["-c", "/app/config.yml", "--serve", "--serve-host", "0.0.0.0", "--serve-port", "18064"]
