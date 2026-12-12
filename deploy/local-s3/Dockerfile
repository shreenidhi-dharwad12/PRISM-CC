# Local S3-compatible object store for docker compose (moto server).
# MinIO's free images were withdrawn from Docker Hub and quay.io in 2026, so we build our own
# from PyPI instead of depending on a third-party image. In-memory: objects reset when this
# container restarts (fine for local use; on AWS the real Amazon S3 is used).
FROM python:3.12-slim
RUN pip install --no-cache-dir "moto[server]>=5" && useradd --uid 10001 app
USER 10001
EXPOSE 9000
HEALTHCHECK --interval=5s --timeout=3s --retries=20 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:9000/moto-api/')"
CMD ["moto_server", "-H", "0.0.0.0", "-p", "9000"]
