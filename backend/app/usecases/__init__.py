"""アプリケーションロジック（usecases層。Web フレームワークは知らない）。LangGraph ループとツール実装。

依存は routers → usecases → crud の向きだけ（routers は crud を直接 import しない。tests/test_layering.py）。
直下のモジュールの地図（どこに何があるか）：

会話・プランの保存（呼び出しの流れは /chat：turn_prep → chat_turn → snapshot_store、/plan：plan_action → snapshot_store）
- conversations.py  会話の取得・一覧・詳細・更新・論理削除、/chat の取消の予約表、会話まわりの例外（ConversationNotFound など）
- turn_prep.py      /chat の 1 ターンの準備（prepare_turn・履歴の整形）と、プラン・答えの保存（record_plan・record_answer）
- snapshot_store.py snapshot の読み書き（最新の payload・今の状態・元に戻す行き先）と save_snapshot（前後の差から events も作る）
- plan_action.py    /plan（apply_plan_action）：操作を適用して組み直し、snapshot・会話の行・返信を 1 トランザクションで保存
- saved_plans.py    プランの登録・マイプラン（二重登録は内容のハッシュ）
- proposals.py      提案の比較（画面の proposals.ts と同じ畳み方）
- conversation_titles.py  応答の後に会話の短い題を付ける
- reply_guards.py   通常の答えとプランの答えに共通の出力の整え（履歴との重複・繰り返しの除去）
- visit_date.py     訪問日として受ける日付の範囲と、扱えない保存済みの日付の戻し方
- state_merge.py    会話の状態の分割（嗜好と会話の項目）と合成
- user_preferences.py 嗜好（preferences 表）の読み出し・オンボーディングの関心の書き込み
- event_log.py・ui_events.py  events への記録（失敗しても止めない書き方・画面操作の記録）
- turn_record.py    1 ターンのストリームから保存する assistant の文と meta を積む
- experiment_export.py  保存済みの行から実験用の表を作る

利用者・運用
- accounts.py       登録・ログイン・セッション・ログイン試行の制限
- admin.py          管理画面の利用者一覧と役割変更
- llm_pool.py・llm_profile.py  vLLM の接続先・負荷・死活／モデル状態と切り替え
- chat_limit.py     利用者ごとの重複防止と生成枠の FIFO 待ち行列
- voice.py          音声入力の中継と利用制限

プランを組む（中身は planning/。入口は planning/run/run_plan_day.py）
- plan_edit_tool.py  edit_plan ツール（表示中のプランの操作を計画エンジンへ渡す）　- edit_requested.py  発話がプランの編集の依頼かの判定
- plan_day_routing.py  質問待ち・プラン無しのとき plan_day へ回すかの判定（聞き返しの答えの読み分け）　- first_question_only.py  自由文の聞き取りは最初の 1 問だけ
- question_writer.py  問いの候補の選択と言い方の検証　- thought.py  画面の「考えたこと」（meta.thought）の要約を記録の材料だけで作る
- route_legs.py     体験の地点から区間ごとの道順と移動時間（GET /route。OSRM）　- travel_estimate.py  移動時間の根拠の説明
- place_lookup.py・places.py  出発点・行き先の場所検索（route UI とチャットで共有）　- area_boundaries.py  区域境界の読み出し
- planning/         計画エンジン本体（日付・条件・体験の選択・組み立て・編集・出発点など）

チャットの答え（chat_turn/ がターンの流れ。ここは部品）
- chat_turn/        1 ターンのストリーム（LangGraph）　- tools.py  LLM に渡すツールの実装　- prompts/  プロンプト
- intent_router.py・question_intent.py・small_talk_reply.py（相づち・お礼の認識と返し）・lang.py  意図・言語の判定
- answer_check/・contact_check.py・highlights.py・answer_display.py  LLM の文章の照合・連絡先の照合・強調・表示の整え
- answer_cards.py・catalog_answers.py・consultation_answers.py・facility_questions.py（場所の書かれていない設備・きまりの問い）・value_answer.py  コードで作る答えとカード
- caveats.py・forecast.py  安全上の注意・気象庁予報

共通
- i18n.py（コードが作る文の辞書 ja/en）・text.py（文字列の小さな関数）・knowledge_section.py（出典の節の本文）

例外（core/errors.py の ChokaiError が基底。HTTP への対応は routers/_errors.py の表だけで決める）
- conversations: ConversationNotFound・SnapshotNotFound・TurnCancelled　- saved_plans: SavedPlanNotFound・DuplicateSavedPlan・NotSavable
- accounts: LoginFailure　- admin: RoleError　- llm_profile: ProfileConflict　- voice: VoiceError　- chat_limit: ChatBusy・ChatCapacity
- planning/preferences: ActionError（操作が不正。/plan は 400・422）　- chat_turn/graph_state: ToolFailure　- catalog: DataIntegrityError
"""
