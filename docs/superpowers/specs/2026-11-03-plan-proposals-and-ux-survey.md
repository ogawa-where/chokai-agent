# プランを「案」として増やしていく設計と、UI/UX 技術のサーベイ（2026-11-03）

研究者の提案：「まず1つプランを出し、直すと置き換わる」のではなく、会話を通して 案1・案2… と増やし、
あとからでも 案1 を登録できるようにしたい（比べたいときがある）。見せ方は「#」でなくてよい。

## A. 現状（コードから）

- 会話ごとに「いまのプラン」が1つ。組み直すと画面上は置き換わり、`元に戻す`（undo）で1つ前に戻れる。
- ただし DB では **プランを書くたびに `plan_snapshots` に1行ずつ残っている**（`seq`、`trigger`、`undo_of`）。
  登録したプラン（`saved_plans`）も `snapshot_id` で特定の版を指している。
- つまり「案を増やす」はデータの作り直しではなく、**すでにある版を画面と会話に出す**仕事。

## B. 提案：案（proposal）を一級のものにする

### B-1. 何を「新しい案」とみなすか
- 体験の組み合わせが変わる組み直し（条件変更・「別の案」「他にない？」・体験の入れ替え）→ **新しい案**（案2、案3…）。
- 出発地・時刻だけの変更で体験が同じとき → **同じ案の改訂**（案2 のまま。変更の1行だけ付く）。
  （計画59 の「出発地を変えるだけなら体験は変えない」と同じ線引き。番号が増えすぎない）
- `元に戻す` は「案1 に戻す」に言い換える（undo の実体は同じ）。

### B-2. 見せ方（# は使わない）
- チャットの流れの中：案を出した返答のカードはそのまま残す（上書きしない）。カードの見出しに
  「案1」「案2 — 車なし・午後出発」のように**短い違いの一言**を付ける（`change_note` から作る）。
- プランのパネル（右／全画面）：最新の案を表示。見出しに `‹ 案1 ・ 案2 ›` の切り替え（Claude Artifacts の版の切り替えと同じ型）。
  どの案にも「このプランを登録」。
- 「比べる」：PC は2列（案1｜案2）、スマホは「何が違う」の要約行（＋表を縦に）。
  差分は体験の 追加／外した／入れ替え を色で示す（時間帯を行、案を列にした表。LLM Comparator / ChainForge の並列表と同じ発想）。
- 会話の文脈：AI には案の番号と各案の体験一覧を渡し、「案1に戻して」「案1と2の違いは？」「案1の午後だけ案2にして」が通るようにする。

### B-3. 研究上の意味
- 登録された案が「何番目の案か」「どの案と比べて選んだか」が記録に残る → 代替案の提示が選択に与えた影響を測れる。
- 比較群（ChatGPT）は案が流れてしまうので、ここは差が出やすい。

### B-4. 実装の見立て（3つの計画に分ける）
1. **計画80 案の履歴**：`GET /conversations/{id}/proposals`（snapshots を案にまとめる：seq・ラベル・体験一覧・change_note）、
   PlanPayload に `proposal_no`、チャットのカードを案ごとに固定、パネルに切り替え、どの案でも登録。
2. **計画81 比べる**：差分の計算（既存の `plan_day` の差分ロジックを流用）、PC 2列／スマホ要約行。
3. **計画82 会話で案を扱う**：AI の文脈に案を渡す、「案1に戻す」「案1と2の違い」の決定的な応答。

## C. UI/UX 技術のサーベイと、このアプリへの適用案

