FROM python:3.12-slim

LABEL org.opencontainers.image.title="${{ values.service_name }}" \
      org.opencontainers.image.vendor="AtlasIDP" \
      atlasidp.team="${{ values.team_name }}" \
      atlasidp.environment="${{ values.environment }}" \
      atlasidp.region="${{ values.aws_region }}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SERVICE_NAME="${{ values.service_name }}" \
    TEAM_NAME="${{ values.team_name }}" \
    ENVIRONMENT="${{ values.environment }}" \
    AWS_REGION="${{ values.aws_region }}" \
    APPLICATION_TYPE="${{ values.application_type }}" \
    DEPLOYMENT_STRATEGY="${{ values.deployment_strategy }}"

WORKDIR /app

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && addgroup --system --gid 1000 appgroup \
    && adduser --system --uid 1000 --ingroup appgroup appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    python3 -m pip uninstall -y pip && \
    rm -rf /usr/local/lib/python3.12/ensurepip

COPY app/ ./app/

RUN chown -R 1000:1000 /app
USER 1000:1000

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
