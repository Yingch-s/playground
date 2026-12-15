FROM node:22-bookworm-slim AS engine
WORKDIR /engine
COPY api/engine/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYGROUND_EXCHANGE=/exchange
WORKDIR /app/agent_lab
COPY agent_lab/worker.txt .
RUN pip install --disable-pip-version-check --no-cache-dir --require-hashes -r worker.txt
RUN mkdir -p /exchange /app/artifacts/agent-lab && chown -R 1000:1000 /exchange /app/artifacts
COPY --from=engine /engine/node_modules/phaser/dist/phaser.min.js /app/api/engine/node_modules/phaser/dist/
COPY --from=engine /engine/node_modules/phaser/LICENSE.md /app/api/engine/node_modules/phaser/
COPY api/services.py api/policy.py ./
COPY agent_lab/runtime ./runtime
COPY agent_lab/sandbox/runner.cjs agent_lab/sandbox/observe.cjs agent_lab/sandbox/package-lock.json ./sandbox/
COPY agent_lab/*.py ./
USER 1000:1000
CMD ["python","worker.py"]
