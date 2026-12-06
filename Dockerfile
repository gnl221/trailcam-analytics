FROM python:3.11-slim-bookworm AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 IMAGE_DIR=/images DATA_DIR=/data SCAN_INTERVAL=60 INFERENCE_BACKEND=none
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN mkdir -p /data /images && chown -R 1000:1000 /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3)" || exit 1
USER 1000:1000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]

FROM base AS wildlife
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.7.1 torchvision==0.22.1 \
    && pip install --no-cache-dir speciesnet==5.0.5 \
    && pip check \
    && python -m speciesnet.scripts.run_model --help
ENV INFERENCE_BACKEND=speciesnet CPU_THREADS=4 INFERENCE_BATCH=32 AI_THRESHOLD=0.65 HOME=/data
USER 1000:1000
