# 見た目の刷新：自然・緑ベース「森と湧水」 設計（計画17）

日付: 2026-10-23。研究者の指示：「鳥海山なので、自然というイメージで緑ベースの、温かみのある洗練されたデザインに」。
今の配色は oc2026 から移植した Claude 風（クリーム地 `#faf9f5`＋コーラル `#cc785c`）で、公園らしさが無い。
この設計書は、今夜の `/goal` がそのまま実装に入れるように、色・字体・形・部品ごとの変更・テストの置き換え・確認まで決めてある。
方向は frontend-design skill の手順（題材 → トークン案 → 既定への自己点検 → 実装 → 自己批評）で決めた。記録は `.superpowers/design/plan-2026-10-23.md`。

## 1. 何のために

- 来場者（道の駅おおうち、スマホ 390px が主。パソコンもある）が、鳥海山の空気を感じながら落ち着いて相談できる画面にする。
- 研究のため **機能・文言・`data-testid`・API は変えない**。変えるのは見た目（トークン・部品のスタイル）だけ。

## 2. 題材と方向：「森と湧水」

鳥海山のブナ林・苔・湧水（丸池様・元滝）・白樺の幹の明るさ。**暖かい緑の地**に、**苔色のボタン**、差し色は**山吹**（紅葉・夕日。昼の枠と状態の点だけ）。
影を使わず、面の色の段差と細い罫で区別する。一点の見せ場は**行程の時間帯（午前・昼・午後）を示す縦の細い帯**（午前・午後は苔色、昼は山吹）。
空の画面には鳥海山の稜線を 1 本の線で（SVG、装飾はこれだけ）。

## 3. トークン（`frontend/src/styles/theme.css` の `:root` を置き換える。名前は既存のまま、値を変える）

| トークン | 値 | 役 | 対比（AA） |
| --- | --- | --- | --- |
| `--background` | `#EEF1E8` | 地（白樺の明るい緑白） | — |
| `--surface-soft` / `--secondary` / `--muted` | `#E1E7D9` | 帯・区切り・ユーザー発話の淡い面 | — |
| `--card` | `#FFFFFF` | コンテンツカード・入力欄 | — |
| `--surface-cream-strong` / `--accent` | `#D4DCCB` | 選択中の面・今の会話の強調 | — |
| `--user-bubble` | `#E1E7D9` | ユーザー発話 | — |
| `--foreground` / `--card-foreground` / `--popover-foreground` | `#22301F` | 文字（深い森の緑墨） | 12.2:1 on 地 |
| `--body-strong` | `#2C3B28` | 強い本文 | ≥ 10:1 |
| `--body` | `#3B4A37` | 本文 | ≥ 7:1 |
| `--muted-foreground` | `#4F5E4B` | 補助の文字（理由・日付） | 6.1:1 on 地、5.5:1 on surface-soft |
| `--muted-soft` | `#5A6957`（当初 #6C7A68 は AA を割るため変更） | さらに薄い補助 | ≥ 4.5:1 on 地 |
| `--primary` | `#3F6E46` | 苔色。ボタン・新しい相談・罫・リンク。**文字色にも使える** | 5.0:1 on 地、5.6:1 on card |
| `--primary-active` | `#2F5636` | 押下・リンクの濃色 | ≥ 7:1 |
| `--primary-disabled` | `#C9D4C4` | 無効 | — |
| `--primary-foreground` | `#F4F7EE` | ボタンの文字 | 6.2:1 on primary |
| `--accent-amber` | `#D99A2B` | 山吹：昼の枠の帯・状態の点・固定の印（**面と点だけ。文字には使わない**） | — |
| `--accent-amber-text` | `#8A5E12` | 山吹を文字で使うときだけ（昼の枠の「昼」） | 5.3:1 on 地 |
| `--accent-teal` | `#3F9C9A` | 湧水（地図の経路の補助色）。他では使わない | — |
| `--destructive` | `#A4482A` | 注意・エラー | 5.0:1 on 地 |
| `--destructive-foreground` | `#FFFFFF` | | |
| `--success` | `#3F6E46` | = primary | |
| `--warning` | `#D99A2B` | = amber | |
| `--border` | `#D4DCCB` | 罫 | |
| `--border-soft` | `#E1E7D9` | 薄い罫 | |
| `--input-background` | `#FFFFFF` | 入力欄 | |
| `--ring` | `#3F6E46` | フォーカス | |
| `--radius` | `8px` | カードの既定。チップは `6px`、入力欄は `10px`、ボタンは `8px` | |

濃色面（`--surface-dark` 系・`.dark`・`dark.css`）はダークトグル未配線のままなので、値だけ森の夜に合わせて置き換える：
`--surface-dark #15201A`、`--surface-dark-elevated #1F2C23`、`--surface-dark-soft #1A251E`、`--on-dark #EEF1E8`、`--on-dark-soft #A7B3A2`。
`dark.contrast.test.ts` が見る「暗い地の上のボタン」の対比は保つ。

