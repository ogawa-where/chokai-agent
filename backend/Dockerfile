# 鳥海国定公園 観光AIエージェント — バックエンド（FastAPI + uvicorn）
#
# 方針:
#  - GPU は vLLM が専有する（03編 §1.2）。埋め込みは CPU（EMBED_DEVICE=cpu）で回すので、
#    torch は **CPU ホイール**を入れる。pyproject/uv.lock のままだと linux では
#    cuda-toolkit 一式（数GB）を引くため、uv の `--torch-backend=cpu` で
#    https://download.pytorch.org/whl/cpu から torch を取る。
#    （検証: `uv pip compile --torch-backend=cpu backend/pyproject.toml` → torch==2.13.0+cpu、
#      nvidia-* / cuda-* は 0 パッケージ）
#  - モデル（ruri-v3-310m / bge-m3）はイメージに焼かず、ホストの HF キャッシュを
#    読み取り専用でマウントして使う（compose.yaml）。
FROM python:3.12-slim

# uid/gid はホストの実行ユーザに合わせる（バインドマウントした backend/.cache に
# root 所有のファイルを作らないため）。compose の build.args から渡す。
ARG APP_UID=1001
ARG APP_GID=1001
ARG UV_VERSION=0.12.1

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    HOME=/tmp

RUN pip install --no-cache-dir "uv==${UV_VERSION}"

WORKDIR /app

# 依存だけ先に入れてレイヤをキャッシュする（アプリコードの変更で再インストールしない）
COPY pyproject.toml ./
RUN uv venv "$VIRTUAL_ENV" \
 && uv pip install --python "$VIRTUAL_ENV/bin/python" --torch-backend=cpu -r pyproject.toml \
 && rm -rf /root/.cache/uv

COPY app ./app
# DB の移行（起動時に app.core.startup.init_db が alembic upgrade head を流す）
COPY alembic.ini ./
COPY alembic ./alembic

# 実行ユーザ（マウントした .cache へ書けるように、ホストと同じ uid/gid にする）
RUN groupadd -g "$APP_GID" app 2>/dev/null || true \
 && useradd -u "$APP_UID" -g "$APP_GID" -M -d /tmp -s /usr/sbin/nologin app 2>/dev/null || true \
 && mkdir -p /app/.cache && chown -R "$APP_UID:$APP_GID" /app/.cache
USER $APP_UID:$APP_GID

EXPOSE 8100
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
