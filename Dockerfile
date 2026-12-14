# Backend image: one image, four roles (selected by the command):
#   api        uvicorn api.main:app
#   worker     python -m worker.main
#   predictor  uvicorn predictor.main:app
#   simcluster uvicorn simcluster.service:app   (local simulation only)
FROM python:3.12-slim AS base
ARG TARGETARCH
ARG KUBECTL_VERSION=v1.32.13
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PYTHONPATH=/app/src
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl \
 && curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${TARGETARCH}/kubectl" \
 && curl -fsSLo /tmp/kubectl.sha256 "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${TARGETARCH}/kubectl.sha256" \
 && echo "$(cat /tmp/kubectl.sha256)  /usr/local/bin/kubectl" | sha256sum -c - \
 && rm /tmp/kubectl.sha256 \
 && chmod +x /usr/local/bin/kubectl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.2" \
 && pip install -r requirements.txt
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
COPY workloads ./workloads
RUN useradd --uid 10001 --create-home app && chown -R app /app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=3s CMD curl -fs http://localhost:8000/healthz || exit 1
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
