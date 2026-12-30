"""read: 発話を読む純粋な関数。状態を書き換えず、LLM も呼ばない。

  matching            体験名・地名の読み・正規化と、LLM の evidence と最新発話の照合
  area_mentions・condition_mentions・preference_mentions・value_mentions   地域・条件・関心・価値の語の拾い
  request_kind        発話の種類（質問・追加の相談・昼の依頼・短い返事）
  day_shape・date_proposals   一日の形（件数・昼・ペース）、日付・時刻の提案と期間のチップ
  edit_parse          直しの依頼（EditSpec）と、直しの案への短い返事
  edit_request        LLM の編集操作の型（PlanEditOp）と、文から操作を取り出す関数
  edit_remove・edit_restore・edit_swap・edit_undo   外す・戻す・入れ替える・取り消すの依頼の読み
  kind_words・wish_kind・lunch_place   種類の語の規則、種類の語に当たる体験の探索、お昼の場所の指定
  party_roster        続柄の語と人数から総人数を決める
  unread              規則のどの読み取りにも使われなかった節（読み残し）の検出

import してよい先: planning/core、planning/read の中（循環なし）。apply・write・run は import しない。
"""
