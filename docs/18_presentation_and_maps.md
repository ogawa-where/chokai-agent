# 旅行企画の見せ方と、地図・ルート表示の無料技術の調査

- ステータス: 調査報告（Stage 2 の画面設計・地図導入の検討用）
- 作成日: 2026-10-11（すべての出典の確認日も 2026-10-11）
- 関連: `docs/13_travel_service_survey.md`（既存サービスの調査。本書はその続き）、`docs/12_stage2_requirements.md`、`docs/14_travel_planning_research.md`、`docs/06_frontend.md`

## 0. 調査の方法と限界

- Web 検索で候補を探し、**実ページを開いて確認できた内容だけ**を本文に書いた。開けなかったもの・検索結果の要約にしか出てこないものは「未確認」と書いた。
- 13編で確認済みの事実（Google Canvas、NAVITIME、Wanderlog 等）は 13編の出典をそのまま使い、本書では画面構成に関わる点を追加で確認した。
- 調査の一部（B の地図ライブラリ・タイル、経路エンジン・OSM データ・GTFS）は補助の調査エージェントに分担させ、その報告を本書に統合した。Valhalla の README・Docker README、OSRM デモサーバーの規約、地理院ベクトルタイルの地物コード表は本書の作成時に改めて開いて確認した。
- 開けなかったページ: Tripadvisor AI Assistant（403、13編と同じ）、Layla 公式（429）、NAVITIME Travel 公式（403）、Wanderlog ヘルプ（403）、uxdesign.cc（403）、Material Design のボトムシート解説（本文を取得できず）、地理院「地理院地図の利用について」（help/use.html、本文を取得できず）。
- Web 検索の回数上限に途中で達したため、後半は公式 URL を直接開いて確認した。検索しないと見つからない情報の一部は「未確認」のまま残っている（6 章）。
- バージョン番号と日付は npm レジストリ（`https://registry.npmjs.org/<パッケージ名>`）の値と GitHub releases を照合した。
- 私自身は各サービスも各エンジンも動かしていない。必要メモリなどは公式の記載であり、本プロジェクトの環境で測った値ではない。

---

## 1. 要約

### 1.1 見せ方の推奨構成

**「会話は左、プラン（地図＋時間帯の枠のカード）は右」。スマホでは会話の中に要約カードを出し、ボタンでプラン画面（行程／地図の2タブ）に切り替える。**

- **左右分割（チャット＋プランパネル）**は Google AI Mode Canvas と Mindtrip が採る形で、会話で直すとパネルが更新される（2.1 節 G1）。本プロジェクトの「会話で直す」方針（13編 P7）とそのまま合う。
- プランは**時間帯の枠（午前・昼・午後）に体験カードを置く**。枠で見せるサービスは確認できなかったが、時刻を出せないデータの事情（13編 3.3）に合う。カードには「選んだ理由」1行、判定結果、警告を付ける（Mindtrip の「なぜ合うか」、推薦の説明の研究 2.5 節）。
- 地図は**番号つきのピン＋区間の線**。区間の距離と時間は Wanderlog・Ask Maps と同じく線の上に出す（経路エンジンを入れた段階から）。
- 修正は**会話が主**。回答の直後に「直し方」のチップを2〜4個（NN/g の follow-up 提案）。画面での並べ替え・いいねは入れない（1日3枠なら会話で足り、旅行サービスで「いいね」の例も確認できなかった）。
- **入れなかった候補と注意事項（天気・クマ・道路）はプランの下に折りたたみで**。注意は行程と別に会話で知らせるサービスが多い（2.4 節）が、本プロジェクトは体験ごとの警告をカードに付け、確認先（クマダス等）へのリンクを出す。

### 1.2 地図・ルートの推奨技術スタック

| 層 | 推奨 | 理由 | Leaflet＋OSRM との比較 |
|---|---|---|---|
| 地図ライブラリ | **Leaflet 1.9.4**（BSD-2）を React から直接使う（react-leaflet は使わないか、使うなら 4.2.1） | 約42KB と軽く、ラスタタイル＋ピン＋線なら十分。react-leaflet 5 は React 19 必須、4.2.1 が React 18 用。react-leaflet のライセンスは Hippocratic-2.1（OSI 承認の OSS ライセンスではない）なので、小さな自前ラッパーで済ませると依存とライセンス確認が減る | 想定どおり Leaflet でよい。MapLibre GL JS（BSD-3、6.13.0）はベクトルタイルや完全オフラインが要るときの次の選択肢 |
| 背景地図 | **地理院タイル（淡色地図／標準地図）＋必要なら陰影起伏図** | 無料・キー不要・日本語表記。リアルタイム読み込み＋出典表示なら申請不要。ズーム18まで。地理院のベクトルタイルには「等高線」「徒歩道」の地物があり、山の表現に向く | OSM 公式タイルは「重い利用禁止・オフライン不可」の規約で本番向きでない。地理院タイルの方が日本の山岳地の表記が整っている |
| 経路探索 | **当面は使わない → 必要になったら Valhalla**（MIT、`valhalla-scripted`、CPU のみ） | 1日・数地点・同一地域なら、まずピンと直線（または事前に用意した徒歩コースの線）で足りる。入れるなら Valhalla は**1つのタイル・1つのコンテナで車と徒歩**を扱え、登山道は `max_hiking_difficulty` で指定できる | OSRM は「1プロファイル＝1データセット＝1プロセス」で、車と徒歩で2組の前処理とコンテナが要る。登山道の難易度指定も無い。公開デモは非商用・毎秒1回まで |
| 徒歩コース | **OSM から抽出した固定の線（GeoJSON）を知識データに持つ** | 獅子ヶ鼻湿原の遊歩道は OSM 上に名前なしの path/footway として存在するが、木道のタグは無い。コースは固定なので、経路探索より「確かめた線を1本持つ」方が確実 | — |
| 公共交通 | **入れない**（OpenTripPlanner は見送り） | GTFS が公開されているのは羽後交通（本荘地区）・庄内交通・酒田市営バスのみで、遊佐町・にかほ市の町営バス・デマンド交通・乗合タクシーは GTFS が見つからない | — |

**最大の前提の不足**: 構造化データ（`chokai_knowledge/data/*.json`。地点・施設・交通・体験）に**緯度経度の項目が無い**（本書の作成時に確認。本文の Markdown の一部、`02_地形地質.md`・`04_主要景勝地.md` には座標が書かれている）。地図表示の第一歩は、地点・体験・駐車場・集合場所に座標を付けることである。

---

## 2. A. 見せ方の調査結果

### 2.1 画面構成のパターン（チャット・行程・地図の並べ方）

