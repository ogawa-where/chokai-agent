"""応答の送信後に会話の短い題を付ける。失敗しても相談は止めない。"""

import json
import logging
import re
from datetime import date

import openai

from app.catalog.activity_store import get_planning_data
from app.core.errors import describe_failure
from app.usecases.backends.llm_pool import build_endpoint_model, endpoint_turn
from app.usecases.chat_turn.sse_events import looks_unreachable
from app.usecases.i18n import T, t
from app.usecases.prompts.title import TITLE_SYSTEM

logger = logging.getLogger(__name__)

# タイトル生成の LLM の待ち時間（秒）
TITLE_TIMEOUT_S = 20.0


def shorten_title(value: str, limit: int, lang: str) -> str:
    if len(value) <= limit:
        return value
    # 文節の切れ目で切り、単語の途中までは残さない
    if lang == "en":
        return value[: limit + 1].rsplit(" ", 1)[0] if " " in value[: limit + 1] else ""
    clauses = re.split(r"[、,。．.!！?？;；]", value)
    for clause in reversed(clauses):
        if clause.strip() and len(clause.strip()) <= limit:
            return clause.strip()
    boundaries = list(re.finditer(r"について|から|まで|では|には|[のをでにはへとが]", value[: limit + 1]))
    return value[: boundaries[-1].start()].strip() if boundaries else ""


def clean_title(value: str, lang: str) -> str:
    value = re.sub(r'[\r\n"「」『』“”]', "", value).strip(" '\t")
    value = value.rstrip("．。、.,!！?？:：;； \t")
    if (
        not value
        or "<" in value
        or "`" in value
        or len(value) > 160
        or re.search(r"こんにちは|教えてください|hello|title:|タイトル[：:]", value, re.I)
    ):
        return ""
    return shorten_title(value, 40 if lang == "en" else 20, lang).rstrip("．。、.,!！?？:：;； ")


JAPANESE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U0002fa1f]")


def plan_fallback_title(payload: dict, lang: str) -> str:
    area = payload.get("area") or {}
    slot = next((s for s in payload.get("slots", []) if s.get("kind") == "activity"), {})
    data = None
    if slot.get("activity_id") or area.get("id") or slot.get("site_id"):
        try:
            data = get_planning_data()
        except Exception:
            logger.exception("conversation title data unavailable")
    activity = data.activities.get(slot.get("activity_id")) if data else None
    site = data.sites.get(slot.get("site_id")) if data else None
    if lang == "en":
        area_name = area.get("name_en") or T.get("area." + (area.get("id") or ""), {}).get("en", "")
        names = [slot.get("title_en"), slot.get("name_en"), activity.title_en if activity else "", slot.get("title")]
        names = [n for n in names if n and not JAPANESE.search(n)]
        area_name = area_name or area.get("name", "")
        if JAPANESE.search(area_name):
            area_name = ""
    else:
        area_name = area.get("name") or (data.areas.get(area.get("id"), "") if data else "")
        names = [slot.get("title"), activity.title if activity else ""]
    area_name = re.split(r"[（(]", area_name)[0].strip()
    # 長い正式名は切らず、データにある短い名前へ順に戻す。
    for source in (slot, activity.raw if activity else {}):
        for key in ("short_title", "short_name"):
            value = source.get(key + "_en") if lang == "en" else source.get(key)
            value = value or source.get(key)
            if isinstance(value, dict):
                value = value.get(lang)
            if value and (lang != "en" or not JAPANESE.search(value)):
                names.append(value)
    if lang == "en" and site and site.name_en and not JAPANESE.search(site.name_en):
        names.append(f"Visit {site.name_en}")
    if lang != "en" and activity:
        names.append(activity.raw.get("subcategory"))
    suffix = ""
    if payload.get("date"):
        try:
            day = date.fromisoformat(payload["date"])
            suffix = f" ({day.month}/{day.day})" if lang == "en" else f"（{day.month}/{day.day}）"
        # 日付が読めなければ、日付の添えなしで題を付ける
        except (ValueError, TypeError):
            pass

    def compose(name):
        if not area_name:
            return name
        return f"{name} in {area_name}" if lang == "en" else f"{area_name}で{name}"

    generic = "Day trip" if lang == "en" else "日帰り"
    candidates = [compose(n) for n in names if n] + [compose(generic), generic]
    return next(title + suffix for title in candidates if len(title + suffix) <= (40 if lang == "en" else 20))


