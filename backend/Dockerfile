# Imagem de produção. Build: docker build -t parlo-backend backend
FROM python:3.15.1-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1
WORKDIR /app
# Dependências primeiro, para o cache da camada sobreviver a mudanças no código.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.15.1-slim-trixie
RUN useradd --system --uid 10001 --home-dir /app parlo
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY alembic.ini scenarios.yaml readings.yaml ./
COPY migrations ./migrations
# Instalado sem modo editável, os caminhos padrão dos YAMLs apontariam para o site-packages.
ENV PATH=/opt/venv/bin:$PATH \
    PARLO_SCENARIOS_PATH=/app/scenarios.yaml \
    PARLO_READINGS_PATH=/app/readings.yaml \
    PYTHONUNBUFFERED=1
USER parlo
EXPOSE 8000
# Migrações rodam no comando de release do provedor: alembic upgrade head
CMD ["uvicorn", "parlo.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
