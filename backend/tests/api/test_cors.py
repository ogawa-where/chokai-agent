"""CORS の許可メソッドが、実際のルートのメソッドを漏れなく含むことを確かめる（PATCH の入れ忘れを防ぐ）。"""

from __future__ import annotations

from fastapi.routing import APIRoute
from starlette.middleware.cors import CORSMiddleware

from app.main import create_app


def test_cors_allows_every_method_used_by_routes():
    app = create_app()
    cors = next(m for m in app.user_middleware if m.cls is CORSMiddleware)
    allowed = {m.upper() for m in cors.kwargs["allow_methods"]}
    used = {m for r in app.routes if isinstance(r, APIRoute) for m in r.methods}
    assert used - {"HEAD"} <= allowed, f"CORS で許可していないメソッド: {sorted(used - allowed)}"
