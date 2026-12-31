# 鳥海国定公園 観光AIエージェント — バックエンド（FastAPI + uvicorn）
#
# 方針:
#  - GPU は vLLM が専有する。埋め込みは CPU（EMBED_DEVICE=cpu）で回すので、
#    torch は **CPU ホイール**を入れる。pyproject/uv.lock のままだと linux では
#    cuda-toolkit 一式（数GB）を引くため、uv の `--torch-backend=cpu` で
#    https://download.pytorch.org/whl/cpu から torch を取る。
#    （版は uv.lock のとおり。CUDA 用の行だけ除く。）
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

# 依存だけ先に入れてレイヤをキャッシュする（pyproject.toml / uv.lock の変更でだけ再インストールする）。
# 版は uv.lock のとおりに固定する（CI の検査と同じ版が動く）。lock の torch は CUDA 版なので、
# CUDA 用の行（nvidia-・cuda-・triton）を除いて CPU 版の torch で入れる。
# パイプだと export の失敗を見逃すので、いったんファイルに出してから絞る（該当行が無くても失敗しない）。
COPY pyproject.toml uv.lock ./
RUN uv venv "$VIRTUAL_ENV" \
 && uv export --frozen --no-dev --no-hashes --no-emit-project --no-header -o /tmp/requirements-all.txt \
 && { grep -vE '^(nvidia-|cuda-|triton==)' /tmp/requirements-all.txt > /tmp/requirements.txt || true; } \
 && uv pip install --python "$VIRTUAL_ENV/bin/python" --torch-backend=cpu --no-deps -r /tmp/requirements.txt \
 && uv pip check --python "$VIRTUAL_ENV/bin/python" \
 && rm -rf /root/.cache/uv /tmp/requirements-all.txt /tmp/requirements.txt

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
