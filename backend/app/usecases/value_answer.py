"""価値の問いに自由文で答えられたときの、絞った代替の解釈。"""

import asyncio
import json
import unicodedata

from langchain_core.messages import HumanMessage, SystemMessage

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import VALUE_IDS, ValueId

# 価値の回答を読み取る LLM の待ち時間（秒）
VALUES_ANSWER_TIMEOUT_S = 20

GLOSSES = {
    "ja": ("風景・音", "自然・歴史の理解", "歩く・漕ぐ達成感", "休息・気分転換", "地域文化", "珍しい体験"),
    "en": (
        "Sense landscapes, sounds and nature",
        "Understand nature, geology or history",
        "Be active and complete a walk or paddle",
        "Rest, unwind or refresh",
        "Encounter local culture, life or faith",
        "Rare experiences special to this place",
    ),
}


def values_answer_prompt(lang: str) -> str:
    lang = "en" if lang == "en" else "ja"
    labels = get_planning_data().value_labels
    question = (
        "What would you like your day to feel like? Choose up to two."
        if lang == "en"
        else "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"
    )
    options = "\n".join(f"{v}: {labels[v][lang]} — {gloss}" for v, gloss in zip(VALUE_IDS, GLOSSES[lang]))
    instruction = (
        "Classify the reply: choose 0–2 wanted values and explicitly unwanted values. Do not infer unstated wishes. "
        'Reply ONLY JSON {"like":[{"value":"id","evidence":"quote"}],"dislike":[]} with the same item format for dislikes. '
        "Every evidence must be a verbatim substring of the reply."
        if lang == "en"
        else "望む価値0〜2個と明示的に望まない価値を選ぶ。推測禁止。"
        'JSONのみ: {"like":[{"value":"id","evidence":"引用"}],"dislike":[]}。'
        "dislikeも同形式。evidenceは回答の逐語引用。"
    )
    return f"{question}\n{options}\n{instruction}"


async def classify_values_answer(llm, text: str, lang: str) -> tuple[list[ValueId], list[ValueId]] | None:
    try:
        model = llm.bind(temperature=0) if callable(getattr(llm, "bind", None)) else llm
        reply = await asyncio.wait_for(
            model.ainvoke(
                [
                    SystemMessage(content=values_answer_prompt(lang)),
                    HumanMessage(content=text),
                ]
            ),
            timeout=VALUES_ANSWER_TIMEOUT_S,
        )
        data = json.loads(reply.content)
        if not isinstance(data, dict) or any(not isinstance(data.get(k), list) for k in ("like", "dislike")):
            return None
        normalized = unicodedata.normalize("NFKC", text)

        def validated(key):
            result = []
            for item in data[key]:
                if not isinstance(item, dict):
                    continue
                value, evidence = item.get("value"), item.get("evidence")
                if (
                    value in VALUE_IDS
                    and isinstance(evidence, str)
                    and evidence.strip()
                    and unicodedata.normalize("NFKC", evidence) in normalized
                    and value not in result
                ):
                    result.append(value)
            return result

        likes, dislikes = validated("like"), validated("dislike")
        overlap = set(likes) & set(dislikes)
        return [v for v in likes if v not in overlap][:2], [v for v in dislikes if v not in overlap]
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - 解釈できなければ None で続ける
        return None