| パターン | 内容 | 確認できたサービス（出典） |
|---|---|---|
| **G1 左右分割（チャット＋行程パネル）** | 会話は片側、行程（と地図）は横のパネル。会話で直すとパネルが更新される | Google 検索 AI Mode Canvas: 「Canvas side panel」に行程を作り、航空・ホテル候補と「地図上に配置した観光地」を出す〔A1, A2〕。Mindtrip: チャットの横に行程とホテルの詳細、ホテルを地図に表示（Afar）〔A5〕。チャットと「時系列に並んだ行程のサイドパネル」、地図、行程から作るカレンダー（Business Insider 実地、2025-06-09）〔A6〕 |
| **G2 会話の中に描く（チャットだけ）** | 行程は回答本文として出る。地図・パネルは無いか、回答内の部品として出る | Gemini（Afar の実地では文字だけの行程）〔A5〕。Gemini 3 の「visual layout」は写真と部品（modules）からなる「雑誌風」の表示を回答として出し、部品から結果を絞り込める〔A3〕。ChatGPT 上の Kayak（文字と少数の画像。地図・行程パネルなし）〔A5〕 |
| **G3 地図が主役** | 地図の上に答えを出す。経路・到着予想時刻・ナビに直結 | Google マップ Ask Maps: 「customized map」、道順と到着予想時刻、数タップでナビ、リストへの保存・共有。まず Android／iOS で提供し、デスクトップは後から〔A4〕 |
| **G4 行程表＋地図（手作業が主）** | 日ごとの行程表と色分けした地図。区間の距離と時間 | Wanderlog: 日ごと・カテゴリ別に色分けした地図、「distance and time between places」、経路最適化、Google マップへの書き出し〔A7〕。NAVITIME「AI会話インポート」: 「リストと地図で確認」、画像で保存して共有〔A8〕 |

- **スマホでの見せ方**は、確認できた資料の範囲ではほとんど書かれていない。分かったのは、Ask Maps がスマホ先行（地図アプリ内）であること〔A4〕、Canvas の旅行計画は当初「米国のデスクトップ」で提供されたこと〔A1〕、Mindtrip は Web と iOS アプリで提供していること（アプリの画面構成は記載なし）〔A9〕だけ。スマホで「地図の上に下から引き出すシート」を重ねる、「タブで切り替える」といった具体的な配置は、確認できた資料に記載がなく**未確認**。
- 現行の Tripadvisor AI Assistant と Layla の画面構成は、公式ページが開けず**未確認**（13編と同じ）。

### 2.2 行程の表現

| 要素 | 確認できたこと | 出典 |
|---|---|---|
| 日ごと・テーマつき | Mindtrip はバルセロナ4日間を「各日がテーマを持つ」形で出した | 〔13編 19〕 |
| 時系列のリスト | Mindtrip の行程は「listed chronologically」 | 〔A6〕 |
| 近い場所でまとめる | Gemini は「近所（neighborhood）ごとにまとめ、独自の経路を作る」 | 〔A10〕 |
| カード・写真 | Mindtrip の各活動は写真・評価・要約・Web リンクつき〔A6〕。「クリックで詳細・写真・予約リンクが出るスクロールできる一覧」〔A5〕。Gemini 3 の visual layout は写真つき〔A3〕 | 〔A3, A5, A6〕 |
| 区間の距離・時間 | Wanderlog は地図上に区間の距離と時間を出す | 〔A7〕 |
| 「午前・午後」の時間帯の枠 | **確認できたサービスはない**（時刻または順番のリストのみ） | — |
| 「なぜこれを選んだか」 | Mindtrip 公式は「なぜ合うのかを説明する」「トレードオフを比べ、合うものだけ示す」と書く〔A9〕。Google Canvas の例は「ブランチの店に近いがハイキングコースから遠いホテル」のようなトレードオフを会話で比べる〔A1〕 | 〔A1, A9〕 |

### 2.3 修正の操作

| 操作 | 確認できたこと | 出典 |
|---|---|---|
| 会話で直す | Google Canvas（「違う雰囲気」「段取りの変更」を追加の質問で）〔A2〕、Mindtrip（「もっと観光客の少ない場所は？」の一言で直った）〔13編 19〕、Gemini〔A5〕 | 〔A2, A5〕 |
| 訪問順・滞在時間を画面で直す | NAVITIME（滞在時間と訪問順を手動で編集）〔A8〕 | 〔A8〕 |
| 自動で並べ替え | Wanderlog「経路最適化」が順番を自動で並べ替える〔A7〕 | 〔A7〕 |
| ドラッグで並べ替え | Wanderlog のアプリ更新履歴に記載があると検索結果に出たが、ページを開いて確認していない → **未確認** | — |
| 1件ずつ差し替えるボタン | Layla の会社紹介文に「Swap activities, change hotels, or adjust routes instantly」（Trustpilot 上の会社説明）〔A11〕。実際の操作は**未確認**。他サービスの差し替えボタンも**未確認** | 〔A11〕 |
| いいね／よくない | 旅行サービスで行程の項目に付ける例は**確認できなかった**。Mindtrip FAQ は問い合わせフォームでの意見募集のみ〔A9〕 | — |

### 2.4 入れなかった候補・注意事項の見せ方

- **入れなかった候補を明示する例は確認できなかった。** Mindtrip は「合うものだけを示す」と書いており〔A9〕、外した理由を見せる設計ではない。楽天の「取れない場合は近い価格帯・似た部屋」（13編）は代わりを出す例。
- **天気**: Mindtrip は「明日は雨のようです」と知らせ屋内の活動を勧めるメッセージ例を公式ページに載せている（会話の吹き出しの形）〔A9〕。行程表の中に天気を表示する例は確認できなかった。
- **クマ**: 秋田県の「クマダス（ツキノワグマ等情報マップシステム）」は県内の出没情報を地図で公開しており、日付・市町村・種類・半径で絞り込める。地図データには OpenStreetMap を使っている〔A12〕。利用規約の中身（リンク・埋め込み・API の可否）は**未確認**。旅行サービスがクマ情報を行程に出す例は確認できなかった。
- **道路**: 道路の規制を行程に出すサービスは確認できなかった。

→ 確認できた範囲では、注意事項は「行程とは別に、会話の文で知らせる」か「出していない」。本プロジェクトの「判定結果と警告を体験ごとに付ける」（13編 3.2）は既存サービスより一歩踏み込んだ形になる。

### 2.5 会話型 UI の研究（根拠の強さつき）

