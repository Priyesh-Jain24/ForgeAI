FROM ghcr.io/astral-sh/uv:0.13.15 AS uv
FROM python:3.12-slim AS api
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src src
COPY examples/shipping examples/shipping
RUN uv sync --frozen --no-dev --no-editable --no-cache && mkdir .forgeai && chown 10001:10001 .forgeai
ENV PATH="/app/.venv/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["sh","-ec","export FORGEAI_API_TOKEN=$(cat /run/secrets/operator) FORGEAI_REVIEW_TOKEN=$(cat /run/secrets/reviewer) && exec python -I -B -m uvicorn forgeai.api:create_app --factory --host 0.0.0.0 --workers 1 --no-access-log"]

FROM node:22-bookworm-slim AS web
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY frontend/package*.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --ignore-scripts --no-fund --no-audit --fetch-timeout=60000 --fetch-retries=2 --maxsockets=6
COPY frontend/ ./
RUN npm run build
ENV NODE_ENV=production
USER node
CMD ["sh","-ec","export FORGEAI_API_TOKEN=$(cat /run/secrets/operator) && exec node node_modules/next/dist/bin/next start -H 0.0.0.0"]
