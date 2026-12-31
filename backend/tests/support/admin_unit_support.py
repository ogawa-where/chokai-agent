"""test_admin_unit.py と、それを読む試験が共有する部品。"""

import asyncio

import httpx


class FakeSwitcher:
    def __init__(self, *, fail=False):
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.fail = fail
        self.timeouts = []

    def client(self, timeout):
        self.timeouts.append(timeout)
        owner = self

        class Client:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def post(self, url, json):
                assert url == "http://fake/switch" and json == {"target": "fast"}
                owner.entered.set()
                await owner.release.wait()
                return httpx.Response(
                    500 if owner.fail else 200, json={"ok": not owner.fail}, request=httpx.Request("POST", url)
                )

            async def get(self, url):
                return httpx.Response(
                    200, json={"active": "detailed" if owner.fail else "fast"}, request=httpx.Request("GET", url)
                )

        return Client()
