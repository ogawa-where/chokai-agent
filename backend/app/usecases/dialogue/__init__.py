"""発話の種類の判定と、聞き返し・返しの振り分け。

- intent_router.py      短い意図の判定（質問か編集か。失敗時は既存規則を保つ）
- question_intent.py    情報の質問と行程の依頼の境目
- plan_day_routing.py   質問待ち・プラン無しのとき plan_day へ回すかの判定
- edit_requested.py     発話がプランの編集の依頼かの判定
- small_talk_reply.py   相づち・お礼・感想の認識と返し方
- question_writer.py    聞き返しの問いの候補の選択と言い方の検証
- first_question_only.py  自由文の聞き取りは最初の 1 問だけ残す
- reply_guards.py       返事の整え（履歴との重複・繰り返しの除去）
"""
