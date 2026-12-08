# 鳥海国定公園 観光AIエージェント — バックエンド（FastAPI + uvicorn）
#
# 方針:
#  - GPU は vLLM が専有する（03編 §1.2）。埋め込みは CPU（EMBED_DEVICE=cpu）で回すので、
#    torch は **CPU ホイール**を入れる。uv.lock のまま入れると linux では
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
# 版は uv.lock で固定する（pyproject の >= のままだと、作り直すたびに依存が変わる）。lock から全パッケージの版を書き出し、
# CPU 版の torch に置き換わる cuda 系（nvidia-*・cuda-*・triton）だけ除く。torch は lock と同じ版の +cpu を
# --torch-backend=cpu が取る。uv.lock を直したら（uv lock）イメージを作り直す。
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-emit-project --no-hashes --no-annotate -o /tmp/requirements.txt \
 && grep -viE '^(nvidia-|cuda-|triton==)' /tmp/requirements.txt > /tmp/requirements-cpu.txt \
 && uv venv "$VIRTUAL_ENV" \
 && uv pip install --python "$VIRTUAL_ENV/bin/python" --torch-backend=cpu -r /tmp/requirements-cpu.txt \
 && uv pip check --python "$VIRTUAL_ENV/bin/python" \
 && rm -rf /root/.cache/uv /tmp/requirements.txt /tmp/requirements-cpu.txt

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
