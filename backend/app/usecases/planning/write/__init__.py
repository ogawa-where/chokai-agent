"""write: 状態から文章・カード・問いを作る。

  render              プランの枠・理由・チップ・前提・天気・除外の説明
  answer_text・plan_summary・change_notes   答えの文（コードが書く）・LLM に返す要約・変化の 1 行
  intake_cards・experience・situational・directions・voi   聞き取りの文と問い、体験のカード、状況の問い、方向の問い
  condition_text・previous_plan・why_plan   条件のシートの文、前回の提案の再利用、「なぜこの行程か」

import してよい先: planning/core・read・apply、planning/write の中。run は import しない。
"""
