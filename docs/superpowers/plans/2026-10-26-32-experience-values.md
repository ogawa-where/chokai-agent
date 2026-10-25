# 計画32 体験価値で学ぶ — 実装計画

- 作成日: 2026-10-26／基点 0124b3b（develop）
- 目的（研究者）: 「アンケートとずれの内容に実装を進めてください。また、嗜好学習の部分を今回の研究の肝2つにしっかり対応させたシステムにしてください。」
- 根拠: `docs/superpowers/specs/2026-10-25-experience-based-design.md`（6次元・聞き取り・タグ付け・テーマ・解説・評価・段取り §7）、`2026-10-25-survey-questionnaire.md`（v1。1-2 と 2-2a〜f は同じ6次元）
- 判断の記録: `.superpowers/sdd/2026-10-26-32-experience-values/progress.md`

## 研究の肝2つとシステムの対応

| 肝 | 今あるもの | この計画で足すもの |
| --- | --- | --- |
| 1. 自然公園のプロの案内・企画（根拠のある事実、季節・閉鎖・日没・車・同行者・体力の成立判定、安全、地元の事業者） | gates・assemble・verify・出典・確認先・注意 | 変えない。嗜好で成立判定を曲げない（判定は常に先、嗜好は採点だけ）。プランの返答と詳細に判定・注意・確認先が残ることを試験で固定 |
| 2. 体験ベースの提案（どう過ごしたいか・何を感じたいか） | 関心タグ8種（何を）、体験の札（計画30） | 体験価値6次元（どう過ごすか）を聞き・付け・学び・組み・語る。テーマの一文、各枠の「すること・気づくこと」、価値に触れる理由 |

## 体験価値（6次元、アンケート 1-2 と同じ言葉）

| id | 問いの選択肢（ja） | en | 短い呼び名（確認の文） |
| --- | --- | --- | --- |
| view | 景色を眺め、五感で味わう | Take in the scenery with all your senses | 景色／the scenery |
| learn | 知る・なるほどと思う | Learn something and see why | 知ること／learning |
| move | 体を動かす・やりきる | Get moving and see it through | 体を動かすこと／being active |
| rest | のんびり、ひと息つく | Slow down and catch your breath | のんびり／taking it easy |
| local | 土地の暮らし・信仰にふれる | Touch local life and faith | 土地の暮らし／local life |
| unique | ここでしかできないこと | Something you can only do here | ここだけの体験／only-here moments |

## データの形（全タスク共通の約束）

`chokai_knowledge/data/experience_tags.json`
```json
{"schema_version": "1.0.0", "status": "draft", "generated_at": "2026-10-26",
 "method": "rules + LLM draft (one activity at a time, evidence quotes required); human review pending",
 "dimensions": {"view": {"ja": "景色を眺め、五感で味わう", "en": "...", "short_ja": "景色", "short_en": "the scenery"}, ...},
 "activities": {
   "ACT-0106": {
     "values": {"view": 2, "learn": 1, "move": 0, "rest": 1, "local": 0, "unique": 2},
     "why": {"view": "<活動データか知識ベースからの逐語の引用>", "unique": "..."},
     "source": {"view": "rule|llm|rule+llm", ...},
     "lines": {"ja": "すること1文。気づくこと1文。", "en": "One sentence. One sentence."},
     "line_sources": ["summary", "notes", "NAR-0001#2", "08:1.4"],
     "reviewed_by": []
   }}}
```
- 値は 0/1/2、1件で 2 は最大2つ。0 以外の値には `why`（データ・知識ベースに実在する短い逐語の引用）が必須。根拠が無ければ 0
- `lines` は各枠の「すること・気づくこと」（2文まで）。数・地名・期間は引用元にあるものだけ。`plausible` のノードは「〜とされています」。英語に日本語の文字を入れない

`chokai_knowledge/data/narratives.json`（12編 6章から）
```json
{"narratives": {"NAR-0001": {"title": {"ja": "溶岩がつくった水の道", "en": "..."},
   "certainty_note": "...", "source": "12編 6.2",
   "phrases": {"ACT-xxxx": {"ja": "雪どけ水が湧く元滝", "en": "..."}}}}}
```
- `phrases` はテーマの一文（「水の道：雪どけ水が湧く元滝から、…へ」）に使う、ナラティブに属する体験ごとの短い句。12編の表と活動データにある語だけ

## 状態と API（backend ↔ frontend の約束）

