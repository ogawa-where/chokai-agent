FROM python:3.12-slim
WORKDIR /app
COPY switcher.py .
# Docker ソケットを操作するため root のまま実行する。
CMD ["python", "-u", "switcher.py"]
