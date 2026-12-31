"""アプリケーションロジック（usecases層。Web フレームワークは知らない）。LangGraph ループとツール実装。

依存は routers → usecases → crud の向きだけ（routers は crud を直接 import しない。tests/architecture/test_layering.py）。
ここは役割ごとのサブパッケージに分かれている（各 `__init__.py` に、モジュールごとの案内がある）。

- chat_turn/    1 ターンの制御（LangGraph のループ・コードだけの経路・SSE への変換・流し終えた本文の整形）
- planning/     計画エンジン（core → read → apply → write → run の 5 層。入口は planning/run/run_plan_day.py）
- dialogue/     発話の種類の判定と、聞き返し・返しの振り分け
- answers/      質問への答えの部品（コードで作る答え・カード・注意書き）
- answer_check/ LLM の答えの根拠との照合（連絡先の照合を含む）
- prompts/      LLM に渡すプロンプト
- records/      会話・プラン・利用者の状態の保存と記録（/chat の準備、/plan の適用、snapshot）
- geo/          場所の検索・区域境界・移動の見積もり
- backends/     LLM・音声認識への接続と、同時実行の制御
- accounts/     アカウントと管理画面

直下に残る横断のモジュール：
- i18n.py（コードが作る文の辞書 ja/en）・text.py（文字列の小さな関数）・lang.py（答えの言語の判定）
- tools.py（LLM に渡すツールの実装）・plan_edit_tool.py（edit_plan ツール。表示中のプランの操作を計画エンジンへ渡す）
- proposals.py（提案の比較。画面の proposals.ts と同じ畳み方）・knowledge_section.py（出典の節の本文）

パッケージの依存の向き（上が下を使う）：
- accounts / backends は他の usecases を使わない（accounts は i18n だけ）
- dialogue → backends、answers → dialogue、records → backends・dialogue・answers、geo → records
- planning は dialogue・answers・geo の一部（意図の判定・注意書き・場所検索・移動時間）を呼び、それらも計画エンジンの
  部品（planning/core・read）を使う（計画エンジンの内部の向きは tests/architecture/test_layering.py の 5 層で検査する）

例外（core/errors.py の ChokaiError が基底。HTTP への対応は routers/_errors.py の表だけで決める）
- records/conversations: ConversationNotFound・SnapshotNotFound・TurnCancelled　- records/saved_plans: SavedPlanNotFound・DuplicateSavedPlan・NotSavable
- accounts/accounts: LoginFailure　- accounts/admin: RoleError　- backends/llm_profile: ProfileConflict　- backends/voice: VoiceError
- backends/chat_limit: ChatBusy・ChatCapacity
- planning/preferences: ActionError（操作が不正。/plan は 400・422）　- chat_turn/graph_state: ToolFailure　- catalog: DataIntegrityError
"""
