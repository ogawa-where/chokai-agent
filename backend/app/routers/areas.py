from fastapi import APIRouter, Request, Response

from app.usecases.area_boundaries import boundaries

router = APIRouter()


@router.get("/areas/boundaries")
def get_boundaries(request: Request) -> Response:
    content, etag = boundaries()
    headers = {"ETag": etag, "Cache-Control": "public, max-age=86400"}
    matches = request.headers.get("if-none-match", "").split(",")
    if any(tag.strip().removeprefix("W/") in (etag, "*") for tag in matches):
        return Response(status_code=304, headers=headers)
    return Response(content, media_type="application/geo+json", headers=headers)
