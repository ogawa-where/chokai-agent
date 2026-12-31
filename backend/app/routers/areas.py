from fastapi import APIRouter, Request, Response

from app.usecases.geo.area_boundaries import boundaries

router = APIRouter(tags=["areas"])


@router.get("/areas/boundaries", operation_id="get_area_boundaries", summary="地域の境界（GeoJSON）を取る")
def get_boundaries(request: Request) -> Response:
    content, etag = boundaries()
    headers = {"ETag": etag, "Cache-Control": "public, max-age=86400"}
    matches = request.headers.get("if-none-match", "").split(",")
    if any(tag.strip().removeprefix("W/") in (etag, "*") for tag in matches):
        return Response(status_code=304, headers=headers)
    return Response(content, media_type="application/geo+json", headers=headers)
