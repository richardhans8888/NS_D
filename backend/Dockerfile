# NusaCarbon API (FastAPI + Google Earth Engine). Port 8081.
# Build from the repository root:  docker build -f backend/Dockerfile -t nusacarbon-api .
# The web app is a separate container (frontend/Dockerfile, port 8082); docker-compose.yml runs both.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PORT=8081
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
# Optional CNN (PyTorch CPU, ~200 MB): build with  --build-arg WITH_ML=1
ARG WITH_ML=0
RUN if [ "$WITH_ML" = "1" ]; then pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.9.1" && pip install "numpy>=1.26"; fi
COPY backend backend
RUN mkdir -p backend/data backend/.cache outputs frontend/dist
WORKDIR /app/backend
EXPOSE 8081
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8081') + '/api/ping', timeout=4)" || exit 1
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8081} --proxy-headers --forwarded-allow-ips='*'"]
