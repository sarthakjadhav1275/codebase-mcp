FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MCP_TRANSPORT=http \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    CODEBASE_MCP_HOME=/data \
    CODEBASE_MCP_ROOTS=/data/repos

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . \
    && python -c "import tree_sitter_language_pack as p; p.get_language('python')"

COPY eval ./eval
COPY examples ./examples

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown -R app /data
USER app

EXPOSE 8000
VOLUME ["/data"]

ENTRYPOINT ["codebase-mcp"]
CMD ["serve", "--transport", "http"]
