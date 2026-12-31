"""LangGraph によるエージェントループと SSE イベントへの変換。

外から使うのは `stream_chat_turn`（1ターンを流す入口）、LLM を組み立てる `build_llm`、エラー文 `ERROR_GENERIC`。
プラン編集の依頼かの判定 `edit_requested` は usecases/dialogue/edit_requested.py、問いを言う短い LLM `build_writer_llm` は
usecases/backends/llm_pool.py にある（どちらも intent_router・question_writer と共有するため、このパッケージの外に置く）。

モジュールは平らに並ぶ。ターンの時間順（文脈 → コードだけの経路 → グラフ → 整形）に 5 グループで並べる:

- 入口: entry（`stream_chat_turn` と、コードだけの経路の順序表 `ROUTE`）・context（段が共有する `TurnContext`）
- コードだけで返す経路: intent_stage（意図の判定）・edit_confirm_stages（プランを変えない確認・聞き返し）・plan_reference（「この温泉」を
  プランの体験として読む）・rule_answers（規則と定型の答え。履歴を読む前の段）・
  dialogue_replies（直前のやり取りへの返事・聞き取り・雑談。履歴を読んだあとの段）
- LangGraph のエージェントループ: agent_graph・model_choice・tool_node・graph_state・prompt_blocks・llm_factory
- グラフのイベントを SSE（token・tool_start・tool_end・plan）にする: agent_run（`AgentRun`）・answer_stream・
  tool_trace・sse_events（SSE の組み立て・定型文・エラーの分類）
- 流し終えた本文の整形: finalize（段の順序表 `FINAL_STAGES`）・answer_repair・recheck・recheck_lookup（裏取りの語・行・意味検索）・caveat_notes・sources・unread_note（読み残しの一言）
- 補助: plan_narration（プランの説明文）

グラフ:

    (START) ─(場所の書かれていない質問)→ presearch ─→ agent
    agent ─(tool_calls あり)→ budget_check ─(予算内)→ tools ─→ agent
      │                            └──(枯渇)→ force_answer ─→ agent（ツール無しで回答）
      └─(tool_calls なし)→ END

presearch（answers/facility_questions.py）: 「トイレはどこ？」のように場所の無い設備・きまりの問いは、候補の場所ごとの
検索をコードが1回の search_knowledge（queries を1本ずつ別に検索してまとめる）として先に実行し、
LLM はツール無しで1回だけ書く。結果が空なら従来どおり LLM に検索させる。

二重予算: 同一ターンのツール呼び出し **6回** または ツール結果の累積が設定 `turn_context_budget_chars`（既定 **9,500字**）。
どちらかが尽きたら force_answer で「ここまでの情報で回答」を強制する。
残量は各ツール結果に `budget_remaining` として併記する（tools.py）。

プラン: `plan_day` が走ったターンは、組んだプランを SSE `plan` で
`tool_end` より先に送り、続けて**コードが組んだ説明文**（planning/write/answer_text.py の `plan_answer_text`）を流す。
LLM にはプランの説明を書かせない（入れなかった理由の言い換えで誤った）。プランだけの
ターンは plan_day のあとに LLM を呼ばずに終える（グラフの tools → END）。
クライアントが `plan_state` を送ったときは、今のプランの要約をシステムプロンプトに足す。
発話がプランと一緒に個別の事実（駐車場・トイレ・料金など）を聞いているときだけ、plan_day の
あとに検索を1回だけ許し、LLM には**その事実の答えだけ**を書かせる。その段落は通常のターンと
同じ照合（check_turn_answer・repair_turn_answer）を通してから、コードの説明文のあとに流す。

通常のターン: 本文は従来どおり逐次流し、流し終えてから照合する（言い切り・範囲外の
推測・根拠の無い電話番号／人数／施設名／時期、このターンのツール結果に無い編・見出しの出典）。違反があれば決まった直し方（言い切りは必ず言い換えて
文を残す。根拠の無い記述の文だけ落とす）で直し、それで本文が空になったときだけ LLM の短い書き直し1回
（根拠のある数字・名前を残しているときだけ採る）を挟み、SSE `answer_replace` で差し替える。
"""

from app.usecases.chat_turn.entry import stream_chat_turn
from app.usecases.chat_turn.llm_factory import build_llm
from app.usecases.chat_turn.sse_events import ERROR_GENERIC

__all__ = ["ERROR_GENERIC", "build_llm", "stream_chat_turn"]
