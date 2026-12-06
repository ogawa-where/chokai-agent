"""既知の資料だけから出典の本文を返す。パスをファイル操作に使わない。"""
import re

from fastapi import APIRouter, HTTPException, Query

from app.core.startup import get_knowledge_store
from app.routers._deps import CurrentUser
from app.schemas.knowledge import KnowledgeSection

router = APIRouter(tags=["knowledge"])


@router.get("/knowledge/section", response_model=KnowledgeSection)
async def section(user: CurrentUser, path: str = Query(max_length=300), heading: str = Query(max_length=500)):  # noqa: ANN201  # ルートの戻り値は注釈にしない（FastAPI が応答モデルとして扱い、OpenAPI と応答が変わる）
    store = get_knowledge_store()
    matches = []
    for chunk in store.chunks:
        title = chunk.doc.removesuffix(".md")
        label = re.sub(r"^(\d+)_(.*)$", r"\1編 \2", title)
        if path not in (chunk.doc, title, label):
            continue
        headings = chunk.heading_path
        if heading not in (" > ".join(headings), headings[-1] if headings else ""):
            continue
        matches.append(chunk)
    sections = {c.section_idx for c in matches}
    if len(sections) != 1:
        raise HTTPException(status_code=404, detail="出典が見つかりません")
    source = store.sections[next(iter(sections))]
    return KnowledgeSection(path=source.doc, heading=" > ".join(source.heading_path), text=source.text)
