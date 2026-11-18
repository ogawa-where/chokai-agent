"""各入口で共通の座標検証。"""
from typing import Annotated

from pydantic import BaseModel, Field


Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class LatLon(BaseModel):
    lat: Latitude
    lon: Longitude
