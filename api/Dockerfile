FROM node:22-bookworm-slim AS engine
WORKDIR /engine
COPY engine/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir --require-hashes -r requirements.txt
COPY *.py *.sql ./
COPY sample/ ./sample/
COPY examples/ ./examples/
COPY --from=engine /engine/node_modules/phaser/dist/phaser.min.js ./sample/phaser.min.js
COPY --from=engine /engine/node_modules/phaser/LICENSE.md ./sample/phaser-LICENSE.txt
USER 65534:65534
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000"]