- `ValueId = Literal["view","learn","move","rest","local","unique"]`
- `PlanState.values: dict[ValueId, Interest]`（関心と同じ mean/n/status/evidence。嗜好として preferences に保存：`PREFERENCE_KEYS` に足す）
- `PlanState.chosen_values: list[ValueId]`（この会話で本人が選んだ・言った価値。最大2。会話側）
- `HistoryEntry(kind="value", target=<id>, reason=<source>, change="v=+2 w=2 confirmed")`：観測ごと。events `value_observed {value, v, w, status, source, snapshot_id}` はこれから作る（options_shown と同じ仕組み）
- `PlanAction(kind="set_condition", key="values", value="view,rest")`（1〜2個、カンマ区切り）、`"omakase"` は「おまかせ」。`skip_question` の key に `"values"`
- `Question.kind="values"`, `key="values"`, `max_choices=2`。options は6つ（`value_id`、`label`、`answer`）＋おまかせ（`action` は値 omakase、`answer`「おまかせします」）。画面は複数選択の札＋「決定」、おまかせは押してすぐ送る。決定で送る吹き出しは画面が i18n で組む
- `PlanPayload.theme: {kind: "narrative"|"values", id: str|None, text: str} | None`
- `Slot.experience: str | None`（データの lines）、`Slot.value_tags: dict[ValueId,int] | None`（組んだ時点のタグ。記録用）
- `Reason.code` に `"value"`、`fits` に `{"key": "value:rest", "label": "のんびり"}`

## 学ぶもの（2軸）と信号

| 信号 | 関心タグ（今まで） | 体験価値（新） |
| --- | --- | --- |
| 価値の問いで選ぶ | — | 選んだ価値 v=+2 w=2 confirmed、`chosen_values` |
| 言葉（LLM の `values` 引数＋語の照合） | like/dislike | v=+2 w=1 confirmed（打ち消しは v=−1） |
| 体験の札を選ぶ（focus） | 主タグ +2 | タグ=2 の価値 v=+2 w=0.5 inferred |
| 固定する（pin） | — | タグ=2 の価値 v=+2 w=0.5 inferred |
| 登録する（保存） | — | プランの体験のタグ=2 の価値 v=+2 w=0.25 inferred |
| 外す（興味がない） | 主タグ −1 | タグ=2 の価値 v=−1 w=1 |
| 外す（きつい）・「らくに」「もっとゆっくり」 | 体力を1段下げる | rest +2 w=1、move −1 w=1 |
| 「しっかり歩きたい」・「もっと体を動かす」 | 体力 hard | move +2 w=1、rest −1 w=1 |
| オンボーディングの関心 | +2 inferred | その関心が主タグの体験の過半で 2 の価値に v=+2 w=0.5 inferred（データから導く） |

採点: 価値の観測が1つでもあれば `0.40·(0.5·f_interest + 0.5·f_experience)`、無ければ今と同じ（golden は変わらない）。
`f_experience = clip(Σ_d m_d·tag_d/2 ÷ Σ_d |m_d|, 0, 1)`（m_d は価値の mean）。成立判定（gates）は採点の前で、嗜好では変えない。

## タスク

| # | 中身 | 担当 | 並行 |
| --- | --- | --- | --- |
| 1 | タグ付け（規則→LLM下書き）・lines・narratives.json・照合の検査・レビュー表・α の計算 | Codex（worktree wt32-data） | 2・3 と並行 |
| 2 | backend の土台：データの読み込み、状態・観測（2軸）、採点、events、保存・外す・固定・オンボーディングの信号 | Codex（develop） | 1・3 と並行 |
| 3 | 画面：価値の札（複数選択2つまで＋決定）、テーマの一文、枠の体験の1行、価値の理由、ja/en | Codex（worktree wt32-fe） | 1・2 と並行 |
| 4 | 会話の流れ：最初の問いを価値に、確認の1文、札を価値×関心×季節で、LLM の `values` 引数と語の照合（予算 6,400 内）、言葉の言い直しで学ぶ、書き出し（参加番号＝呼び名） | Codex（develop、1・2 の後） | 5 と並行 |
| 5 | 肝2の出力：テーマの一文（ナラティブ→価値）、枠の lines、価値に触れる理由、最初のプランの返答。肝1の判定・注意・確認先が残ることの試験 | Codex（worktree wt32-out、1・2 の後） | 4 と並行 |
| 6 | 評価：被覆率のオフライン評価（価値×季節、前後）、対話の runner が価値の問いに答える、抽出の例20件 | Codex | 4・5 の後 |
| 7 | 実機（390×844、4つの歩き）、対話の台本、21編 §21.34・17編・CHANGELOG | 統括 | 最後 |

各タスクの後に backend・frontend の全試験を流してコミット（置き換えた期待値を列挙）、こまめに push。
