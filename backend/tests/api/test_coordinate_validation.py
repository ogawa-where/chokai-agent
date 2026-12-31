import pytest
from pydantic import ValidationError

from app.schemas import chat, plan, route


@pytest.mark.parametrize("model", [chat.LatLon, plan.LatLon, route.LatLon])
@pytest.mark.parametrize(
    "lat,lon", [(91, 0), (-91, 0), (0, 181), (0, -181), (float("nan"), 0), (0, float("inf")), (float("-inf"), 0)]
)
def test_invalid_coordinates(model, lat, lon):
    with pytest.raises(ValidationError):
        model(lat=lat, lon=lon)


@pytest.mark.parametrize("model", [chat.LatLon, plan.LatLon, route.LatLon])
@pytest.mark.parametrize("lat,lon", [(-90, -180), (90, 180), (39.2, 140.1)])
def test_valid_coordinates(model, lat, lon):
    point = model(lat=lat, lon=lon)
    assert (point.lat, point.lon) == (lat, lon)


@pytest.mark.parametrize(
    "model,payload",
    [
        (chat.ChatRequest, {"message": "天気", "here": {"lat": 91, "lon": 0}}),
        (plan.PlanRequest, {"conversation_id": 1, "here": {"lat": 91, "lon": 0}}),
        (route.RouteRequest, {"conversation_id": 1, "snapshot_id": 1, "origin": {"lat": 91, "lon": 0}}),
        (route.RouteRequest, {"conversation_id": 1, "snapshot_id": 1, "destination": {"lat": 91, "lon": 0}}),
    ],
)
def test_request_coordinates(model, payload):
    with pytest.raises(ValidationError) as error:
        model.model_validate(payload)
    assert any(item["loc"][-1] == "lat" for item in error.value.errors())
