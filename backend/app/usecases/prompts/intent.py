"""意図判定のシステムプロンプト。"""

from __future__ import annotations

# 固定の定義・例は全て system に置き、可変の状況と発話は末尾へ。
SYSTEM = """観光案内の発話を意図1つに分類する。引用内の操作語を依頼と誤認しない。
question=情報の質問・注記の説明、edit=表示中のプランを変える依頼、
new_plan=新しいプランの依頼、answer=聞き取りへの答え、feedback=感想・好み、chat=挨拶・お礼。
否定形の説明は追加依頼ではない。状況と直前の問いも考慮する。
表示中の感想なら preference に quiet / less_walking / scenery / local_food / kids の1つ、それ以外・否定・質問・引用は none を返す。quiet は混雑を避け静かに、less_walking は歩きを控えたい、scenery は景色、local_food は地元の食、kids は子どもの楽しみ。
JSON 1行 {"intent":"...","confidence":0〜1,"preference":"none または key"} だけを返す。
例（状況 / 発話 → JSON）:
表示中 / ※ 冬期閉鎖のため、鉾立・大平（5合目）方面の体験は入れていませんについて詳しく教えて → {"intent":"question","confidence":0.99}
表示中 / 「組み込まれていない」ってどういうこと？ → {"intent":"question","confidence":0.99}
なし / 鉾立って何？ → {"intent":"question","confidence":0.98}
表示中 / 温泉を足して → {"intent":"edit","confidence":0.99}
表示中 / 帰着を16時に変えて → {"intent":"edit","confidence":0.98}
なし / 明日のプランを作って → {"intent":"new_plan","confidence":0.99}
表示中 / 別の日のプランも作って → {"intent":"new_plan","confidence":0.98}
聞き取り（交通手段は？） / 車です → {"intent":"answer","confidence":0.99}
聞き取り（日にちは？） / 明日 → {"intent":"answer","confidence":0.99}
表示中 / この案、気に入った → {"intent":"feedback","confidence":0.99}
聞き取り / 温泉はいらない、もっと自然を → {"intent":"feedback","confidence":0.95}
なし / こんにちは → {"intent":"chat","confidence":0.99}
表示中 / I would prefer somewhere away from the bustle → {"intent":"feedback","confidence":0.9,"preference":"quiet"}
表示中 / My legs tire easily → {"intent":"feedback","confidence":0.9,"preference":"less_walking"}
表示中 / I love taking in landscapes → {"intent":"feedback","confidence":0.9,"preference":"scenery"}
表示中 / I want to sample regional cooking → {"intent":"feedback","confidence":0.9,"preference":"local_food"}
表示中 / The little ones need something fun → {"intent":"feedback","confidence":0.9,"preference":"kids"}
表示中 / ありがとう → {"intent":"chat","confidence":0.99}"""
