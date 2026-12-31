FROM python:3.11-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN useradd --uid 10001 --create-home studio
COPY requirements-api.txt ./
RUN python -m pip install -r requirements-api.txt

FROM base AS api
COPY avabarg/ ./avabarg/
COPY studio/ ./studio/
COPY docs/vazirmatn.woff2 docs/OFL.txt docs/prompt.pcm ./docs/
USER studio
EXPOSE 8784
CMD ["python","-m","uvicorn","avabarg.studio.api:app","--host","0.0.0.0","--port","8784","--no-access-log","--no-proxy-headers","--limit-concurrency","64"]

FROM base AS worker
ENV HF_HOME=/home/studio/models HF_HUB_DISABLE_XET=1
RUN apt-get update && apt-get install -y --no-install-recommends git libgomp1 libsndfile1 \
    && rm -rf /var/lib/apt/lists/* && install -o studio -g studio -d "$HF_HOME"
COPY requirements.txt requirements-studio.txt ./
RUN python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu \
    && python -m pip install -r requirements-studio.txt
COPY avabarg/ ./avabarg/
COPY docs/reading.js docs/passage.txt ./docs/
USER studio
CMD ["python","-m","avabarg.studio.worker"]