| # | 技術・知見 | 出どころ | このアプリでの適用 | 優先 |
|---|---|---|---|---|
| 1 | **版の切り替え・復元・差分表示**。Claude Artifacts は版セレクタで行き来、ChatGPT Canvas は矢印で版を移動し「Show changes」で差分、「Restore this version」で復元（Canvas 自体は 2026-05 に廃止され、応答内のブロックに統合）。Canva も「比べてから復元」 | [Claude Artifacts](https://www.descript.com/blog/article/artifacts-claude-ai)、[OpenAI Canvas help](https://help.openai.com/en/articles/9930697-what-is-the-canvas-feature-in-chatgpt-and-how-do-i-use-it)、[Zapier](https://zapier.com/blog/chatgpt-canvas/)、[Canva version history](https://www.canva.com/help/version-history/) | B-2 の案の切り替え＋「何が違う」。復元＝「案1に戻す」 | ◎ |
| 2 | **会話の分岐**。ChatGPT の branch（元の文脈を失わずに別の筋を試す）。研究では線形チャットを分岐木のキャンバスにする提案 | [scalevise](https://scalevise.com/resources/chatgpt-branch-conversations/)、[chatpaper 2026](https://chatpaper.com/paper/281863) | 木の UI は重い。**案を分岐の単位**にして「案1から直す」だけ許す（軽い分岐） | ○ |
| 3 | **設計空間の構造化探索**。Luminate（CHI'24）：次元を立てて多数の出力を体系的に見る。Sensecape／Graphologue（UIST'23）：階層・図で LLM 出力を探索 | [Luminate](https://dl.acm.org/doi/10.1145/3613904.3642400)、[Sensecape](https://hci.ucsd.edu/papers/sensecape.pdf)、[Graphologue](https://arxiv.org/abs/2305.11473) | 「別の案」を頼むとき**方向の次元**をチップで出す：「もっとゆったり」「体を動かす」「雨でも」「出費を抑えて」。案は次元に沿って増える | ○ |
| 4 | **チャット＋構造化操作のハイブリッド**が、チャットのみ・フォームのみより使いやすく認知負荷が低い（50人の比較実験） | [Personalized Itinerary Planning with LLM-Guided Interaction](https://www.eurekaselect.com/article/151238) | 条件チップ・行程カードの直接操作（外す／固定／別のに）は方向として正しい。今回の「薄いボタンをなくす」整理を続ける | ◎（継続） |
| 5 | **Generative UI／ツール結果のカード**。会話の中に文脈に合うカードやボタンを出す（NN/g、Vercel AI SDK のツール結果カード、Google の生成 UI 研究） | [NN/g GenUI](https://nngroup.com/articles/genui-buttons-and-checkboxes)、[Vercel rsc-genui](https://vercel.com/new/vizz8info/templates/next.js/rsc-genui)、[Google Research](https://research.google/blog/generative-ui-a-rich-custom-visual-interactive-user-experience-for-any-prompt/) | 質問の答えを**カード**で：天気（予報カード）、場所（地図＋営業・行き方）、施設（写真＋見ごろ）。文だけより読める | ◎ |
| 6 | **チャット・行程・地図の連動**（Mindtrip：左チャット・右行程、地図の上に乗せ、1クリックで行程に入れる） | [Afar](https://www.afar.com/magazine/we-tested-ai-travel-planning-apps-here-are-the-3-that-actually-worked)、[LOCALS Insider](https://localsinsider.com/apps/ai-travel-planners/) | 場所カードに「この案に入れる」。地図ピン↔カードの連動は済み | ○ |
| 7 | **並列比較の表**（LLM Comparator、ChainForge の Grouped List／Table） | [LLM Comparator](https://ai.google.dev/responsible/docs/evaluation/llm_comparator)、[ChainForge](https://dl.acm.org/doi/full/10.1145/3613904.3642016) | B-2 の「比べる」表（行＝時間帯、列＝案、差分を色で） | ○ |
| 8 | **段階的開示・飾りを減らす**（NN/g：会話の中の UI は必要なときだけ） | 同上 | 条件・入れなかった体験・質問モードの整理（今日実施）。次は要約カードと待ち表示 | ◎（継続） |
| 9 | **考えている過程の可視化**（Perplexity 型の手順表示。計画72 で実装済み） | — | 維持。案を増やすときは「案2 を作っています：車なしで…」と目的を1行で | ○ |
| 10 | **部分的に出していく（ストリーミング）**：行程の枠を先に出し、決まった順に埋める | Vercel AI SDK の streaming、Google 生成 UI | 行程の骨組み（午前／昼／午後）を先に出し、決まった体験から埋める。待ち時間の体感を縮める（vLLM の混雑対策にもなる） | △ |

### 採用のおすすめ（順に）
1. **案の履歴＋どの案でも登録**（B-4 の計画80）— 研究者の提案そのもの。データは既にある。
2. **「何が違う」＋比べる**（計画81）
3. **質問の答えをカードに**（天気・場所）— 比較群との差が出やすく、実装は中くらい
4. **別の案の方向チップ**（Luminate 型）
5. 場所カードから「この案に入れる」

見送り：分岐木の UI、生成 UI でページ丸ごと生成（遅い・不正確になりやすい。Google 自身が生成に1分以上かかると報告）。
