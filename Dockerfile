FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SIGNALFORGE_DB=/app/data/signalforge.db
WORKDIR /app
COPY pyproject.toml ./
COPY README.md ./
COPY constraints.txt ./
COPY signalforge ./signalforge
RUN pip install --no-cache-dir -c constraints.txt . && useradd --create-home --uid 10001 signalforge && mkdir -p /app/data && chown -R signalforge:signalforge /app
USER signalforge
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"
CMD ["python", "-m", "uvicorn", "signalforge.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--limit-concurrency", "32", "--timeout-keep-alive", "5", "--no-proxy-headers"]
