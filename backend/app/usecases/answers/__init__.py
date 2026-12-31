"""質問への答えの部品。コードで作る答え・カード・注意書きと、LLM の文章の整え。ターンの流れは chat_turn/。

- answer_cards.py          答えの下の天気と体験のカード
- catalog_answers.py       資料にある体験・食事の候補の短い紹介
- consultation_answers.py  会話の状態と表示済みの根拠から答えられる質問
- facility_questions.py    場所の書かれていない設備・きまりの質問
- knowledge_terms.py       ナレッジの語の処理（問いの語・検索結果の語の被覆・grep の並べ替え・資料の節）
- rare_terms.py            珍しい語の取りこぼしの補い（検索結果へ、その語を含む節を足す）
- value_answer.py          価値の問いに自由文で答えられたときの解釈
- caveats.py               答えに添える安全上の注意
- forecast.py              気象庁の予報
- highlights.py            根拠つきの答えの強調
- answer_display.py        最終表示の整え
- thought.py               画面の「考えたこと」の要約
"""