地図（`PlanMap.tsx`）：経路の色 `#1f5fbf` → `--primary`（`#3F6E46`）、文字 `#3d3d3a` → `--body`。マーカーは苔色、固定は山吹。

## 4. 字体（`frontend/src/styles/fonts.css`・`theme.css`）

- 本文・ラベル・チップ・入力：**BIZ UDPGothic**（Google Fonts、400/700）。屋外・年配の来場者でも読みやすい UD フォント。英語もこの書体で揃える
  （`--font-sans: "BIZ UDPGothic", "Noto Sans JP", -apple-system, …`）。Inter・Noto Sans JP の読み込みはやめる。
- 見出し（アプリ名・プランの日付の見出し・登録したプランの題名）：**Noto Serif JP**（500/600。すでに読み込んでいる）。
  Cormorant Garamond の読み込みはやめる（`--font-serif: "Noto Serif JP", "Hiragino Mincho ProN", serif`）。
- 字の大きさは今のまま（本文 16px）。行間は本文 1.65、カードの中 1.5。見出しは太さでなく書体の違いで示す。

## 5. 部品ごとの変更（`frontend/src/app/components/*`、`frontend/src/styles/plan.css`・`index.css`）

| 部品 | 変える点 |
| --- | --- |
| ヘッダ | 地と同じ色、下に `--border` の 1px。アプリ名は Noto Serif JP。「プランを見る」は白地＋苔色の文字と罫（塗りつぶさない） |
| ユーザー発話 | `--user-bubble` の淡い面、角丸 10px（右下だけ 2px）。文字は `--foreground` |
| AI の答え | 枠なし、本文は `--body`。出典の行は `--muted-foreground` |
| プランの要約カード | 白地、**左に 3px の苔色の罫**、角丸 0 8px 8px 0。日付の見出しは Noto Serif JP。影なし |
| 行程のカード（`PlanItinerary`） | 各行の左に時間帯の細い帯（午前・午後 `--primary`、昼 `--accent-amber`）。番号・題名・理由の 1 行は今のまま。画像のサムネイルは角丸 6px |
| チップ（`.plan-chip`・条件チップ） | 白地、`--border` の罫、角丸 6px。押されたら `--surface-cream-strong`。「プランはそのままで質問する」は破線の罫＋苔色の文字 |
| 状態の 1 行（`chat-state`） | `--muted-foreground`、点は山吹 |
| 入力欄 | 白地、`--border`、角丸 10px。送信ボタンは苔色の塗り＋白文字（主要アクションはこれだけ塗る） |
| サイドバー・引き出し | 面 `--surface-soft`、右に `--border`。「＋ 新しい相談」は苔色の塗り。今の会話は白地＋左 3px の苔色の罫。「プランあり」は白地の小さな印 |
| 詳細シート・条件シート（`BottomSheet`） | 白地、上の角丸 12px、影なし（薄い罫） |
| 質問カード（`QuestionCard`）・インライン回答 | 白地のカード、選択肢は白地チップ、選ばれたら苔色の塗り |
| ボタン全般 | 主要＝苔色の塗り、次点＝白地＋苔色の文字と罫、取り消し＝文字だけ。角丸 8px |
| フォーカス | `--ring` 2px、必ず見える |
| 空の画面 | 鳥海山の稜線の SVG（1.2px、`--primary`）を入力欄の上に 1 本。文は今のまま |
| 動き | 思考中の表示だけ §9 の「ブナの木」に置き換える。ほかは引き出し・シートの開閉だけ今の動きを残す。`prefers-reduced-motion` を尊重 |

やらないこと：レイアウト・情報の並び・文言・`data-testid`・API・backend の変更。アイコンの追加。グラデーション・影・装飾の追加（§9 の木を除く）。

## 6. テストの置き換え（意図した変更。`frontend/test`）

- `theme.tokens.test.ts`：「移植元のトークンを据え置いている」「旧・和/緑パレットが残存しない」「Cormorant/Inter を読み込む」「Shippori を読み込まない」は
  この設計で**意図的に無効になる**。置き換える：(1) 新しいトークンの値を固定（表の値）、(2) **旧 Claude 風パレット**（`#faf9f5 #f5f0e8 #efe9de #e8e0d2 #cc785c #a9583e #e6dfd8 #ece9e3`）
  が `frontend/src` に残らない、(3) `fonts.css` が BIZ UDPGothic と Noto Serif JP を読み込み、Cormorant・Inter を読み込まない。
- `contrast.aa.test.ts`：「コーラル --primary は AA を満たさない」の回帰の記録は削除し、代わりに **`--primary` が地・card の上で AA（≥ 4.5）を満たす**、
  `--muted-foreground` が地・surface-soft の上で AA を満たす、`--accent-amber` を文字色に使っていない（`text-[var(--accent-amber)]` 等が 0 件）を固定。
- `dark.contrast.test.ts`：値の更新に合わせて期待値を直す（規則は同じ）。
- 既存の部品テスト（465 件以上）は文言・testid を変えないので通るはず。スナップショットがあれば更新。

