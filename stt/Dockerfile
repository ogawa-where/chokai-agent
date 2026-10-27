# 音声を保存せずローカルの CPU で文字起こしするサービス（PyAV 同梱のデコーダを利用）。
FROM python:3.12-slim
ARG APP_UID=1001
ARG APP_GID=1001
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY app.py vocab.py ./
RUN groupadd -g "$APP_GID" app 2>/dev/null || true
RUN useradd -u "$APP_UID" -g "$APP_GID" -M -s /usr/sbin/nologin app 2>/dev/null || true
USER $APP_UID:$APP_GID
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "9100"]