| 主張 | 根拠 | 強さ |
|---|---|---|
| 回答の後に出す「続きの提案（follow-up）」は最も役立つ種類の提案。文脈に合わない提案は無視される | NN/g「Prompt Suggestions」（Moran・Neusesser, 2025-04-25）〔A13〕。専門家の指針で、定量的な検証は示されていない | 中（専門家の指針） |
| 続きの提案はほとんどの会話の型で有用。条件を満たせないときは「条件を緩めた続きの提案」を出す | NN/g の日記調査（2023年5〜6月、18人、425会話、14人に面接）〔A14〕 | 中（質的調査） |
| ボタン・クイックリプライの比率が高すぎるボットは利用が少ない | Dashbot の Facebook ボット分析（2017-04-27）: 平均約50%。平均より1標準偏差高いボットは、低いボットの約半分の利用〔A15〕。相関であり因果ではない | 弱〜中（観察データ） |
| 会話＋フォームの「混合型」は、会話だけ・フォームだけより使いやすく負担が小さい | Badouch・Boutaounte（2025、旅行の行程作成、50人）: 混合型 SUS 86.1、NASA-TLX 28.9、完了 11.8 分。比較対象の値はページに無い〔A16〕 | 弱〜中（小規模・非 CHI 系誌） |
| 文字だけのチャットは計画作業で負担が大きい。構造（枠組み）を出す UI が役立つ | ExploreLLM（Google, arXiv 2023-12-01）〔A17〕。参加人数はページに記載なし | 弱〜中（プレプリント） |
| 推薦の説明は透明性・説得力・有効性・信頼・満足を高めうる。ただし目的どうしは両立しないことがある | Zhang・Chen のサーベイ（FnTIR 2020）〔A18〕、Tintarev・Masthoff（Recommender Systems Handbook 2版, 2015）〔A19〕 | 中（サーベイ） |

まとめ: 「続きの提案チップを2〜4個、回答の直後に」「全部をボタンにしない（自由文を主にする）」「計画は会話の外に構造として見せる」「選んだ理由を添える」は、強い実験的根拠ではないが、複数の資料で同じ方向を指している。

---

## 3. B. 地図・ルートの無料技術

記号: ✅ 実ページ・実データで確認、△ 一部のみ確認、❌ 未確認。

### 3.1 地図表示ライブラリ（2026-10-11 時点）

| ライブラリ | 最新版（日付） | ライセンス | React 18 との組み合わせ | 向いている用途 | 出典 |
|---|---|---|---|---|---|
| **Leaflet** | 1.9.4（2023-05-18）✅。2.0 は 2.0.0-alpha.1（2025-08-16）のみで正式版なし ✅ | BSD-2-Clause ✅ | react-leaflet **4.2.1**（peer: react ^18, leaflet ^1.9）✅。最新の 5.0.0 は react ^19 必須 ✅。react-leaflet は Hippocratic-2.1 ✅ | ラスタタイル＋ピン＋線。JS 約42KB（公式）✅ | 〔B1, B2〕 |
| **MapLibre GL JS** | 6.13.0（2026-10-06）✅ | BSD-3-Clause ✅ | react-map-gl 8.1.3（MIT、`react-map-gl/maplibre`、peer react >=16.3）✅。v6 は named import と、Vite 等での worker 設定が必要 ✅ | ベクトルタイル（PMTiles・地理院ベクトル）、立体表示、完全オフライン | 〔B2, B3, B5〕 |
| **OpenLayers（ol）** | 10.11.0（2026-10-04）✅ | BSD-2-Clause（npm の表記）△ | 公式の React ラッパーは未確認 ❌ | GIS 向けの多機能。本件には過剰 | 〔B2, B4〕 |

- Leaflet 2.0 は ESM のみ・`new Marker()` 形式への変更・IE 削除などの大きな変更を含み、react-leaflet は Leaflet 2 に対応していない（peer が leaflet ^1.9.0）✅〔B1, B2〕。当面は 1.9.4 を使う。
- MapLibre・OpenLayers の公式のバンドルサイズは見つからず ❌。

### 3.2 背景地図（タイル）

| サービス | 費用・制限 | APIキー | 自前配信・オフライン | 出典表示 | 山岳地の表現 | 出典 |
|---|---|---|---|---|---|---|
| **地理院タイル（ラスタ）** 標準地図・淡色地図・写真・陰影起伏図 | 無料 ✅ | 不要 ✅ | Web・アプリでの**リアルタイム読み込み＋出典明示なら申請不要**。ダウンロード・複製は測量法の申請が要る場合あり ✅ | 「国土地理院」「地理院タイル」等＋一覧ページへのリンク ✅ | 標準・淡色 z5–18、陰影起伏図 z2–16 ✅。ラスタでの等高線・徒歩道の描き方は ❌ | 〔B6, B7〕 |
| **地理院 最適化ベクトルタイル**（optimal_bvmap） | 無料、**試験公開** ✅ | 不要 ✅ | PMTiles 1ファイルで配信 ✅。切り出し・自前配信の可否は ❌ | 「国土地理院最適化ベクトルタイル」等 ✅ | 地物コード表に「等高線」「等高線数値部」「徒歩道 通常部」「石段」がある ✅。z4–16、データ時点 2026-07-01 ✅。MapLibre 用スタイル `style/std.json` あり ✅ | 〔B8, B9〕 |
| 地理院地図Vector（提供実験） | 無料、**提供実験**。URL・データ構成が変わる可能性 ✅ | 不要 | — | 「国土地理院ベクトルタイル提供実験」等 ✅ | — | 〔B10〕 |
| **OSM 公式タイル** | 寄付運営・保証なし ✅ | 不要 | **一括取得・オフライン不可** ✅ | 地図上に見える形で必須 ✅ | — | 〔B11〕 |
| OpenFreeMap | 無料・回数制限なし・商用可 ✅ | 不要 ✅ | 可（OSS、全球データを週次配布）✅ | © OpenMapTiles、Data from OpenStreetMap ✅ | 等高線・登山道 ❌ | 〔B12〕 |
| Protomaps（自前配信） | 無料（データは ODbL）✅ | 不要 | 可。全球約120GB、`pmtiles extract` で地域を切り出し ✅ | OSM の表示必須 ✅ | ❌ | 〔B13〕 |
| Protomaps API（ホスト版） | 非商用は無料、商用は GitHub Sponsor が条件 ✅ | 必要 ✅ | — | 必要 ✅ | ❌ | 〔B14〕 |
| MapTiler Cloud Free | 月5千セッション・10万リクエスト、超過で翌月まで停止。試験・個人・非商用向け ✅ | ❌ | — | © MapTiler © OSM、ロゴ非表示不可 ✅ | ❌ | 〔B15〕 |
| Stadia Maps Free | 月20万クレジット、**商用不可** ✅ | localhost は不要、本番はドメイン認証かキー ✅ | — | © Stadia Maps © OpenMapTiles © OSM ✅ | ❌ | 〔B16〕 |
| OpenTopoMap | CC-BY-SA 3.0、商用可、大量ダウンロード禁止、保証なし ✅ | 不要 | ❌ | 指定の表記 ✅ | SRTM 由来の等高線つき地形図 ✅ | 〔B17〕 |
| Thunderforest Hobby | 月15万タイル ✅ | 要アカウント | 一括取得は有料プラン以上 ✅ | 削除不可 ✅ | ❌ | 〔B18〕 |

