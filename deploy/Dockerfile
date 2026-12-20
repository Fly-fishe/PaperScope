# Build the Vue front end, then serve it together with the FastAPI back end from one container.
FROM node:22.12-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12.8-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 EVALUATION_DIR=/app/evaluation
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY experiments/ experiments/
COPY scripts/ scripts/
COPY data/demo_papers/manifest.json data/demo_papers/manifest.json
COPY data/evaluation/ evaluation/
COPY --from=web /web/dist frontend/dist
RUN useradd --create-home app && mkdir -p /app/data && chown -R app /app/data /app/evaluation
USER app
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')"
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