## 7. 確認（実装の最後に）

- `npx vitest run`、`npx tsc --noEmit`、`npm run build`。
- Playwright（390×844・1280×800、日英）：チャット＋プラン＋引き出し＋詳細シート＋登録したプランの画面のスクリーンショットを撮り、
  (a) 旧パレットの色が画面に残っていない、(b) 文字の対比が AA、(c) 横スクロールなし、(d) 画像のサムネイルと帯がずれない、を目で確認して
  `.superpowers/sdd/<plan>/` に残す。
- 研究者の最終判断用に、同じ画面の before/after を 1 枚ずつ並べた画像を `docs/images/` に置く（任意）。

## 8. 私の判断（研究者が直せるように）

- 本文を BIZ UDPGothic にした：UD フォントで屋外・高齢の来場者に強い。Noto Sans JP のままでもよい（その場合は `fonts.css` の読み込みを残す）。
- 苔色 `#3F6E46` は文字色にも使える濃さにした（コーラルは使えなかった）。もっと明るい緑が好みなら `#4C7A4F` だが、地の上で 4.4:1 で AA を割る。
- 山吹を「昼の枠」と「状態の点」「固定の印」の 3 か所に限定。広げると暖色が勝って落ち着きが失われる。
- 影を全廃。面の段差と罫だけで十分に区別できる。

## 9. 思考中の表示「ブナの木」（研究者が用意した引き継ぎ一式 `docs/handoff/chokai-forest/` を実装する）

研究者の指示（2026-10-23）：「全体 UI と、思考中のブナの木（Chokai_Forest_Handoff）の実装を完了させる」。引き継ぎの仕様は
`docs/handoff/chokai-forest/docs/beech-thinking-animation.md`（マスター仕様）・`state-mapping.md`（状態の対応）・`visual-qa-checklist.md`（確認項目）、
参考実装は `demo/chokai-forest.js`（依存なしの Canvas 2D）と `demo/index.html`。**引き継ぎの `prompts/` と `scripts/` は、この計画の
Codex 実装依頼の材料として読むだけで、そのまま実行しない**（実行場所・ファイル配置が本リポジトリと違う）。

**何を作るか**
- `frontend/src/app/components/BeechThinking.tsx`：160×100px（スマホは 128×80 に縮小）、背景透明、`aria-hidden`、Canvas 2D。
  公開インターフェース `status: "thinking" | "searching" | "organizing" | "generating" | "done"` と `reducedMotion` を props で受ける。
  物理（葉ごとの位置・速度・回転・寿命、重力・風・揺らぎ、突風での上昇）は `demo/chokai-forest.js` を TypeScript に移植する。
  状態が変わっても葉を一斉に消さず、風と発生頻度を補間する。非表示・アンマウントで requestAnimationFrame と監視を確実に解放。
  `prefers-reduced-motion` なら `assets/beech-static.svg` 相当の静止画を描く。色は §3 のトークンに合わせる
  （幹 `#756E5C`/`#A59B83`、樹冠 `#779276`/`#9AAE88` はそのまま使ってよい。飛ぶ葉は苔色と山吹 `#D99A2B`・`#B68B56` の少数）。
- `ChatScreen.tsx` の既存の思考中表示（`data-testid="chat-thinking"`、`ThinkingDots` ＋「考えています…」）を、木＋既存の文に置き換える。
  文は今までどおり `ToolTrace` の行（「ナレッジを検索中: …」「プランを組んでいます」）と「考えています…」が担い、**読み上げは既存の文だけ**。
  木はその左に並べる（本文に被らないようクリップ）。本文のトークンが届き始めたら木は `generating`、`done` で最後の 1 枚が着地して閉じる。
- 状態の対応（**取得できる事実だけ**。`lib/chat-stream.ts` の SSE イベント）：送信直後〜最初のイベントまで `thinking`、
  `tool_start` の `tool` が `search_knowledge`／`grep_knowledge` なら `searching`、`plan_day` なら `organizing`（プランを組む＝情報をまとめる。
  これは実際のツール名に基づく）、最初の `token` で `generating`、`done` で `done`。`error`・中断（止める）は非表示。
  前のターンのイベントが新しいターンに混ざらないよう `client_turn_id`（`message_id`）で区別。

**確認**
- 部品テスト（`frontend/test/beech.test.tsx`）：status の切り替えで葉を破棄しない（内部状態の件数が続く）、アンマウントで rAF が解放される（`cancelAnimationFrame` が呼ばれる）、
  reduced-motion で静止描画、`aria-hidden`。`chatscreen.test.tsx`：思考中に木が出て、`done` で閉じる、testid `chat-thinking` は不変。
- Playwright：30 秒以上表示してテレポート・硬いループが無い（動画でなくスクリーンショットを 3 枚）、本文に被らない、390px で横スクロールなし。
- 引き継ぎの `visual-qa-checklist.md` を実装の最後に一通り見る。
