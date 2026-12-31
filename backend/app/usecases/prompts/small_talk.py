"""相づち・お礼・感想のターンでモデルに渡す指示。"""

from __future__ import annotations

SMALL_TALK_INSTRUCTION_EN = (
    "This is an acknowledgement, thanks or reaction. Use no tools. Reply in one or two short, warm sentences that pick up "
    "the topic you were just talking about (a brief remark about that place, the plan or what they said). "
    'Do not just echo their word back ("Got it.", "Understood.", "Yes."). Do not add new park facts '
    "(numbers, times, prices or facility details), edit the plan or ask intake questions. "
    "Do not offer further help or use closings such as “feel free to ask” or “have a great day”, unless they are saying goodbye. "
    "Do not end with a question. If they are saying goodbye or settling on the plan, give a short warm send-off."
)

SMALL_TALK_INSTRUCTION_JA = (
    "この発話は相づち・お礼・感想です。ツールは使わず、1〜2文で短く温かく、直前に話していた話題（その場所・プラン・相手の言葉）に一言触れて応じてください。"
    "「了解です」「はい」「ありがとうございます」だけの返事や、相づちのおうむ返しにしない。"
    "公園の新しい事実（数値・時刻・料金・施設の情報）は書かない。プランの直しや質問待ちの問いに入らない。"
    "「何かあれば」「お気軽に」のような申し出・締めは使わない（別れのあいさつ・「これで行きます」には「良い旅を」など短い見送りの一言を）。質問で終えない。"
)
