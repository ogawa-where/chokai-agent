# 計画38 プランの画面・最後の間合い・見やすい地図（2026-10-28）

研究者：「スマホ画面にてプランを見る画面を押した時に、プランだけの画面になるとチャットに戻るのが大変なので修正してください。また、最後プランが出てくる時にテスターから出力が早かったと言われたのでその部分修正してください。また、無料の中でもっとGoogle Mapに近い地図が出せないですか？（地図の見た目が満足度にかなり影響しているのですが。）」
判断の記録は `.superpowers/sdd/2026-10-28-38-plan-view-map/progress.md`。基点 b9ba044（develop）。

## 何を変えるか

1. **スマホ（幅1079px以下）の「プランを見る」は下からのシート。**
   - 高さは画面の約88%（`88dvh`）。上に会話が薄く見える（暗い幕 `bg-black/30`）。幕を押すと閉じる。
   - シートの頭は常に見える（行程を下までスクロールしても動かない）：つまみ（掴んで下へ引くと閉じる）・題（日付と地域）・右上の「× 会話に戻る」（文字つき、44px 以上）。その下に 行程／地図 のタブ。
   - 閉じ方：「会話に戻る」、つまみ／頭を下へ 80px 以上引く（または速く払う）、幕を押す、Esc、ブラウザ・Android の戻る（開くときに `history.pushState({planSheet:1})`、戻るで閉じる。ボタン等で閉じたときは `history.back()` で積んだ分を消す）。
   - フォーカスはシートに閉じ込め、閉じたら「プランを見る」へ戻す（`preventScroll`）。会話のスクロール位置は開いた時のまま（計画28 の飛びなし）。
   - 開くときは下から 240ms で上がる（`prefers-reduced-motion` では動かさない）。
   - 幅1080px以上の右のパネルは変えない。マイプランの詳細（SavedPlansScreen）は変えない。
2. **最初のプランが出るときの間合い。**
   - 今までプランでなかった（聞き取り中・未作成）ところに `status: ok` のプランが来たターンだけ「組み立ての間」を長くする：実際に走った行だけ（天気と季節／この日に行ける体験／移動の時間／お昼の場所／プランを組み立てました）を1行ずつ。合計 `PLAN_BEAT_MS = 2400`（1行あたり 2400/行数、1行 350〜700ms に収める）。
   - 次に返答の文を `PLAN_TEXT_MS = 1200` で少しずつ。最後に会話の要約カードを出し、行程の行を `PLAN_ROW_STAGGER_MS = 90` ずつ（上限 `PLAN_ROWS_MAX_MS = 900`）ふわっと（不透明度と 6px の上がり、`PLAN_ROW_FADE_MS = 280`）。
   - 聞き取りの問い・チップでの組み直し・2回目以降のプランは今まで（800ms＋1.2秒）。`prefers-reduced-motion` と読み込み直しは一度に全部。
   - 「移動の時間を計算しました」「お昼の場所を選びました」は backend の trace に `travel`・`lunch` を足す（実際に走ったときだけ：travel は ok で行程に移動があるとき、lunch はお昼の行があるとき）。
3. **地図を Google 地図に近い見た目に（無料・キーなし）。**
   - 候補（地理院 淡色・標準、OSM 標準、CARTO Voyager、OpenFreeMap liberty／bright／positron、Stadia・MapTiler はキーが要るので表のみ）を同じ行程・ピンで 390×844 と 1280×800 に描いて比べる（`docs/images/plan38/map-candidates/`）。
   - 本命：OpenFreeMap（キーなし・上限なし・商用可、出典 OpenFreeMap © OpenMapTiles © OpenStreetMap contributors）を MapLibre GL（`maplibre-gl@6.14.0`）で描き、`@maplibre/maplibre-gl-leaflet@0.1.4` で Leaflet の下に敷く（ピン・線・「車で約15分」・出発点の選択は今の Leaflet のまま）。
   - 地名は ja で `name:ja`→`name`、en で `name:en`→`name_en`→`name:latin`→`name`。暗い画面は OpenFreeMap の dark 系か色の調整（比較で決める）。
   - 失敗時（WebGL なし・style／タイルの読み込み失敗・5秒で style が来ない）は今の地理院 淡色地図に切り替える。出典も入れ替える。
   - 地図の部品は今どおり React.lazy で後から読む（会話だけの人には MapLibre を読ませない）。worker は Vite の `?url` で配る。
   - 計画36 の現在地・出発点の選択・ルートの線はそのまま動くこと。

## 段取り（Task）

- **38a シート**（Codex、worktree `plan38-a`）：`PlanOverlay` をシートに、ChatScreen の開閉・history・スクロール保持、CSS、試験。
- **38b 間合い**（Codex、worktree `plan38-b`、並行）：`useReveal`／`useTraceBeat` に初めてのプラン用の長さ、定数と試験、要約カードの行のふわっと、backend の `travel`・`lunch` の trace と試験。
- **38c 地図**（Codex、worktree `plan38-c`、候補の比較のあと）：`PlanMap` に MapLibre の敷物、地名の言語、暗い画面、失敗時の地理院、出典、試験（jsdom では WebGL が無い → 地理院へ落ちる経路を試す）。
- **統括**：候補の比較（WebFetch で規約、Playwright で描画）、マージ、全試験、Docker で実機（390×844・1280×800、戻る3通り、間合いの時刻、reduced-motion、地図 明暗・日英）、§21.40・CHANGELOG、push。
