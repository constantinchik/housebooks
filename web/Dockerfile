# finance-web: the Next.js dashboard. Build context: web/.
FROM node:22.22.0-bookworm-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM deps AS build
ENV NEXT_TELEMETRY_DISABLED=1
COPY . .
RUN npm run build

FROM node:22.22.0-bookworm-slim
# Shown in Settings; empty in an install built from the repository.
ARG HOUSEBOOKS_VERSION=
ENV NODE_ENV=production \
    HOUSEBOOKS_VERSION=$HOUSEBOOKS_VERSION \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
WORKDIR /app
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
USER node
EXPOSE 3000
# The probe isn't signed in, so a healthy gate answers 421 (unknown host) or leads to the sign-in page;
# 503 means signing in is misconfigured or the ledger is unreachable.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:3000/').then(r => process.exit(r.status === 503 || r.status >= 500 ? 1 : 0)).catch(() => process.exit(1))"]
CMD ["node", "server.js"]
