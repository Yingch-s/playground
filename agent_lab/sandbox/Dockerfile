FROM node:22-bookworm-slim
RUN apt-get -o Acquire::Retries=2 update && apt-get install -y --no-install-recommends chromium-headless-shell fonts-wqy-zenhei fonts-liberation ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /lab
COPY package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
RUN mkdir -p /exchange && chown 1000:1000 /exchange
USER node
COPY *.cjs ./
ENTRYPOINT ["node", "/lab/runner.cjs"]
