FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends bash curl ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 energy \
    && mkdir data && chown energy:energy data

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM base AS tests
COPY requirements-dev.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY energymap/ energymap/
COPY tests/ tests/
USER energy
CMD ["python", "-m", "pytest", "-p", "no:cacheprovider", "-q"]

FROM base AS app
COPY .streamlit/ .streamlit/
COPY static/ static/
COPY scripts/ scripts/
COPY energymap/ energymap/
COPY app.py .

USER energy
EXPOSE 8501
ENTRYPOINT ["bash", "scripts/start.sh"]
