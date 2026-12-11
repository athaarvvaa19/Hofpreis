# HofPreis production image: FastAPI backend + built React frontend, served from one origin.
#   docker build -t hofpreis .
#   docker run -p 8000:8000 -e DATABASE_URL=... [-e ANTHROPIC_API_KEY=...] hofpreis
# Fill an empty database once:  docker run --rm -e DATABASE_URL=... hofpreis bash scripts/seed_database.sh

FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FRONTEND_DIST=/app/frontend_dist PORT=8000
WORKDIR /app/backend
COPY backend/requirements.txt backend/requirements-seed.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-seed.txt
COPY backend/app ./app
COPY scripts /app/scripts
COPY --from=frontend /frontend/dist /app/frontend_dist
WORKDIR /app
RUN useradd --create-home hofpreis && mkdir -p /app/datasets && chown -R hofpreis /app
USER hofpreis
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://localhost:{os.environ.get(\"PORT\",\"8000\")}/api/health')"
CMD ["sh", "-c", "cd /app/backend && uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]
