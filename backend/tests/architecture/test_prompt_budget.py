"""固定プロンプト＋ツール定義のトークン数。

vLLM が受け取るものと同じに測る：build_graph と同じく ChatOpenAI.bind_tools(TOOLS) で作った
ツールの定義（bind の kwargs["tools"]）と SYSTEM_PROMPT を、実モデルのトークナイザーの
chat template に通す。トークナイザーがローカルのキャッシュに無いときだけ skip する。
"""

from __future__ import annotations

import pytest

from app.core.settings import get_settings
from app.usecases.chat_turn import build_llm
from app.usecases.prompts.system import SYSTEM_PROMPT
from app.usecases.tools import TOOLS

PROMPT_TOKEN_BUDGET = 6400
USER_MARK = "@@USER@@"


def bound_tool_specs() -> list[dict]:
    """build_graph が bind するツールの定義（vLLM へ送る tools と同じ）。"""
    return build_llm(get_settings()).bind_tools(TOOLS).kwargs["tools"]


def measure_prompt_tokens() -> int:
    transformers = pytest.importorskip("transformers")
    settings = get_settings()
    try:
        tok = transformers.AutoTokenizer.from_pretrained(settings.vllm_model, local_files_only=True)
    except OSError as e:  # キャッシュに無い
        pytest.skip(f"tokenizer not cached: {e}")
    # Qwen の chat template は利用者の発話が無いと描画しない。発話の手前（system＋tools）までを数える
    text = tok.apply_chat_template(
        [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": USER_MARK}],
        tools=bound_tool_specs(),
        tokenize=False,
        add_generation_prompt=True,
    )
    prefix = text[: text.index(USER_MARK)]
    prefix = prefix[: prefix.rindex("<|im_start|>")]
    return len(tok(prefix, add_special_tokens=False)["input_ids"])


def test_bound_tools_include_plan_day_time_args():
    spec = next(t for t in bound_tool_specs() if t["function"]["name"] == "plan_day")
    props = spec["function"]["parameters"]["properties"]
    assert props["start_text"]["type"] == "string"
    assert props["end_text"]["type"] == "string"


def test_prompt_and_tools_within_budget():
    n = measure_prompt_tokens()
    print(f"\nprompt+tools tokens: {n} (budget {PROMPT_TOKEN_BUDGET})")
    assert n <= PROMPT_TOKEN_BUDGET


# 表示中の固定枠は7,300以下、運用予算は7,400。最大量でも1,000以上残す。
PLAN_PROMPT_TOKEN_BUDGET = 7400
MODEL_CONTEXT_LIMIT = 16384
MODEL_CONTEXT_MARGIN = 1000
_JAPANESE = "鳥海山の自然を楽しみながら、ゆっくり温泉や滝を巡りたいです。"


def _tokenizer():
    transformers = pytest.importorskip("transformers")
    try:
        return transformers.AutoTokenizer.from_pretrained(get_settings().vllm_model, local_files_only=True)
    except OSError as exc:
        pytest.skip(f"tokenizer not cached: {exc}")


def _japanese_chars(size):
    return (_JAPANESE * (size // len(_JAPANESE) + 1))[:size]


def _plan_fixed_tokens(tok):
    from app.usecases.plan_edit_tool import edit_plan

    # エンジンの日本語ブロック上限。行程4件・昼食・候補を含めても最大700字。
    block = _japanese_chars(700)
    text = tok.apply_chat_template(
        [{"role": "system", "content": SYSTEM_PROMPT + "\n\n" + block}, {"role": "user", "content": USER_MARK}],
        tools=build_llm(get_settings()).bind_tools([*TOOLS, edit_plan]).kwargs["tools"],
        tokenize=False,
        add_generation_prompt=True,
    )
    prefix = text[: text.index(USER_MARK)]
    prefix = prefix[: prefix.rindex("<|im_start|>")]
    return len(tok(prefix, add_special_tokens=False)["input_ids"])


def test_plan_shown_prompt_budget():
    n = _plan_fixed_tokens(_tokenizer())
    print(f"\nplan-shown fixed: {n} (budget {PLAN_PROMPT_TOKEN_BUDGET})")
    assert n <= 7300
    assert n <= PLAN_PROMPT_TOKEN_BUDGET


def test_worst_case_total_budget():
    from app.schemas.chat import ChatMessage
    from app.usecases.records.turn_prep import HISTORY_MAX_CHARS, trim_history

    tok = _tokenizer()
    settings = get_settings()

    def tokens(text):
        return len(tok(text, add_special_tokens=False)["input_ids"])

    history = trim_history([ChatMessage(role="user", content=_japanese_chars(HISTORY_MAX_CHARS))])
    history_chars = sum(len(m.content) for m in history)
    # stream_chat_turn が実際に設定する検索予算。履歴最大時は3,500字。
    search_budget = min(
        settings.tool_result_max_chars,
        settings.turn_budget_chars,
        max(2000, settings.turn_budget_chars - history_chars),
    )
    parts = dict(
        fixed=_plan_fixed_tokens(tok),
        history=sum(tokens(m.content) for m in history),
        plan_summary=tokens(_japanese_chars(1500)),
        search=tokens(_japanese_chars(search_budget)),
        output=settings.llm_max_tokens,
    )
    # 追加の会話境界・ツール呼び出しJSONにも枠を確保する。
    parts["message_overhead"] = 100
    total = sum(parts.values())
    print(
        f"\nworst-case parts: {parts}; total={total}; limit={MODEL_CONTEXT_LIMIT - MODEL_CONTEXT_MARGIN}; margin={MODEL_CONTEXT_LIMIT - total}; search_chars={search_budget}"
    )
    assert total <= MODEL_CONTEXT_LIMIT - MODEL_CONTEXT_MARGIN
