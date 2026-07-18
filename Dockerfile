FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TORCH_DEVICE=cpu \
    HF_HOME=/opt/marker-models/huggingface \
    XDG_CACHE_HOME=/opt/marker-models/cache

RUN apt-get update && apt-get install -y --no-install-recommends \
      libgl1 \
      libglib2.0-0 \
      libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY preload_models.py ./
RUN python preload_models.py
ENV FONT_DIR=/opt/marker-models/fonts \
    FONT_PATH=/opt/marker-models/fonts/GoNotoCurrent-Regular.ttf
RUN python -c "from marker.util import download_font; download_font()"

COPY app.py ./

RUN useradd --create-home --uid 10001 marker \
    && mkdir -p /tmp/marker-jobs \
    && chown -R marker:marker /app /tmp/marker-jobs

USER marker
EXPOSE 8080

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