- 地理院の利用規約は公共データ利用規約 1.0 を適用。加工したらその旨を書き、国土地理院が作ったように見せる使い方は禁止 ✅〔B7〕。**商用利用・大量アクセスの扱いの明文は確認できなかった** ❌（help/use.html を取得できず）。本プロジェクトは観光案内で、1日の利用者数も小さいので、リアルタイム読み込みの範囲に収まると見るが、公開前に規約を読み直すこと。
- OSM 由来のデータ（経路の線、徒歩コースの線）を表示するときは、背景が地理院タイルでも「© OpenStreetMap contributors」の表示が要る（ODbL）〔B11, B36〕。

### 3.3 経路探索エンジン

| | OSRM | **Valhalla** | GraphHopper OSS | openrouteservice | BRouter |
|---|---|---|---|---|---|
| 現行版 | 26.10.0 ✅ | 3.9.1（2026-10-06）✅ | 11.1（Java 25 以上）✅ | 10.0.1 ✅ | 1.7.10 ✅ |
| ライセンス | BSD-2 ✅ | MIT ✅ | Apache 2.0 ✅ | GPL-3.0／LGPL-3.0 ✅ | MIT ✅ |
| Docker | `ghcr.io/project-osrm/osrm-backend` ✅ | `ghcr.io/valhalla/valhalla-scripted`（ポート 8002）✅ | 公式なし（コミュニティ版あり）✅ | `heigit/openrouteservice` ✅ | `ghcr.io/abrensch/brouter` ✅ |
| 車と徒歩を1データで | **不可**: プロファイルは前処理で適用。car・foot は別データ・別プロセス ✅ | **可**: 実行時に辺のコストを計算（dynamic runtime costing）。徒歩・車・自転車・公共交通の混在を想定した設計 ✅ | 可（1グラフに複数プロファイル）✅ | 可（プロファイルを個別に有効化）✅ | 可（リクエストごとにプロファイル） |
| 登山道の指定 | なし | `max_hiking_difficulty`（sac_scale 0〜6、**既定値1**＝mountain_hiking 以上は通らない）✅ | `hike` プロファイル（既定の `foot` は mountain_hiking 以上を通さない）✅ | `foot-hiking` ✅ | `hiking-mountain.brf` ✅ |
| 公共交通（GTFS） | なし | あり（`build_transit`、既定は無効）✅ | あり ✅ | experimental ✅ | なし |
| 東北規模の必要メモリ | ❌（全球 car で実行時約123GiB、入力サイズにほぼ比例とのみ）✅ | ❌（「小さなメモリで済むタイル構造」、ビルドで kill されたら `server_threads` を下げる、とのみ）✅ | ❌（全球の値のみ）| 450MB の PBF で 2〜4GB が公式の目安 ✅。東北（295MB）は同程度と推定（外挿） | ❌ |
| 公開の無料API | デモ: 毎秒1回まで、非商用、保証なし ✅ | — | Free: 1日500クレジット、非商用 ✅ | 1日2,000回・毎分40回 △（公式プランページが描画できず） | — |

- **前処理の手間**: OSRM は `osrm-extract -p car.lua` → `osrm-partition` → `osrm-customize` → `osrm-routed --algorithm mld` を、徒歩用に foot.lua でもう一式回す ✅〔B19, B20〕。Valhalla は `/custom_files` に PBF を置く（または `tile_urls` に Geofabrik の URL を渡す）だけで、起動時にタイルを自動で作る。以後は PBF が変わらない限り作り直さない ✅〔B24〕。
- **データ**: Geofabrik の東北（`tohoku-latest.osm.pbf`）は 295MB、データ時点 2026-10-09、ODbL 1.0 ✅〔B31〕。更新頻度の明記は無い ❌。
- **必要メモリはどのエンジンも東北規模の公式値が無い。** 導入時に実測すること（4.4 節）。

### 3.4 鳥海山周辺の OSM データの充実度

範囲: 北緯 39.0〜39.2、東経 139.85〜140.15。Overpass API で 2026-10-11 時点の highway つき way 4,721本のタグを取得して数えた ✅〔B32〕。

| 項目 | 結果 |
|---|---|
| 登山道（path） | 488本。sac_scale つきは**20本だけ**（mountain_hiking 12、alpine_hiking 6、demanding_mountain_hiking 2）。名前つき: 矢島口・外輪・百宅口・猿倉口・二ノ滝口・千蛇谷・湯ノ台道・吹浦口・象潟口・七五三掛新道など |
| 遊歩道（footway） | 105本 |
| 林道など（track） | 1,047本（tracktype つき 276、名前つき 28: 高倉林道・鍋倉林道など） |
| 木道 | `bridge=boardwalk`・`surface=wood` は各1本のみ（矢島口コース） |
| **獅子ヶ鼻湿原・中島台** | 湿原と中島台レクリエーションの森の点はある。半径1.5km 内に名前なしの path／footway が約20本（例: footway 約1.2km、path 約0.6km）。**木道のタグも名前も無い** |
| 元滝伏流水 | 滝の点あり。元滝駐車場から名前なしの path（約0.9km）が通る |
| 鳥海ブルーライン | 県道210号 42本・131号 38本、一部に name=鳥海ブルーライン。鉾立のビジターセンター・山荘、大平山荘、鉾立口のバス停の点もある。**吹浦側の起点付近の210号4本に `access=no`（車も徒歩も不可）が付いている**（2025-12-31 編集）。理由は ❌。冬期閉鎖を表す条件つきタグは無い |
| 登山ルートのリレーション（route=hiking） | 0件 |

→ **車道と主要な登山道の線はあるが、属性（難易度・木道・季節閉鎖）が薄い。** 経路探索の結果をそのまま信じず、(1) 季節閉鎖・通行止めはコード側の判定（12編 5.4 の道路の扱い）で補う、(2) 湿原の遊歩道は線を確かめて固定の GeoJSON として持つ、のがよい。吹浦起点の `access=no` により、吹浦側からの車の経路が引けない・遠回りになる可能性がある（ルーターを動かしておらず ❌）。

### 3.5 公共交通（OpenTripPlanner＋GTFS-JP）

