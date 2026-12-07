"""LangGraph によるエージェントループと SSE イベントへの変換（usecases層 / 03編 §3・04編 §2.2）。

外から使うのは `stream_chat_turn`（1ターンを流す入口）と、LLM を組み立てる `build_llm`・`build_writer_llm`、
プラン編集の依頼かを判定する `edit_requested`、エラー文 `ERROR_GENERIC`。中身は役割ごとのモジュールに分かれる:

- entry: 入口 `stream_chat_turn` とルーティングの順序
- intent・shortcuts・followups: LLM を呼ばずにコードだけで返す経路（意図の判定・定型の答え・聞き取り・雑談）
- agent_graph・model_choice・tool_node・graph_state: LangGraph のエージェントループ（presearch・agent・tools）
- agent_run・answer_stream・tool_trace・events: グラフのイベントを SSE（token・tool_start・tool_end・plan）にする
- finalize・answer_repair・recheck・caveat_notes・sources: 流し終えた本文の照合・裏取り・整形と done
- plan_narration・prompt_blocks・edit_cues・models・constants・errors・context: 補助

グラフ:

    (START) ─(場所の書かれていない質問)→ presearch ─→ agent
    agent ─(tool_calls あり)→ budget_check ─(予算内)→ tools ─→ agent
      │                            └──(枯渇)→ force_answer ─→ agent（ツール無しで回答）
      └─(tool_calls なし)→ END

presearch（placeless.py）: 「トイレはどこ？」のように場所の無い設備・きまりの問いは、候補の場所ごとの
検索をコードが1回の search_knowledge（queries を1本ずつ別に検索してまとめる）として先に実行し、
LLM はツール無しで1回だけ書く。結果が空なら従来どおり LLM に検索させる。

二重予算（03編 §3）: 同一ターンのツール呼び出し **6回** または ツール結果の累積 **12,000字**。
どちらかが尽きたら force_answer で「ここまでの情報で回答」を強制する。
残量は各ツール結果に `budget_remaining` として併記する（tools.py）。

プラン（21編 §7.1・§7.4）: `plan_day` が走ったターンは、組んだプランを SSE `plan` で
`tool_end` より先に送り、続けて**コードが組んだ説明文**（plan_day.plan_answer_text）を流す。
LLM にはプランの説明を書かせない（入れなかった理由の言い換えで誤った。17編 §3.5）。プランだけの
ターンは plan_day のあとに LLM を呼ばずに終える（グラフの tools → END）。
クライアントが `plan_state` を送ったときは、今のプランの要約をシステムプロンプトに足す。
発話がプランと一緒に個別の事実（駐車場・トイレ・料金など）を聞いているときだけ、plan_day の
あとに検索を1回だけ許し、LLM には**その事実の答えだけ**を書かせる。その段落は通常のターンと
同じ照合（check_turn_answer・repair_turn_answer）を通してから、コードの説明文のあとに流す（21編 §17）。

通常のターン（21編 §17）: 本文は従来どおり逐次流し、流し終えてから照合する（言い切り・範囲外の
推測・根拠の無い電話番号／人数／施設名／時期、このターンのツール結果に無い編・見出しの出典）。違反があれば決まった直し方（言い切りは必ず言い換えて
文を残す。根拠の無い記述の文だけ落とす）で直し、それで本文が空になったときだけ LLM の短い書き直し1回
（根拠のある数字・名前を残しているときだけ採る）を挟み、SSE `answer_replace` で差し替える。
"""
from app.usecases.chat_turn.constants import ERROR_GENERIC
from app.usecases.chat_turn.edit_cues import edit_requested
from app.usecases.chat_turn.entry import stream_chat_turn
from app.usecases.chat_turn.models import build_llm, build_writer_llm

__all__ = ["ERROR_GENERIC", "build_llm", "build_writer_llm", "edit_requested", "stream_chat_turn"]
