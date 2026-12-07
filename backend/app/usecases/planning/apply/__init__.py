"""apply: 読んだ結果を状態（PlanState）へ当てる。

  preferences      action（チップ・条件の変更・固定・やり直し）を状態へ当てる。好みの観測と履歴
  stay・restore    滞在の長さの聞き取り、外した体験の戻し
  condition_phrases・intake_answer   条件の語句・聞き取りの自由な答えを読んで状態へ当てる
  args_context・apply_party・apply_args   LLM の引数を発話と照合して状態に当てる検査（§6.5 の段）

import してよい先: planning/core・planning/read、planning/apply の中。write・run は import しない。
"""
