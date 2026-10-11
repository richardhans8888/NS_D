# NusaCarbon Private Technologies: web app + API in one container (Google Cloud Run, Render, ...).
# Stage 1 builds the React app; stage 2 runs the FastAPI server. Earth Engine does the heavy computing.
FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
# Optional CNN (PyTorch CPU, ~200 MB): build with  --build-arg WITH_ML=1
ARG WITH_ML=0
RUN if [ "$WITH_ML" = "1" ]; then pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.9.1" && pip install "numpy>=1.26"; fi
COPY backend backend
COPY --from=web /web/dist frontend/dist
WORKDIR /app/backend
EXPOSE 8080
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
