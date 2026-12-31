"""既知の資料だけから出典の本文を返す。パスをファイル操作に使わない。"""

from fastapi import APIRouter, Query

from app.core.startup import get_knowledge_store
from app.routers._deps import CurrentUser
from app.routers._errors import ApiError, errors
from app.schemas.knowledge import KnowledgeSection
from app.usecases.knowledge_section import find_section

router = APIRouter(tags=["knowledge"], responses=errors(401, 503))


@router.get(
    "/knowledge/section",
    response_model=KnowledgeSection,
    responses=errors(404, 422),
    operation_id="get_knowledge_section",
    summary="出典の本文を取る",
)
async def section(
    user: CurrentUser, path: str = Query(max_length=300), heading: str = Query(max_length=500)
) -> KnowledgeSection:
    store = get_knowledge_store()
    source = find_section(store, path, heading)
    if source is None:
        raise ApiError(404, "出典が見つかりません", "source_not_found")
    return KnowledgeSection(path=source.doc, heading=" > ".join(source.heading_path), text=source.text)
