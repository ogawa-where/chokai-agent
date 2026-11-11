# 計画33 柔軟な一日と、体験に絡むお昼 — 実装計画

- 作成日: 2026-10-26／基点 8ec6a29（develop）
- 目的（研究者）: 「現状昼ごはんの提示が適当なので、そこも午前と午後の中間地点あるいは午前の近く or 午後の近い位置から選べるようにして欲しいです。ご飯食べれるとはいえ食堂とかでなく、自然公園体験アクティビティに絡んだねむの丘のような場所をルートに組み込めるようにして欲しいです。また現状午前午後1つずつしか体験がないですが、ユーザーに合わせて柔軟に対応できるエージェントにしたいですね。」
- 判断の記録: `.superpowers/sdd/2026-10-26-33-flexible-day/progress.md`
- 変えないもの: 成立判定が先・嗜好は採点だけ（肝1）、体験価値と嗜好の学習（計画32）、寄り添う聞き取り（計画31）、静かな更新と時系列の記録（計画28）、下書きの条件（計画29）、英語に日本語を混ぜない（計画23）、絵文字・アイコンなし、AA、44px 以上、`plan()` は純粋（ネットワークなし）、固定プロンプト＋ツール 6,380/6,400 tokens を増やさない。

## 1. 何が変わるか

| いま | 計画33 |
| --- | --- |
| 午前・昼・午後の3枠。午前と午後に1件ずつ（D1 なら2件まで） | 出発〜終わり（17:00 と日の入りの早い方・終了時刻）の時間を、所要・移動・体力・同行者・関心・体験価値で埋める。短い散策を数件／1日の登山1本／のんびりなら少なく |
| 昼は「昼食・休憩（地域内で）」 | 体験に絡むお昼の場所（道の駅象潟「ねむの丘」・土田牧場など、データと出典のあるところ）を、午前と午後の中間（既定）・午前の近く・午後の近く・名指しの場所の近くから選ぶ。範囲に無ければ正直にそう言い、自由な昼の休憩を残す |
| 移動時間は含まない | 場所どうしの車の移動時間（OSRM の前計算 `travel_times.json`、無い組は直線距離から）を行程に入れ、カードの間に「車で約20分」 |
| 午前／昼／午後は枠 | 時刻から付ける見出し（午前＝昼より前に始まる、昼＝お昼、午後＝昼のあと） |

## 2. データ

### 2.1 お昼の場所 `chokai_knowledge/data/lunch_spots.json`（Task 1）