def fallback_title(first: str, payload: dict | None, lang: str) -> str:
    if payload:
        return plan_fallback_title(payload, lang)
    text = re.sub(
        r"^(?:あ[、, ]+|こんにちは[。、！!\s]*|こんばんは[。、！!\s]*|おはようございます[。、！!\s]*|Hello[,! .]*|Hi[,! .]*)+",
        "",
        first,
        flags=re.I,
    )
    text = re.sub(
        r"について教えて(?:ください)?|を教えて(?:ください)?|教えて(?:ください)?|お願いします|please",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(r"^(?:ありがとう(?:ございます)?|どうも)[。．、,!！\s]*$", "", text)
    if lang == "en" and JAPANESE.search(text):
        return "Day trip"
    return clean_title(text, lang) or t("conv.new_title", lang)


@endpoint_turn(settings_arg=3, conversation_arg=2)
async def retitle(repos, user, conversation_id: int, settings, *, force=False, dry_run=False):
    try:
        conv = await repos.get_conversation(conversation_id)
        if conv is None or conv.deleted_at is not None or conv.title_source == "manual":
            return None
        messages = await repos.list_messages(conv.id)
        first = next((m.content for m in messages if m.role == "user"), "")
        answer = next((m.content for m in messages if m.role == "assistant"), "")
        plans = [s for s in await repos.list_snapshots(conv.id) if s.payload.get("status") == "ok"]
        source = "plan" if plans else "answer"
        if not answer or (not force and (conv.title_source == source or conv.title_source == "plan")):
            return None
        payload = plans[0].payload if plans else None
        title = fallback_title(first, payload, user.lang)
        plan_context = None
        if payload:
            plan_context = {
                "date": payload.get("date"),
                "area": payload.get("area"),
                "theme": payload.get("theme"),
                "experiences": [
                    s.get("title", "")[:100] for s in payload.get("slots", []) if s.get("kind") == "activity"
                ][:8],
            }
        try:
            llm = build_title_llm(settings)
            result = await llm.ainvoke(
                [
                    ("system", TITLE_SYSTEM.format(language="English" if user.lang == "en" else "Japanese")),
                    (
                        "human",
                        json.dumps(
                            {"first": first[:1000], "answer": answer[:700], "plan": plan_context}, ensure_ascii=False
                        ),
                    ),
                ]
            )
            title = clean_title(str(result.content), user.lang) or title
        except Exception as exc:
            if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)):
                # 認証・権限・モデル名の誤りは設定の誤り：Traceback は要らないが、見落とさない水準（ERROR）で 1 行
                logger.error("conversation title generation failed (LLM の設定の誤り): %s", describe_failure(exc))
            elif looks_unreachable(exc) or isinstance(
                exc, (TimeoutError, openai.APIError)
            ):  # 想定内（LLM の不通・時間切れ・応答の失敗）は 1 行
                logger.warning("conversation title generation failed: %s", describe_failure(exc))
            else:
                logger.exception("conversation title generation failed")
        if not dry_run:
            expected = (
                ("temporary", "answer", "plan")
                if force
                else (("temporary", "answer") if source == "plan" else (conv.title_source,))
            )
            await repos.update_conversation(conv.id, title=title, title_source=source, expected_source=expected)
        return title
    except Exception:
        logger.exception("conversation retitle failed")
        return None


def build_title_llm(settings):

    return build_endpoint_model(
        settings,
        purpose="title",
        temperature=0.1,
        max_tokens=80,
        timeout=TITLE_TIMEOUT_S,
        max_retries=0,
        streaming=False,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
