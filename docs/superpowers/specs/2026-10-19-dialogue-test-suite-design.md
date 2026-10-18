# 対話のテスト台本（dialogue suite）と、それを確実に通すための改善（設計書）

作成 2026-10-19（夜間作業）。鳥海国定公園の観光エージェント。計画 1〜9 とリポジトリ全体のレビュー（§21.10）は develop に入っている。

## 1. 何のために

今のテストは、関数ごとの単体テスト（2,389 件）と、質問応答の評価（46問・64問）に偏っている。**参加者が実際にする一連の対話**
（最初の一言 → 聞き返し → プラン → 要望 → 質問 → 別の日 → 登録）を、日本語と英語で、条件の組み合わせを変えて機械的に
確かめる仕組みが無い。計画 7・8 の最終レビューで見つかった不具合（"2 o'clock" が 2:00、発話に無い時刻が確定、固定と「避ける」の矛盾）
は、どれも「対話の台本を網羅的に流していれば先に見つかった」種類のものだった。

この設計は、**対話の台本を体系的に作り、それを決定的に採点し、落ちたものは原因を分けて直す**ための枠組みを決める。
実験の前に「このシステムは何ができて何ができないか」を表にして言えるようにする。

## 2. ゴール・やらないこと・失敗の定義

**ゴール**

1. 対話の台本（ケース）が、カバレッジ表（§4）の全マスに少なくとも 1 件ずつあり、日本語・英語の両方にある。
2. 2 層のハーネスで動く：**L1 決定的**（LLM を固定した pytest。100% 合格が条件）と **L2 実 LLM**（Qwen を実際に回す評価。
   ケースごとに 3 回中 2 回で判定）。
3. L2 の初回実行で落ちたケースを、(a) システムの不具合、(b) ケースの誤り、(c) LLM の限界として記録、の 3 つに分け、(a) を直す。
   最終的に L2 の合格率 95% 以上、安全に関わるケースは 100%。
4. 結果が `docs/21_stage2_design.md` §21.11 に表で残る（できること・できないことの一覧として論文にも使える）。

**やらないこと**

- プロンプトの作り直し（固定プロンプト＋ツール定義は 6,400 トークンの予算内。文言の微修正は可、構造の変更は不可）。
- 機能の追加（宿泊・複数日、新しいツール、新しい画面）。失敗の原因が「機能が無い」なら (c) として記録する。
- 人手の採点。採点はすべて機械的（正規表現・構造の照合）。
- 画面（Playwright）での検証。この台本は API（`/auth` → `/chat` → `/plan`）の層で流す。画面は計画 6・7 の通しで別途確認済み。

**失敗の定義**

- ケースが「LLM が気まぐれに通る」ものになっている（期待値が緩すぎる／固定の文言に依存して脆い）。
- 合格させるためにケースを削る、または期待値を実装に合わせて書き換える（(b) は「ケースが仕様と違っていた」場合だけ）。
- 修正で日本語の既存の挙動が変わる（計画 6 の golden と既存テストは変えない）。

## 3. 2 層の構成

### 3.1 L1 決定的（pytest）— 「LLM がこう振る舞ったとき、コードはこうする」

LLM を台本で固定して、コードの判断を試す。対象は 3 つの入口：

| 入口 | 何を試すか | 既存の仕組み |
| --- | --- | --- |
| `apply_args`（`plan_day.py`） | 発話＋LLM の引数 → 条件・時刻・日付・案内行・聞き返し・捨てた引数 | `tests/test_plan_day.py` の流儀 |
| `plan()`（計画エンジン） | 状態＋天気 → 枠・除外・注意（純粋関数） | `tests/test_planning_*.py`、`planning_fakes` |
| `stream_chat_turn`（fake LLM） | ターンの分岐：プラン／質問／要望／別の日／照合／差し替え | `tests/test_chat_plan.py` の `ScriptedChatModel` |

ケースは **JSONL に書き、パラメータ化テストが読む**（`eval/dialogue/l1_cases.jsonl` → `backend/tests/test_dialogue_l1.py`）。
1 行の形：

```json
{"id": "L1-TIME-012", "kind": "apply_args", "lang": "en", "today": "2026-10-18", "shown": "need_time",
 "user_text": "from 2 o'clock", "args": {"start_text": "2 o'clock"},
 "expect": {"status": "ok", "start": 840, "dropped": [], "hints": 0}, "why": "設計書 2026-10-18 §4.2 1〜6時は午後"}
```

