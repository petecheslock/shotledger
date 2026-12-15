# ShotLedger web dashboard.
#
# Everything that matters lives in /data (SQLite db + raw report JSON). Mount a
# volume there, or the history dies with the container:
#
#   docker run -d --name shotledger -p 127.0.0.1:8321:8321 \
#     -v "$PWD/data:/data" ghcr.io/petecheslock/shotledger:latest

FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# copy: the venv is copied across a filesystem boundary into the runtime stage.
# never download a second interpreter: the base image already pins 3.12, which
# satisfies this project's >=3.11.
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first: this layer is only rebuilt when the lockfile changes.
# --no-dev keeps pytest/httpx out of the runtime image.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-install-project --no-dev --no-editable

# Project source. Hatchling ships src/shotledger as the wheel, including the
# Jinja templates in src/shotledger/web/templates, which pages.py loads by
# filesystem path relative to __file__.
COPY src ./src
# Stamp the exact commit this image was built from; the web footer shows it.
# Empty default: a sha-less build still works, the footer just says "unknown".
ARG BUILD_SHA=""
ARG BUILD_TIME=""
RUN printf '"""Generated at image build time; read by shotledger.build_info."""\nSHA = "%s"\nBUILD_TIME = "%s"\n' \
      "$BUILD_SHA" "$BUILD_TIME" > src/shotledger/_buildinfo.py
RUN uv sync --frozen --no-dev --no-editable

# The first sync cached the dev group's wheels in the shared cache; --inexact
# trims anything outside the runtime dependency set back out of the venv.
RUN uv sync --frozen --no-dev --no-editable --inexact

FROM python:3.12-slim

RUN useradd --create-home --uid 10001 shotledger \
 && mkdir -p /data /archive \
 && chown -R shotledger:shotledger /data /archive

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    SHOTLEDGER_DATA_DIR=/data \
    SHOTLEDGER_HOST=0.0.0.0 \
    SHOTLEDGER_PORT=8321 \
    HOME=/home/shotledger

WORKDIR /app
COPY --from=builder --chown=shotledger:shotledger /app/.venv /app/.venv
USER shotledger
EXPOSE 8321

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os,urllib.request as u; u.urlopen('http://127.0.0.1:'+os.environ['SHOTLEDGER_PORT']+'/healthz').read()"]

ENTRYPOINT ["shotledger"]
CMD ["serve"]