- OpenTripPlanner は v2.10.0（2026-09）、LGPL-3.0、Java 25 以上。公式例の Java ヒープは 8GB、チュートリアルの目安は 2GB 程度 ✅〔B33〕。
- GTFS データリポジトリでの公開状況（すべて CC BY 4.0）✅〔B34〕:

| 事業者 | 公開 | 鳥海エリアとの関係 |
|---|---|---|
| 羽後交通（本荘地区） | **あり**（2026-09-01〜11-30、20路線） | 本荘象潟線など。仁賀保・金浦・象潟駅前などの停留所を含む |
| 庄内交通 | あり | 遊佐・吹浦方面の停留所は 0 |
| 酒田市営バス | あり（るんるんバス6路線） | 鳥海エリアの停留所は 0 |
| にかほ市・由利本荘市（市独自分）・遊佐町 | **登録なし** | — |

- 乗合タクシー・デマンド交通は、確認できた範囲でどの GTFS にも入っていない ✅〔B34, B35〕。本プロジェクトの交通データ（`transport.json`）にある「乗合タクシー 象潟発着コース（中島台・元滝伏流水）」も対象外。鉾立行きシャトルバスの 2026 年の運行状況は ❌。
- → 公共交通の経路探索は、入れても鳥海エリアの主要な足（乗合タクシー・デマンド交通・町営バス）を扱えない。**当面は入れず、交通データの時刻・予約方法を文章とカードで出す。**

### 3.6 ローカル運用と規模の見合い

| 構成 | 追加コンテナ | 必要メモリ | オフライン | 本件の規模への見合い |
|---|---|---|---|---|
| Leaflet＋地理院タイル（ピンと直線） | なし | ブラウザのみ | 不可（タイルを地理院から読む） | ◎ 最小 |
| ＋固定の徒歩コース線（GeoJSON） | なし（静的ファイル） | — | 線は可 | ◎ |
| ＋Valhalla（車＋徒歩） | 1つ（CPU） | ❌ 要実測（東北 PBF 295MB） | 経路は可 | ○ 区間の所要時間を出したくなった段階で |
| ＋OSRM（車＋徒歩） | 2つ（または2プロセス） | ❌ 要実測 | 経路は可 | △ 手間が倍 |
| ＋OpenTripPlanner | 1つ（Java） | 2〜8GB（公式の例） | 可 | × 地域の足が GTFS に無い |
| MapLibre＋PMTiles 自前配信 | なし（nginx で配信） | — | **完全オフライン可** | △ 必要になったら（3.2 の地理院 PMTiles の切り出し可否は ❌） |

- GPU は使わない。すべて CPU とメモリで動く。
- 1日・数地点なら、経路のリクエストは1プランあたり数回で、性能は問題にならない。経路は事前に計算して保存しておく手もある（4.4 節 段階3）。

---

## 4. 本プロジェクトへの提案

前提: 13編 3章の方針（訪問日だけ聞いてすぐ1案、午前・昼・午後の3枠、同一地域、会話で修正）をそのまま使う。本章は「その1案をどう見せ、どう地図に載せるか」を決める。

### 4.1 画面構成（デスクトップ: 幅 1024px 以上。既存の `useIsDesktop` と同じ閾値）

図中の体験名・理由・警告は配置を示すための例で、判定結果ではない。

```
┌──────────────────────────────┬─────────────────────────────────────────────┐
│ 会話（既存の ChatScreen）    │ プランパネル（プランができたら開く）         │
│                              │ ┌─────────────────────────────────────────┐ │
│ 利用者: 8/10 家族で鳥海山…   │ │ 8月10日（日）象潟・中島台エリア  [×閉じる]│ │
│                              │ │ 前提: 車で移動・大人2＋小学生1・体力ふつう│ │
│ AI: こんなプランはどうでしょう│ ├─────────────────────────────────────────┤ │
│   （本文は短く。詳細は右へ） │ │  地図（高さ 40%）                        │ │
│   ToolTrace（折りたたみ）    │ │   ①──②       番号ピン＝カードの番号     │ │
│   出典（Citations）          │ │        ╲     線: 区間（段階2までは直線） │ │
│                              │ │         ③   区間ラベル「車 約15分」(段階3)│ │
│ [もっと楽に][雨の日版]        │ │  © 国土地理院  © OpenStreetMap contributors│ │
│ [車なしで]  ← 直し方チップ    │ ├─────────────────────────────────────────┤ │
│                              │ │ 午前 ① 獅子ヶ鼻湿原 散策（約2時間）  成立│ │
│                              │ │   選んだ理由: 小学生可・平坦な木道        │ │
│                              │ │   ⚠ クマ: 当日の出没情報を確認 → クマダス │ │
│                              │ │ 昼   ② 道の駅で昼食                       │ │
│                              │ │ 午後 ③ 元滝伏流水（約30分）        要確認│ │
│                              │ │   ⚠ 道路: 当日の通行状況を確認 → 県の情報 │ │
│                              │ ├─────────────────────────────────────────┤ │
│                              │ │ ▸ 入れなかった体験（2件）  折りたたみ     │ │
│                              │ │   ・鳥海山登山: 予約締切を過ぎています     │ │
│                              │ │ ▸ 当日の確認事項（天気・クマ・道路）      │ │
│ ┌──────────────────────────┐ │ │ 移動時間は含んでいません（段階2まで）     │ │
│ │ 入力欄                    │ │ └─────────────────────────────────────────┘ │
│ └──────────────────────────┘ │                                             │
└──────────────────────────────┴─────────────────────────────────────────────┘
```

- **カードの番号とピンの番号を揃える。** カードを押すとピンを中央へ、ピンを押すとカードへスクロール（双方向の対応だけ。並べ替え・削除の操作は付けない）。
- **会話の本文は短く。** 詳細はパネルに任せ、本文は「前提1行＋見どころ1〜2行＋直し方」にする（パネルと本文で同じことを二重に書かない）。
- **修正は会話で。** チップを押すと、その文言がそのまま利用者の発話として送られる（既存のスターターと同じ仕組み）。修正後はパネルを新しい案で置き換える（版の履歴は持たない）。
- **出典表示**は地図の右下に常に見える形で（地理院・OSM の両規約の要件）。

### 4.2 スマホでの見せ方（幅 1024px 未満）