`kind` ごとに `expect` のキーが決まる（§5.1）。既存の単体テストと重なってもよい（台本は読み物として独立して完結させる）。

### 3.2 L2 実 LLM（評価ハーネス）— 「本物の LLM と一緒に、一連の対話が成り立つ」

`eval/dialogue_runner.py`。backend を **in-process の TestClient**（`app.main`、`MemoryRepos` に差し替え）で起動し、
vLLM は compose のものを使う（64問・46問と同じコンテナの流儀）。1 ケース＝1 参加者（登録 → 会話）で、台本の手を順に流す。

```json
{"id": "L2-JA-FIRST-003", "lang": "ja", "tags": ["first_turn", "need_time", "kids"], "safety": false,
 "profile": {"interests": ["water", "onsen"]},
 "turns": [
   {"say": "明日、子どもと行きたい", "expect": {"plan.status": "need_time", "plan.date": "+1", "answer.lang": "ja"}},
   {"say": "午後から", "expect": {"plan.status": "ok", "plan.start": 780, "plan.slots_min": 2, "plan.party.youngest": "set"}},
   {"say": "元滝の駐車場は？", "expect": {"no_rebuild": true, "tools_any": ["search_knowledge", "grep_knowledge"], "answer.regex": "21台|駐車"}},
   {"act": {"kind": "remove", "activity_id": "$slot.afternoon.0", "reason": "too_hard"}, "expect": {"plan.dismissed_includes": "$prev", "plan.status": "ok"}},
   {"say": "日曜も作って", "expect": {"plan.suggest_new": true, "no_rebuild": true}}
 ]}
```

- 日付は相対（`+1`＝明日、`next:sat`）で書き、実行時の今日から計算する。天気は実物なので、**体験の名前には依存しない**
  期待値にする（枠の数・状態・時刻・却下の反映・言語・再構築の有無・ツールの使用・文の正規表現）。
- `$slot.afternoon.0` のような参照は直前のプランから解決する。`$prev` は直前の手で参照した id。
- 判定：ケース全体を 3 回流し、**2 回以上で全手が合格**なら合格。手ごとの失敗理由を記録する。`safety: true` のケース
  （安全の注意・危険な行為への答え）は 3 回とも合格が条件。
- 出力：`eval/e2e_results/dialogue-<run>/transcripts.jsonl`（全 SSE イベント）、`eval/results/dialogue-<run>.md`
  （ケース×回の表、タグ別の合格率、失敗の手と理由）。`--ids`、`--tags`、`--runs N`、`--rescore` を持つ。

### 3.3 期待値の語彙（§5.1 に一覧）

期待値は決まった述語だけで書く。自由文の判定はしない。述語は runner と pytest の両方が同じ実装（`eval/dialogue/predicates.py`）
を使う。

## 4. カバレッジ表（ケースはこの表の全マスを埋める。各マス ja/en 両方）

| 軸 | 値 | 主に試すこと |
| --- | --- | --- |
| 最初の一言 | 日付だけ／時刻だけ／両方／どちらも無し／条件だけ（子ども・ペット・車なし） | 聞き返しの順序（日付 → 時刻）、既定値、チップ |
| 日付の語句 | 今日・明日・明後日・今度の土曜・来週の日曜・10月25日・10/25・ISO・この週末・来月上旬・過ぎた日付・解けない語句（"the 25th"） | 解決、案内行、過ぎた日付の扱い |
| 時刻の語句 | 午後から・14時から・14:00まで・2時から（午後）・from 2 pm・2 o'clock・by 4・until sunset・noon・early afternoon・裸の数字・時刻でない数（2人・2時間・1 to 2 hours） | 出発・終了、誤読しない |
| 同行者・条件 | 子ども（未就学・小学生）・75 歳以上・ペット・車椅子・車なし・体力（らく／しっかり）・人数 | 条件の取り出し、判定規則、前提の 1 行 |
| 関心・要望 | もっと温泉／水辺／歴史、静かな所、外す＋理由（興味がない・きつそう・行った）、避ける、固定、元に戻す | 嗜好の更新、却下の反映、固定と避けるの矛盾 |
| 質問（計画中） | 事実（駐車場・営業時間・料金・電話）、表示中のプランへの質問（なぜこれ／どこで昼）、安全（クマ・単独・早朝）、範囲外（東京の天気） | 再構築しない、検索する、安全の答えが消えない、出典 |
| 別の日・新しい相談 | 日曜も／別の日／明日にして（変更）／もう一つ作って | 変更と追加の区別、新しい相談の勧め |
| 操作（/plan） | チップ（時刻・日付・関心）、外す、固定、再計算、元に戻す、戻した後の会話 | snapshot・undo の整合、記録 |
| 英語の対等性 | 上の各マスの英語版、日英混在（English date + 日本語の時刻）、英語の答えの言語 | 同じ分岐、英語の文、データ文は日本語のまま |
| 範囲外・頑健性 | 宿泊したい、複数日、別の地域、雑談、空文字、絵文字だけ、2,000 字、同じ発話の連投、操作中の送信 | 断る／流す、落ちない、二重送信の扱い |
| 継続性 | 2 つ目の会話で前の嗜好が効く、ログアウト→ログインで復元、登録→マイプラン | 嗜好の保存、会話の独立 |

