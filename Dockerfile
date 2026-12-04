# syntax=docker/dockerfile:1

# Claude Code, installed with the native installer as a non-root user and pinned.
FROM python:3.15-slim AS claude-code
ARG CLAUDE_CODE_VERSION=2.1.336
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 installer
USER installer
RUN curl -fsSL https://claude.ai/install.sh -o /tmp/install.sh \
 && bash /tmp/install.sh "${CLAUDE_CODE_VERSION}" \
 && cp "$(readlink -f "$HOME/.local/bin/claude")" /tmp/claude \
 && /tmp/claude --version

FROM python:3.15-slim
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/mcp \
    CLAUDE_CONFIG_DIR=/home/mcp/.claude \
    DISABLE_AUTOUPDATER=1
WORKDIR /app
COPY app/requirements.txt .
RUN pip install -r requirements.txt
# The binary is root-owned and read-only to the server, so it can't update or change itself.
COPY --from=claude-code --chmod=0755 /tmp/claude /usr/local/bin/claude
# Claude Code runs in /srv/empty: an empty directory it can't write to.
RUN useradd --create-home --home-dir /home/mcp --uid 10001 mcp \
 && mkdir -p /srv/empty /home/mcp/.claude \
 && chmod 0555 /srv/empty \
 && chown mcp:mcp /home/mcp/.claude
COPY app/*.py ./
USER mcp
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"]
CMD ["python", "server.py"]