```
 会話画面（既存）                     「プランを見る」を押した後（全画面）
┌───────────────────────┐            ┌───────────────────────┐
│ AI: こんなプランは…    │            │ ← 会話に戻る  8/10(日) │
│ ┌───────────────────┐ │            │ [ 行程 ] [ 地図 ]  ← タブ│
│ │ 8/10 象潟・中島台   │ │   ───▶    ├───────────────────────┤
│ │ 午前 ① 獅子ヶ鼻湿原 │ │            │ 午前 ① 獅子ヶ鼻湿原    │
│ │ 昼   ② 道の駅       │ │            │   理由・判定・警告      │
│ │ 午後 ③ 元滝伏流水   │ │            │ 昼   ② …               │
│ │ ⚠ 当日の確認 2件    │ │            │ ▸ 入れなかった体験     │
│ │ [プランを見る(地図)] │ │            │ ▸ 当日の確認事項       │
│ └───────────────────┘ │            └───────────────────────┘
│ [もっと楽に][雨の日版] │
│ 入力欄                 │
└───────────────────────┘
```

- 会話の中に**要約カード**（3枠の1行ずつ＋警告の件数＋「プランを見る」ボタン）を出し、詳細は全画面の**行程／地図の2タブ**で見せる。地図と会話を同時に出すと、スマホでは両方が狭くなるため。
- 根拠の強さ: 主要サービスのスマホ画面の配置は確認できなかった（2.1 節）。この形は「会話を主にし、構造は会話の外に出す」（2.5 節）からの設計判断であり、実例の模倣ではない。利用者テストで確かめたい。

### 4.3 既存フロント（Vite＋React18）への最小の追加

| 種別 | 追加・変更 | 内容 |
|---|---|---|
| API（04編） | **SSE に `plan` イベントを1つ追加** | `done` の直前に、確定したプランの JSON を1回送る。LLM の本文から地図を作らない（座標・順番・判定はコードが作る＝01編 原則1） |
| 型 | `lib/chat-stream.ts` に `PlanPayload` | 下の JSON の型。`ChatStreamHandlers` に `onPlan` を追加 |
| 部品 | `components/PlanPanel.tsx`（新規） | 前提1行・3枠のカード・入れなかった体験・当日の確認事項（折りたたみ） |
| 部品 | `components/PlanMap.tsx`（新規） | Leaflet を `useEffect` で直接使う小さな部品（ピン・線・出典表示）。`React.lazy` で遅延読み込みし、会話だけの利用者にはライブラリを読ませない |
| 部品 | `ChatScreen.tsx`（改修） | デスクトップは右にパネル、スマホは要約カード＋全画面表示。直し方チップは既存のスターターの描画を流用 |
| 依存 | `leaflet@1.9.4`、`@types/leaflet` | react-leaflet は入れない（1.2 節の判断。入れるなら 4.2.1） |
| 配信 | nginx 変更なし | タイルはブラウザが地理院から直接読む。CSP を設定する場合は `cyberjapandata.gsi.go.jp` を img-src に許可 |

`plan` イベントの JSON（案）:

```json
{
  "date": "2026-08-10",
  "assumptions": ["車で移動", "大人2・小学生1", "体力ふつう"],
  "slots": [
    {"slot": "morning", "no": 1, "activity_id": "ACT-xxxx", "title": "獅子ヶ鼻湿原 散策",
     "duration_band": "D2_1to3h", "verdict": "ok", "reason": "小学生可・平坦な木道",
     "warnings": [{"kind": "bear", "text": "当日の出没情報を確認", "url": "https://kumadas.net/"}],
     "point": {"lat": 0.0, "lon": 0.0, "label": "中島台レクリエーションの森 駐車場"}}
  ],
  "excluded": [{"activity_id": "ACT-yyyy", "title": "…", "reason": "予約締切（3日前）を過ぎています"}],
  "legs": [{"from": 1, "to": 2, "mode": "car", "geometry": null, "minutes": null}],
  "trails": [{"slot_no": 1, "geojson_ref": "trail-shishigahana"}],
  "notes": ["移動時間は含んでいません"]
}
```

- `legs[].geometry` と `minutes` は段階3（経路エンジン導入）まで `null`。`null` のときは直線で結び、所要時間は出さない。
- `point` は体験の「集合場所／駐車場」の座標。体験そのものの範囲（湿原全体など）ではない。

### 4.4 地図・ルートの技術スタックと compose への組み込み（段階的導入）

**段階0 — 座標を持つ（コード変更なし、データ作業のみ）**
- 地点・体験・施設・交通の停留所に `location: {lat, lon, kind: "parking|meeting|trailhead|stop", verified_at, sources}` を追加する。他の値と同じく出典と確認日を付ける（既存データの作法に合わせる）。
- 座標の取り方: 地理院地図で読み取る、または OSM の点（3.4 節で湿原・元滝・鉾立などの点を確認済み）。OSM から取った座標は ODbL の出典表示の対象になる。
- 件数は地点・体験の集合場所で数十点の見込み（1日の数地点に必要な分から始める）。

**段階1 — ピンと直線（追加コンテナなし）**
- フロント: 4.3 節の `PlanPanel`／`PlanMap` と `plan` イベント。
- 背景地図: 地理院の淡色地図（ピンと線が目立つ）を既定、標準地図に切替可。出典「地理院タイル」＋リンク。
- 区間は直線、移動時間は出さない（13編 3.3 の「移動時間は含んでいません」をそのまま表示）。
- compose: 変更なし。

**段階2 — 徒歩コースの線（追加コンテナなし）**
- 獅子ヶ鼻湿原・元滝伏流水など、体験ごとに決まった歩くコースを GeoJSON で `chokai_knowledge/data/trails/` に置く（例: `trail-shishigahana.geojson`）。
- 作り方: Overpass で該当の path/footway を取り出し、現地案内図・フィールドガイド（15編）と照らして確かめ、1本の線にまとめる。木道かどうかは OSM のタグで判定できない（3.4 節）ので、コースの説明は知識データ側で持つ。
- 配信: backend が `plan` イベントの中に線を入れるか、静的ファイルとして nginx から配る。
- 出典: 「© OpenStreetMap contributors」を地図に追加。

**段階3 — 車の区間の経路と所要時間（Valhalla を1つ追加）**
- 必要になる条件: 「区間の所要時間を出したい」「同一地域を超える（象潟→鉾立→吹浦など）プランを組みたい」とき。それまでは入れない。
- compose への追加（案。タグは 3.9.1 に相当するものを固定する。正確なタグ名は導入時に GitHub Packages で確認）:

```yaml
  # --- 経路探索（CPU のみ。車と徒歩を1つのタイルで） ---------------------
  valhalla:
    image: ghcr.io/valhalla/valhalla-scripted:<3.9.1 のタグ>
    container_name: chokai-valhalla
    restart: unless-stopped
    profiles: ["routing"]          # make up では起動しない。必要なときだけ
    volumes:
      - ./data/valhalla:/custom_files   # PBF・タイル・valhalla.json がここに作られる
    environment:
      tile_urls: https://download.geofabrik.de/asia/japan/tohoku-latest.osm.pbf
      use_tiles_ignore_pbf: "True"      # 作成済みタイルがあれば作り直さない（既定）
      build_elevation: "False"
      build_transit: "False"
      server_threads: "4"               # vLLM・埋め込みと同居するので控えめに
    ports:
      - "127.0.0.1:8002:8002"
```