食べられて、かつ公園の体験の一部である場所だけ（展望・ビジターセンター・道の駅・牧場・山荘・郷土食の体験の場など）。ただの食堂・レストランは対象外。事実はリポジトリの知識（chokai_knowledge/*.md・data/*.json）から逐語で引用し、営業時間・メニューは引用に無ければ書かない（「要確認」）。

```json
{"schema_version": "1.0.0", "generated_at": "2026-10-26",
 "_comment": "...",
 "spots": [
  {"id": "LUNCH-0001",
   "name": {"ja": "道の駅象潟「ねむの丘」", "en": "Roadside Station Kisakata \"Nemu-no-Oka\""},
   "kind": "michinoeki|visitor_center|farm|lodge|onsen|food_experience",
   "site_id": "SITE-0047",
   "activity_ids": ["ACT-xxxx"],
   "experience": {"ja": "6階の展望室から九十九島と鳥海山を眺められます。", "en": "..."},
   "food": {"ja": "レストラン・フードコート（にかほっと）", "en": "..."},
   "food_status": "confirmed|check",
   "hours": [{"open": "09:00", "close": "18:00", "months": [4,5,...]}] ,
   "closed_rule": {"weekdays": [...], "nth": ..., "holiday_shift": true} ,
   "hours_status": "confirmed|check",
   "open_windows": [{"start": "04-28", "end": "10-31", "basis": "typical"}],
   "value_tags": {"view": 2, "local": 1},
   "evidence": [{"file": "chokai_knowledge/10_事業者ガイド受入体制.md", "quote": "<逐語>", "supports": "food|hours|closed|season|experience"}],
   "sources": [{"id": "N10-xxx", "url": "https://..."}]}
 ]}
```

- `hours`・`closed_rule`・`open_windows` は引用に時刻・休みが書かれているときだけ。無ければ `null` と `hours_status: "check"`（画面に「営業時間は要確認」）。
- `site_id` は `site_geo.json` の点。無い場所を足すときは site_geo.json の決まり（OSM・国土地理院の出典、confidence）に従う。足したら `scripts/build_travel_times.py` で移動時間を作り直す（統括）。
- 試験: 引用が知識の md に逐語であること、時刻があればその引用に時刻があること、site・activity の ID が実在すること。

### 2.2 移動時間 `chokai_knowledge/data/travel_times.json`（統括が作成済み）

`{"pairs": {"SITE-a": {"SITE-b": [分, km]}}}`（a<b の片側、行きと帰りの長い方、OSRM table の前計算）。`plan()` はこれだけを読む。無い組（新しい場所）は直線距離 km × 2.5 分＋5 分（全組の中央値 2.1 分/km、10 km 未満 2.5 分/km から）。表示は5分単位に切り上げ。車なしの人にも同じ時間を目安として使う（バス・タクシーの待ちは含まない、と注記）。

## 3. 一日の組み方（Task 2）

### 3.1 状態と操作

`PlanState.day: DayShape`（既定は空。古い保存状態はそのまま読める）

| 欄 | 型 | 意味 |
| --- | --- | --- |
| pace | `"slow"\|"normal"\|"full"\|None` | 本人が言ったペース。None は推定（下） |
| counts | `{"morning"\|"afternoon": int}` | 午前・午後の体験の数（本人の指定）。0〜4 |
| period_tags | `{"morning"\|"afternoon": InterestTag}` | 「午後は温泉だけ」＝その時間帯はこのタグの体験だけ |
| lunch_position | `"between"\|"morning"\|"afternoon"\|None` | お昼の位置。None は between |
| lunch_near | `str\|None` | 名指しの近く（site id） |
| lunch_spot | `str\|None` | 名指しのお昼の場所（LUNCH id） |

`PlanAction(kind="set_condition")` の key を足す: `pace`、`count_morning`・`count_afternoon`・`count_total`（整数か `"+1"`・`"-1"`。相対は表示中のプランの数から）、`period_tag`（`"afternoon:onsen"`。`"afternoon:"` で外す）、`lunch_position`、`lunch_spot`、`lunch_near`（体験 ID・場所 ID・お昼 ID のどれでもよく、場所 ID にする）。どれも変化の1行を返す（例「午前にもう1つ入れました」「お昼を午前の近くにしました」）。

ペースの推定（本人の指定が無いとき）: 選んだ価値に rest があり move が無い → slow／move があり rest が無い、または体力「しっかり」 → full／ほか normal。

| ペース | 体験の上限（昼を除く） | 体験の間のゆとり | 埋まっているべき時間（下限） |
| --- | --- | --- | --- |
| slow | 2 | 20分 | 60分 |
| normal | 3 | 10分 | 150分 |
| full | 4 | 0分 | 210分 |

（窓が4時間未満なら上限は2。下限は窓の長さの半分を超えない。値は［仮説］で、評価で見る。）

### 3.2 組み方

1. 判定（gates.evaluate）はいままでどおり先。置けない体験は入れない。嗜好は順位だけ。
2. 地域ごとに、使える体験を時刻の順に並べる探索（深さ＝体験の上限まで）。体験 i の開始＝前の終わり＋移動＋ゆとり（営業の開始が後なら待つ。待ちは60分まで）。所要＝`required_minutes`（dmax）。各体験は `time_check(act, ctx, 開始, 開始+所要)` を通ること。終わり ≤ ctx.end。
3. 昼: 窓が 12:00 前に始まり 13:30 以後に終わるなら、昼の60分を必ず入れる（開始 11:30〜13:30）。午前の最後から昼まで空くなら、その間は自由時間。区分3・4 の体験が 12:00〜13:00 をまたぐときは昼の行を作らず「行程の途中でお昼」（データに「昼食付」とあればそう言う）。
4. 点: Σ 体験の点 × 時間の重み（所要/120 を 0.5〜3 に切る）＋物語の点。順位: (埋まった時間が下限以上, 好みの種類, 好みの一致, 雨の日に屋内などで埋まる時間, 点, ID)。同じ体験・同じ場所は2回使わない（お昼の場所がプランの体験と同じ場所なのはよい）、同じ主タグは2件まで。固定（pinned）された体験は必ず入れ、「morning」なら昼より前、「afternoon」なら昼のあと、「lunch」は時刻を問わない。counts・period_tags は守る（無理なら近い組にして1文で言う）。
5. お昼の場所: 組んだ順のあと、前（午前の最後）と次（午後の最初）の体験の場所から選ぶ。費用＝ between: 前→場所＋場所→次−前→次／morning: 前→場所／afternoon: 場所→次／近く: 名指し→場所。足される時間が30分以内、その日に開いている（期間・休み・時刻が分かればその時刻に開いている。分からなければ「要確認」で可）、昼のあとの体験がまだ時刻の規則を通ることを確かめる。同点は選んだ価値のタグ、ID。無ければ「昼食・休憩（地域内で）」と「この近くに、体験と結びついたお昼の場所は見つかりませんでした」。
6. 組めた中で一番の組が検査（verify。判定とは別に書いた検査）を通ること。固定が原因で1つも組めなければ固定を外して組み直し、そう言う。それでも組めなければ `status: "no_plan"`（理由と入れなかった体験、日付・地域の候補）。**体験0件の ok は返さない。**

### 3.3 出力（Slot）

- `kind`: `activity`・`lunch`（お昼の場所）・`lunch_placeholder`（場所なしの昼）・`free`（60分以上の空き）
- `slot`: 時刻から付けた見出し（morning・lunch・afternoon）。`order_in_slot` は 1〜6
- `travel_minutes`: 前の行の場所からの車の移動（分、5分単位）。最初の行・空きは None。`travel_estimated`: 直線距離からの見積もりなら true
- `lunch: LunchInfo | None`（kind lunch／lunch_placeholder）: `spot_id, name, food, hours（「9:00〜18:00」）, checks（要確認の文）, experience, position, near_label, packed（行程の途中で）, options（between・morning・afternoon それぞれの場所の名前か None、selected）`
- 地図・ルート（routes.py）は開始時刻の順に、お昼の場所も点として通る

### 3.4 計画32 の残り

- (a) 体験の札は日付・予報の前に選ばれる。日付が決まって予報が分かり、選んだ体験が組めない（雨など）とき: 1文でそう言い（理由つき）、近い体験の札（価値のタグ・主タグ・地域が近い順に3枚＋おまかせ）を出す（status need_experience）。黙って外さない。
- (b) 2027-05-03 の「仁賀保高原のレンタサイクル」で体験0件の ok: 原因は verify の例年の期間の境目が 14 日（gates は TYPICAL_EDGE_DAYS=10。4aaf91a で gates だけ変えた）で、5/3（開始 4/21 から12日）を gates は通し verify は落とす → 固定した地域の組が全部落ちる → plan None のまま ok。verify は gates の定数を使い、§3.2-6 の戻り道を足す。

## 4. 会話（Task 4）

- 表示中のプランへの言葉はコードで操作にする（plan_day.apply_args の正規表現。固定プロンプトは増やさない）: 「午前にもう1つ入れたい」→ count_morning +1／「午後にもう1つ」→ count_afternoon +1／「もう1つ入れたい」→ count_total +1／「もっと少なくして、ゆっくり」→ pace slow・count_total −1／「午後は温泉だけでいい」→ period_tag afternoon:onsen・count_afternoon 1／「お昼は九十九島の近くで」→ lunch_near（地名・体験名の照合）／「お昼は牧場で」→ lunch_spot（種類・名前の照合）／「お昼は午前の近くで」→ lunch_position。英語も同じ。
- 「お昼はどのあたりがいいですか？」は、プランを出したあと、位置で選ばれる場所が2つ以上違うときだけ、会話で1回（Question kind lunch、選択肢＝位置と場所の名前）。
- 記録: events `lunch_chosen`（{position, spot_id, near, source: question|text|control}）、`activity_count`（ok のプランごと {total, morning, afternoon, pace, lunch_spot_id}）。書き出し（experiment_export）にも出す。

## 5. 画面（Task 3）

- 行程（PlanItinerary、計画21 のカードの見た目）: 左に時刻、見出し（午前・昼・午後）は slot から。カードの間に「車で約20分」（en: About 20 min by car、見積もりは「約」のまま）。自由時間の行。
- お昼のカード: 場所の名前、体験の1行、食べられるもの、営業時間か「営業時間は要確認」、「お昼の場所」の3択（午前の近く／中間／午後の近く。radiogroup、44px、選ぶと set_condition lunch_position）。場所なしは今の「昼食・休憩（地域内で）」と1文。
- `no_plan` の表示（理由・入れなかった体験・日付と地域のチップ）。
- 一覧・保存したプラン・地図・ルートが新しい行の種類で崩れないこと。英語に日本語を混ぜない。

## 6. タスク

| # | 内容 | 担当 | 依存 |
| --- | --- | --- | --- |
| 1 | お昼の場所のデータ（2.1）と検査 | Codex | なし |
| 2 | 移動・一日の組み方・お昼の選び方・検査・出力・計画32 の (a)(b)（3章） | Codex | なし（1 の形だけ） |
| 3 | 画面（5章） | Codex | 2 の形（この計画の 3.3） |
| 4 | 会話・問い・記録（4章）、台本の追加 | Codex | 2 |
| 5 | 全試験・実機（390×844）・台本・被覆率・画面の記録・21編 §21.35・CHANGELOG | 統括 | 1〜4 |

## 7. 評価

- 対話の台本（evalrun7.sh eval/dialogue_runner.py --runs 1）: 前回 86/89（月曜の2件は既知）。流れが正当に変わったところだけ期待を直し、どれかを記す。
- 被覆率（eval/stage2/value_coverage.py）: 前後の被覆率と失敗。体験0件の ok は0件。プランの体験の数の分布（ペース別）も出す。
- 実機（390×844）: (a) 景色＋のんびり・9:00〜日の入り・車 → 少ない体験と、間の体験に絡むお昼／(b) 体を動かす・長い登山 → 1日の登山、お昼は近くか行程の途中／(c) プランのあとで「午前にもう1つ入れたい」「お昼は九十九島の近くで」／(d) 雨の日に、選んだ札が組めない／(e) 英語。画面は docs/images/plan33/。
