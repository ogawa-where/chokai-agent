"""固定プロンプト＋ツール定義のトークン数（計画 2026-10-17-04 Global Constraints：≤ 6,400）。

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
        tools=bound_tool_specs(), tokenize=False, add_generation_prompt=True,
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