- backend からは `http://valhalla:8002/route` を呼ぶ。車は `costing: "auto"`、徒歩は `costing: "pedestrian"` に `costing_options.pedestrian.max_hiking_difficulty` を付ける（既定値1では山の登山道を通らない）。
- **季節閉鎖（鳥海ブルーラインの冬期閉鎖）・通行止めは Valhalla に任せない。** OSM に季節のタグが無いので、コードの判定（12編 5.4）で「閉鎖期間ならその区間を使うプランを出さない」とする。
- **必要メモリ・ビルド時間は未確認。** 導入時に `docker stats` でタイル作成時と稼働時の最大メモリを測り、compose に `mem_limit` を書く。参考: openrouteservice の公式目安は 450MB の PBF で 2〜4GB。本機は物理メモリ 125GB（本書作成時の `free -g`）で、vLLM（GPU）・backend（CPU 埋め込み）と同居しても余裕はある見込み。
- **経路を事前に計算する選択肢**: 体験の組み合わせは有限（同一地域の数十点）なので、Valhalla を一度だけ動かして全組み合わせの所要時間と線を JSON に保存し、常駐させない方法もある。常駐コンテナが減り、実行時の失敗も無くなる。データ更新時に作り直すだけでよい。**段階3では、まずこちらを試すことを勧める。**
- 吹浦起点付近の `access=no`（3.4 節）で経路が引けない場合は、OSM の現況を確かめる（OSM の修正は本プロジェクトの範囲外）。

**段階4（必要になったら）— オフライン化・地形表現**
- 会場で回線が無い等の事情が出たら、MapLibre GL JS＋PMTiles（地理院 最適化ベクトルタイルまたは Protomaps の切り出し）を nginx から配る。地理院 PMTiles の切り出し・再配布の可否は未確認なので、先に規約を確認する。
- 登山の体験を扱うなら、地理院の陰影起伏図の重ね表示、またはベクトルタイルの等高線・徒歩道で山の表現を強める。

**入れないもの**: OSRM（車と徒歩で二重の運用）、OpenTripPlanner（地域の足が GTFS に無い）、商用不可・回数制限のある外部 API（OSRM デモ、GraphHopper Free、Stadia Free、MapTiler Free）、OSM 公式タイル（本番利用の規約に合わない）。

### 4.5 利用者に伝える注意（地図に関するもの）

- 地図の下に常に1行: 「線は目安です。通行止め・季節閉鎖・クマの出没は当日に確認してください」。
- 経路の所要時間（段階3以降）は「約○分（渋滞・規制は含みません）」と書く。
- 登山道を含む線は表示しても、登山の可否は判定結果（成立／要確認）とカードの警告で伝え、線の有無で判断させない。

---

## 5. 参考文献

確認日はすべて 2026-10-11。「13編 n」は `docs/13_travel_service_survey.md` の参考文献番号。

### A. 見せ方
- A1. Google, "New ways to plan travel with AI in Search"（AI Mode Canvas）, 2025-11-17. https://blog.google/products/search/agentic-plans-booking-travel-canvas-ai-mode/
- A2. Google, "7 ways to travel smarter this summer, with help from Google", 2026-04-17. https://blog.google/products-and-platforms/products/search/summer-travel-tips-google-search-ai/
- A3. Google, "Gemini 3 brings upgraded smarts and new capabilities to the Gemini app", 2025-11-18. https://blog.google/products-and-platforms/products/gemini/gemini-3-gemini-app/
- A4. Google, "Ask Maps and Immersive Navigation: New AI features in Google Maps", 2026-03-12. https://blog.google/products-and-platforms/products/maps/ask-maps-immersive-navigation/
- A5. Afar, "We Tested AI Travel Planning Apps—Here Are the 3 That Actually Worked"（実地）, 2025-05-02 更新. https://www.afar.com/magazine/we-tested-ai-travel-planning-apps-here-are-the-3-that-actually-worked
- A6. J. Phillis, "I used an AI platform to plan my honeymoon…"（Business Insider、AOL 転載、Mindtrip の実地）, 2025-06-09. https://www.aol.com/used-ai-platform-plan-honeymoon-130202920.html
- A7. Wanderlog, "Plan a trip", 日付なし. https://wanderlog.com/plan-a-trip
- A8. トラベルボイス, NAVITIME Travel「AI会話インポート」, 2026-09-16. https://www.travelvoice.jp/20260916-160522
- A9. Mindtrip 公式トップ（日付なし） https://mindtrip.ai/ ／ Mindtrip Traveler FAQs（日付なし） https://resources.mindtrip.ai/travelers/help/traveler-faqs.md
- A10. Google, "How Gemini plans custom trips with detailed itineraries", 2026-08-06. https://blog.google/products-and-platforms/products/gemini/how-gemini-plans-trips/
- A11. Trustpilot, Layla.ai の会社説明（日付なし）. https://www.trustpilot.com/review/layla.ai?page=2
- A12. 秋田県, ツキノワグマ等情報マップシステム「クマダス」, 日付なし. https://kumadas.net/
- A13. K. Moran, T. Neusesser, "Prompt Suggestions", Nielsen Norman Group, 2025-04-25. https://www.nngroup.com/articles/prompt-suggestions/
- A14. Nielsen Norman Group, "The 6 Types of Conversations with Generative AI"（日記調査 2023年5〜6月）. https://www.nngroup.com/articles/AI-conversation-types/ （要約: S. Willison, 2023-11-23. https://www.simonwillison.net/2023/Nov/23/6-types-of-conversations-with-generative-ai ）
- A15. A. Merritt（Dashbot）, VentureBeat, 2017-04-27. https://venturebeat.com/ai/conversation-is-key-to-chatbot-engagement
- A16. M. Badouch, M. Boutaounte, "Personalized Itinerary Planning with LLM-Guided Interaction", Recent Advances in Computer Science and Communications 19(7), 2026（オンライン 2025-10-20）. https://www.benthamscience.com/article/151238
- A17. X. Ma et al., "Beyond ChatBots: ExploreLLM for Structured Thoughts and Personalized Model Responses", arXiv:2312.00763, 2023-12-01. https://arxiv.org/abs/2312.00763v1
- A18. Y. Zhang, X. Chen, "Explainable Recommendation: A Survey and New Perspectives", Foundations and Trends in IR 14(1), 2020. https://arxiv.org/abs/1804.11192
- A19. N. Tintarev, J. Masthoff, "Explaining Recommendations: Design and Evaluation", Recommender Systems Handbook 2nd ed., 2015, pp.353–382. https://abdn.elsevierpure.com/en/publications/explaining-recommendations-design-and-evaluation/

