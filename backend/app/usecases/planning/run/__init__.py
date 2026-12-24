"""run: プランを組んで返す段と入口。planning の最上層。

  engine              plan(state, now, weather, action)（決定的な組み立て）と build_plan（天気を取る入口）
  run_plan_day        plan_day の本体。段の一覧は _run_plan_day の先頭
  stage_context・shown_plan_stages・plan_build_stages・plan_readers   段が共有する文脈と、段・依頼の判定
  pending_answers     聞き取り・価値の問いへの答えを読んで次の問いを返す
  plan_edit・edit_check   表示中のプランへの直し（edit_plan ツール）の実行と検証
  preference_feedback・shown_plan_replies   好みの言い直し、表示中のプランへの文脈つきの返答

import してよい先: planning の他のすべてのサブパッケージ、run の中。run を import する planning 内のモジュールは無い。
"""
