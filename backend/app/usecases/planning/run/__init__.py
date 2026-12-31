"""run: プランを組んで返す段と入口。planning の最上層。

  engine              plan(state, now, weather, action)（決定的な組み立て）と build_plan（天気を取る入口）
  run_plan_day        plan_day の本体。段の一覧は _run_plan_day の先頭
  stage_context・shown_plan_stages・plan_build_stages・plan_readers   段が共有する文脈と、段・依頼の判定
  pending_answers     聞き取り・価値の問いへの答えを読んで次の問いを返す
  plan_edit           表示中のプランへの直し（edit_plan ツール）の入口（run_plan_edit・run_edit）と段の並び
  edit_*              編集の段（読む・操作を適用・組む・返事・仕上げ）と、その共有の状態（edit_state）・文の部品（edit_texts）、
                      入らなかった理由と案（edit_spec_offers）、EditSpec の検査（edit_check）、確認だけの返事（edit_unchanged_replies）
  unread_probe       節が既存の読み取りに使われるかの調べ（読み残しの検出が使う）
  preference_feedback・shown_plan_replies   好みの言い直し、表示中のプランへの文脈つきの返答

import してよい先: planning の他のすべてのサブパッケージ、run の中。run を import する planning 内のモジュールは無い。
"""
