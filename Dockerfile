FROM python:3.13.2-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt     && python -m pip check

RUN groupadd --gid 10001 commerceiq     && useradd --uid 10001 --gid 10001     --create-home commerceiq

COPY --chown=10001:10001 src/ ./src/
COPY --chown=10001:10001 dashboard/ ./dashboard/
COPY --chown=10001:10001 docs/knowledge_base/ ./docs/knowledge_base/
COPY --chown=10001:10001 .streamlit/config.toml ./.streamlit/config.toml

RUN mkdir -p /app/reports /app/logs /app/models     && chown -R 10001:10001 /app

USER 10001:10001

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s     CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)"

CMD ["python", "-m", "streamlit", "run", "dashboard/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
