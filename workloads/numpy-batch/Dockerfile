FROM python:3.12-slim
RUN pip install --no-cache-dir numpy==2.2.1
WORKDIR /app
COPY batch.py .
ENTRYPOINT ["python", "batch.py"]
