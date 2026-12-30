"""単一 GPU のモデルを、固定した二つのコンテナ間で切り替える。"""

import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import threading
import time
from datetime import datetime, timezone

TARGETS = {
    "detailed": {"container": "chokai-vllm", "url": "http://vllm:8000"},
    "fast": {"container": "chokai-vllm-fast", "url": "http://vllm-fast:8000"},
}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def log(message):
    print(f"{timestamp()} {message}", flush=True)


class UnixConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect("/var/run/docker.sock")


class Docker:
    def container(self, target, action="json"):
        # 外部入力をパスに埋め込まず、固定の名前と三操作だけを許す。
        if target not in TARGETS or action not in ("json", "start", "stop"):
            raise ValueError("許可されていない Docker 操作")
        conn = UnixConnection("localhost", timeout=40)
        path = f"/containers/{TARGETS[target]['container']}/{action}"
        if action == "stop":
            path += "?t=30"
        try:
            conn.request("GET" if action == "json" else "POST", path)
            response = conn.getresponse()
            body = response.read()
            if response.status == 404 and action == "json":
                return None
            if response.status not in (200, 204, 304):
                raise RuntimeError(f"Docker {action}: HTTP {response.status} {body.decode(errors='replace')}")
            return json.loads(body) if action == "json" else None
        finally:
            conn.close()


def wait_ready(target, timeout):
    deadline = time.monotonic() + timeout
    host = TARGETS[target]["url"].removeprefix("http://")
    while time.monotonic() < deadline:
        try:
            for path in ("/health", "/v1/models"):
                conn = http.client.HTTPConnection(host, timeout=max(0.01, min(5, deadline - time.monotonic())))
                try:
                    conn.request("GET", path)
                    response = conn.getresponse()
                    body = response.read()
                    if response.status != 200:
                        raise ValueError("準備中")
                    if path == "/v1/models":
                        data = json.loads(body).get("data")
                        if not isinstance(data, list) or not data:
                            raise ValueError("モデル未登録")
                finally:
                    conn.close()
            return
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            time.sleep(max(0, min(2, deadline - time.monotonic())))
    raise TimeoutError("モデルの準備が制限時間内に完了しなかった")


class Switcher:
    def __init__(self, docker=None, wait=None, timeout=None):
        self.docker = docker or Docker()
        self.wait = wait or wait_ready
        self.timeout = float(os.environ.get("SWITCH_TIMEOUT_S", "840")) if timeout is None else timeout
        self.lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.state = dict(
            switching=False, target=None, started_at=None, last_switched_at=None, last_elapsed_s=None, last_error=None
        )

    def update(self, **values):
        with self.state_lock:
            self.state.update(values)

    def status(self):
        running, missing = {}, []
        for key in TARGETS:
            info = self.docker.container(key)
            running[key] = bool(info and info["State"]["Running"])
            if info is None:
                missing.append(key)
        active = [key for key, value in running.items() if value]
        with self.state_lock:
            return dict(
                self.state, active=active[0] if len(active) == 1 else active or None, running=running, missing=missing
            )

    def switch(self, target):
        if not isinstance(target, str) or target not in TARGETS:
            return 400, dict(ok=False, error="target は detailed または fast を指定する")
        if not self.lock.acquire(blocking=False):
            return 409, dict(ok=False, error="切り替え中")
        started = time.monotonic()
        original = []
        touched = False
        self.update(switching=True, target=target, started_at=timestamp(), last_error=None)
        log(f"切り替え開始 target={target}")
        try:
            if self.docker.container(target) is None:
                error = "対象コンテナが無い。docker compose --profile fast create vllm-fast を先に実行する（detailed は docker compose create vllm）"
                self.update(last_error=error)
                return 409, dict(ok=False, error=error)
            for key in TARGETS:
                if key != target:
                    info = self.docker.container(key)
                    if info and info["State"]["Running"]:
                        original.append(key)
            for key in original:
                touched = True
                log(f"停止 target={key}")
                self.docker.container(key, "stop")
            touched = True
            log(f"起動 target={target}")
            self.docker.container(target, "start")
            self.wait(target, self.timeout)
            elapsed = round(time.monotonic() - started, 3)
            self.update(last_switched_at=timestamp(), last_elapsed_s=elapsed)
            log(f"準備完了 target={target} 所要時間={elapsed}秒")
            return 200, dict(ok=True, active=target, elapsed_s=elapsed)
        except Exception as exc:
            errors = [str(exc)]
            rolled_back = None
            if touched:
                # 対象の停止に失敗したら、GPU 競合を避けるため元のモデルを起動しない。
                try:
                    log(f"ロールバック停止 target={target}")
                    self.docker.container(target, "stop")
                    for key in original:
                        log(f"ロールバック起動 target={key}")
                        self.docker.container(key, "start")
                        rolled_back = key
                except Exception as rollback_error:
                    errors.append(f"復旧失敗: {rollback_error}")
            error = "; ".join(errors)
            self.update(last_error=error, last_elapsed_s=round(time.monotonic() - started, 3))
            log(f"切り替え失敗 target={target} error={error} 所要時間={time.monotonic() - started:.3f}秒")
            return (504 if isinstance(exc, TimeoutError) else 500), dict(
                ok=False, error=error, rolled_back_to=rolled_back
            )
        finally:
            self.update(switching=False)
            self.lock.release()


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            # 呼び出し側（backend の状態確認は 3 秒）が先に切った。切り替えには影響しない
            log(f"応答を返す前に接続が切れた path={self.path}")

    def dispatch(self):
        self.connection.settimeout(10)
        if self.path not in ("/status", "/switch"):
            return self.reply(404, dict(error="パスが存在しない"))
        if (self.path, self.command) not in (("/status", "GET"), ("/switch", "POST")):
            return self.reply(405, dict(error="メソッドが許可されていない"))
        try:
            if self.headers.get("Transfer-Encoding"):
                return self.reply(400, dict(error="Transfer-Encoding は非対応"))
            size = int(self.headers.get("Content-Length", "0"))
            if size < 0 or size > 1024:
                return self.reply(413, dict(error="本文は 1KB まで"))
            if self.command == "GET":
                return self.reply(200, self.server.switcher.status())
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("JSON オブジェクトが必要")
            code, result = self.server.switcher.switch(body.get("target"))
            return self.reply(code, result)
        except (ValueError, UnicodeError):
            return self.reply(400, dict(error="JSON 本文が不正"))
        except Exception as exc:
            return self.reply(500, dict(error=str(exc)))

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = dispatch

    def __getattr__(self, name):
        if name.startswith("do_"):
            return self.dispatch
        raise AttributeError(name)

    def log_message(self, fmt, *args):
        log(fmt % args)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 9000), Handler)
    server.switcher = Switcher()
    server.serve_forever()
