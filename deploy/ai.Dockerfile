# finance-ai: Codex behind a small HTTP service. No ledger, no private folder (see ai/server.mjs).
FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/* \
 && npm install -g @openai/codex@0.172.0 && npm cache clean --force \
 && install -d -m 0777 /codex
WORKDIR /app
COPY ai/server.mjs ./
ENV CODEX_HOME=/codex HOME=/tmp PORT=8080
USER node
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:8080/health').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"]
CMD ["node", "server.mjs"]
