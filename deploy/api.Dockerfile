# finance-api: the Python code that owns every ledger write.
# Build context: the repository root (scripts/deploy.sh and scripts/build-images.sh build from a committed archive).
FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# uid/gid 1000 matches the web image's `node` user (secret files are owned by uid 1000).
RUN groupadd --gid 1000 finance \
 && useradd --uid 1000 --gid 1000 --create-home --home-dir /home/finance finance

WORKDIR /app
COPY pyproject.toml ./
COPY finance ./finance
RUN pip install --no-cache-dir '.[export,documents,google]'
# Numbers export runs in its own interpreter, as on the host (finance workbook --numbers-python).
RUN python -m venv /opt/numbers && /opt/numbers/bin/pip install --no-cache-dir 'numbers-parser==4.23.2'

COPY prompts ./prompts
# For the first start of a ready-made install (finance/server/setup.py).
COPY deploy/postgres-init.sql ./deploy/postgres-init.sql
COPY LICENSE THIRD_PARTY.md ./

USER finance
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
CMD ["python", "-m", "finance.server.api"]