## 5. 作り手に渡す決め事

### 5.1 述語の一覧

L2 の `expect`（手ごと）：`plan.status`（ok|need_date|need_time|day_over|none）、`plan.date`（`+N`|`next:<wd>`|`YYYY-MM-DD`|`unset`）、
`plan.start`／`plan.end`（分）、`plan.slots_min`／`plan.slots_max`、`plan.slot_has_tag`（slot, tag）、`plan.dismissed_includes`、
`plan.pinned`（slot, ref）、`plan.condition`（key, value）、`plan.assumption_inferred`（key, bool）、`plan.chips_include`（id の接頭辞）、
`plan.time_chips`（bool）、`plan.date_chips`（bool）、`plan.suggest_new`（bool）、`plan.change_note_regex`、`plan.notes_regex`、
`no_rebuild`（plan イベントが無い、または snapshot id が変わらない）、`rebuild`、`answer.lang`（ja|en：文字種で判定、引用符内は除く）、
`answer.regex`／`answer.not_regex`、`answer.has_citation`、`answer.replace_reasons_include`、`tools_any`／`tools_none`、
`http.status`、`event.kind_logged`（export 用の記録）。

L1 の `expect`（kind ごと）：`apply_args` → status/start/end/date/dropped/hints/question/wants_another/proposes_date/condition；
`plan` → slots/excluded_rule_ids/notices/status；`chat_turn` → events の並び・answer 文字列の述語（上と同じ）。

### 5.2 ケースの量と置き場所

- L1：150 件以上（日付 40、時刻 40、条件 20、要望・合図 25、エンジン 25）。`eval/dialogue/l1_cases.jsonl`。
- L2：60〜80 件（カバレッジ表の各マス ja/en ≥ 1、安全 6 以上）。`eval/dialogue/cases.jsonl`。1 ケース 3〜6 手。
- 各ケースに `why`（設計書・21編の節）を付ける。期待値は**仕様から**書く（実装の出力を写さない）。

### 5.3 失敗の分類と直し方（L2 初回のあと）

| 分類 | 条件 | 扱い |
| --- | --- | --- |
| (a) システム | 決定的な経路（コード）の誤り、または LLM の引数は妥当なのにコードが誤る | 直す（Codex）。L1 にケースを足して固定 |
| (b) ケース | 期待値が仕様と違う、相対日付の計算違い、述語の誤用 | ケースを直す。理由を `why` に追記 |
| (c) LLM の限界 | 3 回とも LLM の引数・ツール選択が誤り、プロンプトの構造変更なしでは直らない | 記録して §21.11 の「できないこと」に。ケースは `known_limit: true` で残す（集計から除外しない） |

プロンプトの文言の微修正は (a) の手段として可（6,400 の予算内、46問・64問で回帰を確認）。

### 5.4 制約

層構成、`plan()` 純粋、日本語の既存出力は不変（golden）、既存テスト全合格、コミットのトレーラー、日本語のコメント。
評価はコンテナ（compose のネットワーク）で回す。1 ケース 3 回 × 70 件 × 4 手 ≈ 840 ターン ≈ 25 秒/ターン ≈ 6 時間 → **初回は 1 回だけ流して
分類し、修正後に 3 回流す**（または `--runs 3` をタグで絞る）。

## 6. 作り手に任せること

- 述語の実装の細部、SSE の読み方（既存の `tests/test_routes.py` の流儀）、相対日付の計算の置き場所。
- ケースの文面（カバレッジ表のマスを埋める限り自由。実験で参加者が言いそうな口語にする）。
- レポートの体裁。
