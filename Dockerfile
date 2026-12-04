# syntax=docker/dockerfile:1
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models/huggingface

WORKDIR /app

# faiss-cpu needs the GNU OpenMP runtime; python:3.11-slim does not ship it.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# sentence-transformers depends on torch, and the default Linux wheel pulls the
# full CUDA stack (several GB). This service runs on CPU, so install the CPU
# build first; the requirements pass then sees torch already satisfied.
RUN pip install --no-cache-dir torch \
    --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY regrag ./regrag
COPY app.py ./
COPY static ./static
COPY data ./data

RUN useradd --create-home --uid 10001 regrag \
    && mkdir -p /models/huggingface \
    && chown -R regrag:regrag /app /models

# BGE-M3 is about 2.2 GB. Building with PRELOAD_MODEL=1 makes the image
# self-contained; building without it keeps the image small and expects a
# mounted Hugging Face cache at /models/huggingface.
ARG PRELOAD_MODEL=0
RUN if [ "$PRELOAD_MODEL" = "1" ]; then \
        python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3')"; \
    fi \
    && chown -R regrag:regrag /models

USER regrag

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]