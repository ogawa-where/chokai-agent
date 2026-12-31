"""Docker・ネットワークを使わず切り替え手順と HTTP 入力を確認する。"""

import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("switcher", Path(__file__).with_name("switcher.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class FakeDocker:
    def __init__(self):
        self.running = {"detailed": True, "fast": False}
        self.calls = []
        self.fail_start = False

    def container(self, target, action="json"):
        self.calls.append((target, action))
        if action == "json":
            return None if target not in self.running else {"State": {"Running": self.running[target]}}
        if action == "start" and target == "fast" and self.fail_start:
            raise RuntimeError("起動失敗")
        self.running[target] = action == "start"


class FakeSocket:
    def settimeout(self, value):
        pass


class SwitcherTests(unittest.TestCase):
    def setUp(self):
        self.docker = FakeDocker()
        self.waits = []
        self.app = m.Switcher(self.docker, lambda *args: self.waits.append(args), timeout=1)

    def request(self, method, path, body=b"", extra=""):
        # ハンドラーの実際の解析をメモリ内の HTTP 要求で確認する。
        handler = m.Handler.__new__(m.Handler)
        handler.rfile = io.BytesIO(
            f"{method} {path} HTTP/1.0\r\nContent-Length: {len(body)}\r\n{extra}\r\n".encode() + body
        )
        handler.wfile = io.BytesIO()
        handler.connection = FakeSocket()
        handler.client_address = ("偽物", 0)
        handler.server = SimpleNamespace(switcher=self.app)
        handler.handle_one_request()
        head, data = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        return int(head.split()[1]), json.loads(data)

    def test_invalid_target(self):
        for target in ("other", [], None):
            code, _ = self.request("POST", "/switch", json.dumps({"target": target}).encode())
            self.assertEqual(code, 400)
        self.assertEqual(self.docker.calls, [])

    def test_busy(self):
        self.app.lock.acquire()
        try:
            self.assertEqual(self.request("POST", "/switch", b'{"target":"fast"}')[0], 409)
        finally:
            self.app.lock.release()
        self.assertEqual(self.docker.calls, [])

    def test_success_order(self):
        code, body = self.request("POST", "/switch", b'{"target":"fast"}')
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual([x for x in self.docker.calls if x[1] != "json"], [("detailed", "stop"), ("fast", "start")])
        self.assertEqual(self.waits, [("fast", 1)])
        self.assertEqual(self.app.status()["active"], "fast")
        self.assertFalse(self.app.status()["switching"])
        self.assertIsNotNone(self.app.status()["last_switched_at"])

    def test_timeout_rollback(self):
        def timeout(*args):
            raise TimeoutError("時間切れ")

        self.app.wait = timeout
        code, body = self.app.switch("fast")
        self.assertEqual(code, 504)
        self.assertEqual(body["rolled_back_to"], "detailed")
        self.assertEqual(
            [x for x in self.docker.calls if x[1] != "json"],
            [("detailed", "stop"), ("fast", "start"), ("fast", "stop"), ("detailed", "start")],
        )
        self.assertEqual(self.app.status()["active"], "detailed")
        self.assertEqual(self.app.status()["last_error"], "時間切れ")

    def test_start_failure(self):
        self.docker.fail_start = True
        code, body = self.app.switch("fast")
        self.assertEqual(code, 500)
        self.assertEqual(body["rolled_back_to"], "detailed")
        self.assertEqual(self.app.status()["active"], "detailed")

    def test_missing(self):
        del self.docker.running["fast"]
        code, body = self.app.switch("fast")
        self.assertEqual(code, 409)
        self.assertIn("docker compose --profile fast create vllm-fast", body["error"])
        self.assertEqual([x for x in self.docker.calls if x[1] != "json"], [])
        status = self.app.status()
        self.assertEqual(status["missing"], ["fast"])
        self.assertFalse(status["running"]["fast"])

    def test_both_running(self):
        self.docker.running["fast"] = True
        self.assertEqual(self.request("GET", "/status")[1]["active"], ["detailed", "fast"])

    def test_routes_and_body(self):
        for method, path, body, expected in [
            ("GET", "/absent", b"", 404),
            ("POST", "/status", b"", 405),
            ("GET", "/switch", b"", 405),
            ("PUT", "/switch", b"", 405),
            ("POST", "/switch", b"x" * 1025, 413),
            ("POST", "/switch", b"{", 400),
            ("POST", "/switch", b"[]", 400),
        ]:
            with self.subTest(method=method, path=path, expected=expected):
                self.assertEqual(self.request(method, path, body)[0], expected)

    def test_readiness_requires_health_and_models(self):
        responses = [(200, b""), (200, b'{"data":[]}'), (200, b""), (200, b'{"data":[{"id":"model"}]}')]
        paths = []

        class Connection:
            def __init__(self, *args, **kwargs):
                pass

            def request(self, method, path):
                paths.append(path)

            def getresponse(self):
                status, body = responses.pop(0)
                return SimpleNamespace(status=status, read=lambda: body)

            def close(self):
                pass

        with patch.object(m.http.client, "HTTPConnection", Connection), patch.object(m.time, "sleep"):
            m.wait_ready("fast", 1)
        self.assertEqual(paths, ["/health", "/v1/models", "/health", "/v1/models"])

    def test_docker_allowlist(self):
        for target, action in [("other", "json"), ("fast", "exec")]:
            with self.assertRaises(ValueError):
                m.Docker().container(target, action)


if __name__ == "__main__":
    unittest.main()