### B. 地図・ルート
- B1. Leaflet: https://leafletjs.com/ 、https://github.com/Leaflet/Leaflet/releases
- B2. npm レジストリ（leaflet, react-leaflet, maplibre-gl, ol, react-map-gl, @vis.gl/react-maplibre, pmtiles, @protomaps/basemaps）: https://registry.npmjs.org/<パッケージ名>
- B3. MapLibre GL JS releases: https://github.com/maplibre/maplibre-gl-js/releases
- B4. OpenLayers releases: https://github.com/openlayers/openlayers/releases
- B5. react-map-gl: https://visgl.github.io/react-map-gl/docs/get-started 、/docs/upgrade-guide 、/docs/whats-new
- B6. 国土地理院, 地理院タイル一覧: https://maps.gsi.go.jp/development/ichiran.html
- B7. 国土地理院コンテンツ利用規約: https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html
- B8. 国土地理院 最適化ベクトルタイル: https://github.com/gsi-cyberjapan/optimal_bvmap
- B9. 同 地物コード表（等高線・徒歩道の確認に使用）: https://maps.gsi.go.jp/help/pdf/vector/optbv_featurecodes.xlsx
- B10. 地理院地図Vector（提供実験）: https://github.com/gsi-cyberjapan/gsimaps-vector-experiment
- B11. OSMF Tile Usage Policy: https://operations.osmfoundation.org/policies/tiles/
- B12. OpenFreeMap: https://openfreemap.org/
- B13. Protomaps: https://docs.protomaps.com/basemaps/downloads 、https://docs.protomaps.com/pmtiles/cli
- B14. Protomaps API: https://protomaps.com/api
- B15. MapTiler: https://www.maptiler.com/cloud/pricing/ 、https://www.maptiler.com/copyright/
- B16. Stadia Maps: https://stadiamaps.com/pricing/ 、https://docs.stadiamaps.com/authentication/ 、https://docs.stadiamaps.com/attribution/
- B17. OpenTopoMap: https://opentopomap.org/about
- B18. Thunderforest: https://www.thunderforest.com/pricing/
- B19. OSRM: https://github.com/Project-OSRM/osrm-backend 、releases
- B20. OSRM profiles: https://github.com/Project-OSRM/osrm-backend/blob/master/docs/profiles.md
- B21. OSRM Demo server: https://github.com/Project-OSRM/osrm-backend/wiki/Demo-server
- B22. OSRM Disk and Memory Requirements: https://github.com/Project-OSRM/osrm-backend/wiki/Disk-and-Memory-Requirements
- B23. Valhalla: https://github.com/valhalla/valhalla （README）、releases
- B24. Valhalla Docker README: https://github.com/valhalla/valhalla/blob/master/docker/README.md
- B25. Valhalla Route API reference: https://valhalla.github.io/valhalla/api/route/api-reference/ ／ sac_scale: https://wiki.openstreetmap.org/wiki/Key:sac_scale
- B26. GraphHopper: https://github.com/graphhopper/graphhopper （config-example.yml、custom_models の hike.json・foot.json、docs/core/deploy.md）
- B27. GraphHopper pricing: https://www.graphhopper.com/pricing/
- B28. openrouteservice: https://github.com/GIScience/openrouteservice 、https://giscience.github.io/openrouteservice/run-instance/configuration/engine/profiles 、https://giscience.github.io/openrouteservice/run-instance/system-requirements
- B29. openrouteservice restrictions: https://openrouteservice.org/restrictions/ （プラン https://openrouteservice.org/plans/ は描画できず △）
- B30. BRouter: https://github.com/abrensch/brouter 、プロファイル misc/profiles2、セグメント https://brouter.de/brouter/segments4/
- B31. Geofabrik 東北: https://download.geofabrik.de/asia/japan/tohoku.html
- B32. Overpass API（https://overpass-api.de/api/interpreter）での集計、OSM way 370073047（矢島口コースの木道）、121537072・121538711・121538966・1463139290（県道210号の access=no）: https://www.openstreetmap.org/api/0.6/way/<id>
- B33. OpenTripPlanner: https://github.com/opentripplanner/OpenTripPlanner 、https://docs.opentripplanner.org/en/latest/Container-Image/ 、https://docs.opentripplanner.org/en/latest/Basic-Tutorial/
- B34. GTFS データリポジトリ: https://gtfs-data.jp/ （API: https://api.gtfs-data.jp/v2/feeds?pref=5 、pref=6）
- B35. 公共交通オープンデータセンター CKAN: https://ckan.odpt.org/dataset?q=遊佐
- B36. OpenStreetMap Copyright and License: https://www.openstreetmap.org/copyright

---

## 6. 未確認事項（本文の根拠にしていないもの）

- 主要サービスのスマホでの具体的な画面配置（下から引き出すシート、タブ切替など）。Mindtrip iOS アプリの画面構成。
- 現行 Tripadvisor AI Assistant（403）と Layla（429）の画面構成・差し替え操作。Wanderlog のドラッグでの並べ替え（アプリ更新履歴の検索結果のみ）。
- 旅行サービスでの「いいね／よくない」や「1件差し替え」ボタンの実例。
- Dashbot 以外の、クイックリプライの効果を測った査読つき実験（Twente 大学の修士論文〔2020〕は検索結果のみで本文未確認）。
- 地理院タイルの商用利用・大量アクセスの規定、ラスタ標準地図での等高線・徒歩道の描き方、地理院 PMTiles の切り出し・再配布の可否。
- MapLibre・OpenLayers の公式バンドルサイズ、@vis.gl/react-maplibre の公式の位置づけ。
- MapTiler の API キー仕様、Thunderforest の商用可否、OpenTopoMap の最大ズーム、OpenFreeMap・Protomaps・Stadia Outdoors 等の等高線・登山道の有無。
- 東北規模での OSRM・Valhalla・GraphHopper の必要メモリとビルド時間（実測が必要）。
- 吹浦起点付近の県道210号に `access=no` が付いている理由と、吹浦→鉾立の車の経路が実際に引けるか。
- openrouteservice 無料枠の回数（公式プランページが描画できず）、Geofabrik の更新頻度。
- 鉾立行きシャトルバスの 2026 年の運行状況、遊佐町の GTFS-JP の作成状況。
- クマダスの利用規約（リンク・埋め込みの可否）。
