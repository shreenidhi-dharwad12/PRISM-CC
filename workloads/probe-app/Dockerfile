FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
ENV PROBE_MODE=cpu
EXPOSE 8080
# 2 workers: enough to use the 1 CPU we request without hiding queueing
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "2", "--log-level", "warning"]
