FROM node:22-bookworm-slim AS ui
WORKDIR /build/admin
COPY admin/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY admin/build.mjs admin/index.html admin/tsconfig.json ./
COPY admin/src/ ./src/
COPY web/app/ ../web/app/
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY api/requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir --require-hashes -r requirements.txt
COPY api/*.py ./
COPY --from=ui /build/admin/dist ./console
USER 65534:65534
CMD ["uvicorn","admin_main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
