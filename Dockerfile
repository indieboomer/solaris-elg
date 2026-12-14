# SOLARIS-ELG – single-container research instrument (FastAPI + static UI + SQLite queue)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app \
    HOME=/home/elg \
    ELG_DATA=/data \
    ELG_INTERNAL_PORT=8000 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1

RUN groupadd -g 1000 elg && useradd -u 1000 -g 1000 -m -d /home/elg elg
WORKDIR /app
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . /app
RUN mkdir -p /data && chown -R elg:elg /data /app /home/elg

ARG ELG_VERSION=dev
LABEL org.opencontainers.image.title="SOLARIS-ELG" \
      org.opencontainers.image.description="Verification instrument for the ELG-1, ELG-4 and ELG-5 targets" \
      org.opencontainers.image.version="${ELG_VERSION}" \
      org.opencontainers.image.source="https://github.com/indieboomer/solaris-elg"

USER elg
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=8)" || exit 1

CMD ["python", "-m", "elg.main"]
