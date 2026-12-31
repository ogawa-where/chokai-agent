"""会話・プラン・利用者の状態の保存と記録。/chat は turn_prep → snapshot_store、/plan は plan_action → snapshot_store の流れ。

- conversations.py        会話の取得・一覧・詳細・更新・論理削除、/chat の取消の予約表、会話まわりの例外
- turn_prep.py            /chat の 1 ターンの準備と、プラン・答えの保存
- plan_action.py          /plan：操作を適用して組み直し、snapshot・会話の行・返信を 1 トランザクションで保存
- snapshot_store.py       snapshot の読み書きと、前後の差から作る events
- state_merge.py          会話の状態の分割（嗜好と会話の項目）と合成
- user_preferences.py     嗜好の読み出しと、オンボーディングの関心の書き込み
- saved_plans.py          プランの登録・マイプラン
- visit_date.py           訪問日として受ける日付の範囲と、扱えない保存済みの日付の戻し方
- conversation_titles.py  応答の後に会話の短い題を付ける
- turn_record.py          1 ターンのストリームから保存する assistant の文と meta を積む
- event_log.py            events への書き込みの補助（失敗しても止めない）
- ui_events.py            画面操作の記録
- experiment_export.py    保存済みの行から実験用の表を作る
"""
