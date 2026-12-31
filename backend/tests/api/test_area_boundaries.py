from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.areas import router
from app.usecases.geo.area_boundaries import boundaries


def test_boundaries_content_and_cache():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    response = client.get("/areas/boundaries")
    content, etag = boundaries()
    assert response.content == content
    assert len(response.json()["features"]) == 8
    assert len(response.json()["sources"]) == 2
    assert response.headers["etag"] == etag
    assert response.headers["cache-control"] == "public, max-age=86400"
    assert client.get("/areas/boundaries", headers={"If-None-Match": etag}).status_code == 304
