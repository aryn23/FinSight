FROM python:3.11-slim

# Hugging Face Spaces runs containers as non-root UID 1000 on port 7860
RUN useradd -m -u 1000 user

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/user \
    PATH="/home/user/.local/bin:${PATH}" \
    HF_HOME=/home/user/.cache/huggingface \
    DATA_DIR=/home/user/data \
    APP_ENV=production \
    PORT=7860

WORKDIR /app

# Create writable data & cache directories for non-root user
RUN mkdir -p /home/user/data /home/user/.cache/huggingface && \
    chown -R user:user /app /home/user

USER user

# Install CPU-only PyTorch first (keeps image much smaller and builds faster on CPU hosts)
COPY --chown=user:user requirements.txt .
RUN pip install --user --upgrade pip && \
    pip install --user torch --index-url https://download.pytorch.org/whl/cpu && \
    pip install --user -r requirements.txt

# Pre-download the local embedding model into the image for fast offline cold starts
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

# Copy backend source
COPY --chown=user:user app.py .
COPY --chown=user:user app ./app

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"7860\")}/health')" || exit 1

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-7860}"]
