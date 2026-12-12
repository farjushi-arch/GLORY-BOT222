# MATRIX GLORY BOT - works on Railway, any VPS (docker) and GitHub-based deploys.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    MATRIX_HOME=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN mkdir -p /data

# Railway injects PORT; locally the app falls back to 20000.
EXPOSE 20000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/api/ping' % os.environ.get('PORT','20000'),timeout=4)" || exit 1

CMD ["python", "main.py"]

