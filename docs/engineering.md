# エンジニア向けの説明

鳥海国定公園 体験ガイドAI の実装の工夫、構成、評価の数字、限界をまとめています。システムの紹介は [README](../README.md) にあります。

設計の軸は「**LLM に任せる範囲を絞り、答えを機械で確かめる**」ことです。プランの中身（体験・時刻・移動時間・天気・営業期間）はコードの計画エンジンが決め、LLM は発話の読み取りと文章にする部分を担います。出てきた答えは、電話番号・施設名・出典・地域をナレッジと照合してから出します。

商業化が進んでいない自然公園で、訪れる人と体験のミスマッチを減らせるかを検証する研究用の試作です。

## 使い方の例

- 登録は呼び名だけです。招待や合言葉は要りません（`backend/app/usecases/accounts/accounts.py` の `register`。合言葉が要るのは管理者の呼び名だけです）。
- 日本語でも英語でも使えます。次のように打つと、足りない条件だけを聞き返してプランを組みます。
  - 「来週の土曜、夫婦で、温泉に入りたい」
  - 「丸池様ってどんなところ？」（出典つきで答えます）
  - プランが出たあとに「出発を 10 時にして」「お昼は別の店に」
- 応答は遅めです（後述の数字を参照）。待っている間は、画面に順番待ちの位置が出ることがあります。
- 紹介動画（英語・スマートフォン）: [Google Drive](https://drive.google.com/file/d/1-5DNfVdvvPDee5kgmBX-Xt1c-Ob-ASEg/view?usp=drive_link)

## 工夫した点

### 1. プランは計画エンジンが決め、別の検査器が再検査する

体験の候補判定（`planning/core/gates.py`）、採点（`scoring.py`）、組み立て（`assemble.py`）、日の入り・営業期間・冬期閉鎖・気象庁の警報の扱いはすべてコードです。プランの説明文もコードが書きます。組んだプランは、判定のコードを使わない別の検査器（[`verify.py`](../backend/app/usecases/planning/core/verify.py)）がデータから直接もう一度確かめ、違反があれば次点を採ります。雨のときは屋内中心に組み直します。

### 2. 答えを機械で照合し、違反は決まった手順で直す

プランを返したターンは、説明文をコードが書くので、LLM の文章の照合は要りません。通常の質問への答えは、[`answer_check/`](../backend/app/usecases/answer_check/) が、流し終えた本文を文ごとに、ツールの結果と発話に照らして確かめます。確かめるのは、電話番号、「◯名／◯人」の人数、施設名、「10月末」のような時期、位置の関係（「管理棟付近」）、地域（秋田・山形）の連絡先、山麓のプログラムの噴火警戒レベル、ナレッジ対象外の場所についての推測、「安全です」のような言い切り・断定です。出典の編・見出しも、ツールが返した資料と突き合わせます。違反はコードで書き直し、決まった直し方で直せないとき、または本文が空になったときだけ LLM に 1 回書き直させます。連絡先の持ち主の取り違え、内部 ID、英語の答えの作られた地名は、照合のあとにコードで直します。プロンプトの文言だけでは表現の規則違反が残るため、出力のあとで確実にする作りにしました。

### 3. 検索せずに答える問題を、構造で塞いだ

LLM が検索せずに事前知識で答え、もっともらしい出典を書く失敗は、プロンプトを強めても消えませんでした。そこで、ターン最初の呼び出しでツール使用を必須にしました（[`agent_graph.py`](../backend/app/usecases/chat_turn/agent_graph.py) の `tool_choice="required"`）。挨拶などは、何も検索しない `scope_note` を選べます。この変更で、ツールを使わない回答は 5 問から 0 問、根拠のない出典は 3 件から 0 件になりました（[`docs/evaluation.md`](evaluation.md) の 2.3、2026-08 の 46 問評価）。

### 4. 遅さと障害への備え

- 意図の判定は 3 秒で時間切れにし、間に合わなければ規則の結果を使います（[`intent_router.py`](../backend/app/usecases/dialogue/intent_router.py)）。
- vLLM を 2 台に振り分けます。疎通確認で健全な方だけを選び、接続エラーや 5xx のときは別の 1 台に切り替えて再試行します（[`llm_pool.py`](../backend/app/usecases/backends/llm_pool.py)）。
- 同時に生成できる数に上限を設け、超えた分は最長 180 秒の順番待ちにします。待ち位置は SSE で画面に流します（[`chat_limit.py`](../backend/app/usecases/backends/chat_limit.py)）。

### 5. テストと検査の量

- backend は 10,839 件が通過し、41 件が skip です（skip は DB を使うテストで、別に流して 41 件が通過）。frontend は 1,315 件（103 ファイル）です。いずれも 2026-12-31 の実行結果です。
- 計画エンジンの安全の不変条件は、1 年分 43,800 プランで違反 0 件です（`backend/tests/planning/engine/test_planning_invariants.py`、`-m slow`。[`docs/evaluation.md`](evaluation.md) の 2.7）。
- 層の依存規則を AST で検査するテスト（`backend/tests/architecture/test_layering.py`）と、固定プロンプトとツール定義のトークン予算のテスト（`backend/tests/architecture/test_prompt_budget.py`）があります。
- 行数は backend 本体（`backend/app/**/*.py`）が約 60,200 行、backend のテスト（`backend/tests/**/test_*.py`）が約 63,900 行です（コメント・空行を含む物理行。2026-12-31 に `cat` して `wc -l` で数えた値）。

LangGraph は、ツールを呼ぶ LLM とツール実行を回す 5 ノードの単純なループです。コードだけで返せるターン（確認、取り消し、プランの修正、移動時間の質問など）は、先に規則の表（`ROUTE`、[`entry.py`](../backend/app/usecases/chat_turn/entry.py)）で処理し、このループを通りません。

## しくみ

1 ターンの流れです。

```mermaid
flowchart LR
    U(["利用者の発話"]) --> R["規則の表 ROUTE<br>意図の判定（規則 + LLM 3 秒）を含む<br>コードだけで返せるか"]
    R -->|返せる| F
    R -->|返せない| G["LangGraph のループ<br>初回はツール必須"]
    G --> T["ツール<br>search / grep / get_forecast"]
    T --> G
    G -->|plan_day / edit_plan| P["計画エンジン<br>判定・採点・組み立て"]
    P --> V["別の検査器 verify"]
    V --> F["finish_turn<br>本文の照合・出典補正"]
    G -->|答えの文章| F
    F -->|SSE| O(["画面: プラン・地図・答え"])
```

サービスの構成です。

```mermaid
flowchart LR
    B["ブラウザ<br>React"] -->|HTTPS| N["nginx<br>画面を配信・API を中継"]
    N --> A["backend<br>FastAPI"]
    A --> L1["vLLM 1 台目<br>Qwen3.8-27B"]
    A --> L2["vLLM 2 台目"]
    A --> DB[("PostgreSQL")]
    A --> OS["OSRM<br>車・徒歩"]
    A --> ST["音声認識<br>faster-whisper"]
    A -.-> EX["外部: 気象庁の予報・警報"]
    B -.-> GS["外部: 地図（OpenFreeMap・国土地理院）<br>フォント（Google Fonts）"]
```

- OSRM は、地図に描く経路線と区間の所要時間の表示に使います。計画の移動時間は、OSRM で事前に計算した表（`chokai_knowledge/data/travel_times.json`、作成は [`scripts/build_travel_times.py`](../scripts/build_travel_times.py)）と、表にない組の直線距離からの見積もりです。実行時に OSRM を待ってプランを組むことはありません（[`usecases/geo/route_legs.py`](../backend/app/usecases/geo/route_legs.py)、[`planning/core/travel.py`](../backend/app/usecases/planning/core/travel.py)）。
- 会話の内容は外部の AI サービスに送りません。サーバーから外への通信は、気象庁の予報・警報だけです。ブラウザは、地図（OpenFreeMap、読めないときは国土地理院）とフォント（Google Fonts）を外から読みます（[`docs/development.md`](development.md)）。
- 設計の全体は [`docs/architecture.md`](architecture.md)、LLM まわりは [`docs/llm.md`](llm.md) にあります。

## 数字

| 項目 | 値 | 出どころ |
|---|---|---|
| 回答完了までの時間（Qwen3.8-27B、46 問） | 平均 25.1 秒、中央値 22.6 秒、p90 36.4 秒 | [`docs/evaluation.md`](evaluation.md) の 2.4（2026-10-09 の測定。その後は測り直していません） |
| 最初のトークンまで | 平均 16.4 秒 | 同上 |
| 獅子ヶ鼻湿原の 64 問 | 64/64、安全の問は全問正解 | [`docs/evaluation.md`](evaluation.md) の 2.6 |
| 動作確認の 46 問（ツール選択・反復・出典・該当なし・併用） | すべて 1.00。根拠のない出典 0 件 | 同上 |
| 回答 110 件を人が原文と突き合わせた監査 | 数字の誤り 0。1 回目の重大 2 件・中 7 件は解消、2 回目は軽微 4 件 | [`docs/evaluation.md`](evaluation.md) の 2.5、2.6 |
| 検索（正解の目印のある 40 問、上位 5 件） | 35/40（0.875） | 同上（2.6） |
| 知識 | 資料 15 編、体験 76 件、検索の断片（チャンク）1,574 | `chokai_knowledge/`、`GET /health` の値（2026-12-31） |

64 問と 46 問は、開発中の調整にも使った質問集です。64 問のうち 2 問は、答えを見てから採点の語を広げています（[`docs/evaluation.md`](evaluation.md) の 2.6 に記載）。ほかの評価は [`eval/README.md`](../eval/README.md) を見てください。

## 制約と分かっている限界

- 24GB の GPU が 1 枚要ります（RTX 3090 Ti で確認）。モデルの重みの事前取得と、道路データ・検索索引の構築も要ります。GPU がない環境では動かせません。
- 応答は遅めです。上の表のとおり、回答の完了まで平均 25 秒かかります。
- 発話の読み取りは、日本語と英語の規則（正規表現）と LLM の併用です。自由な言い方には、読み取れないものが残ります。読み取れなかった頼みは、反映できていない部分を伝えます。
- 評価の質問集は、開発中の調整にも使いました。獅子ヶ鼻湿原 1 か所の質問が中心で、質問文も開発者が書いています。生ログは git に入れておらず、第三者は数値を再現できません。
- 嗜好の学習は、選んだ・外した・話した内容による加重平均と規則の更新です。効果は模擬利用者での測定までで、実際の利用者の満足やミスマッチの減少は測っていません。汎用 LLM との比較結果も、このリポジトリにはありません。
- 体験の価値タグ（6 軸）は AI による付与で、人の一致率は検証していません。
- 通常の質問への答えは、流したあとに照合し、違反があれば差し替えます。差し替えの前に、未照合の文が一瞬画面に出ることがあります。
- 通常の質問への答えの中の、料金・時間・距離などの数字は、機械では照合していません。
- 同時実行の制御（利用者ごとの鍵・順番待ち）は、単一プロセスが前提です。
- 対象は日帰りです。宿泊を伴う旅行と、公園の外の地域は扱いません。

## 動かすのに要るもの

- NVIDIA GPU（VRAM 24GB）、NVIDIA Container Toolkit、Docker と Compose
- モデルの重み 4 種（LLM、埋め込み 2 種、音声認識）を、先にホストの Hugging Face キャッシュへ取得
- 道路データの変換（`make osrm-build`）と、検索索引の初回構築

手順は [`docs/development.md`](development.md) にあります。公開の手順は [`deploy/README.md`](../deploy/README.md) です。

## 技術

| | |
|---|---|
| LLM | Qwen3.8-27B（AWQ 4bit）を vLLM でローカル実行 |
| backend | Python 3.12、FastAPI、LangGraph、PostgreSQL（Alembic で移行）、SSE |
| frontend | React、TypeScript、Tailwind CSS、Leaflet と MapLibre GL（地図） |
| 検索 | 密ベクトル ruri-v3-310m と疎ベクトル bge-m3 を RRF で融合、表記どおりの全文検索（grep）を併用 |
| 経路・音声 | OSRM、faster-whisper |

## リポジトリの構成

| パス | 内容 |
|---|---|
| `backend/app/` | `routers`（API）、`usecases`（ターン制御、計画エンジン、照合）、`clients`（気象庁・OSRM）、`catalog`（検索） |
| `backend/tests/` | backend のテスト |
| `frontend/` | React の画面とテスト |
| `chokai_knowledge/` | 資料 15 編と構造化データ（体験、施設、移動時間、規則） |
| `eval/` | 評価の質問集と実行スクリプト |
| `docs/` | 設計・評価・手順書 |
| `deploy/`、`stt/`、`model-switcher/` | 公開の設定、音声認識、モデル切り替え |

## 前作

本リポジトリは、前作 [travel-ai-agent](https://github.com/ogawa-where/travel-ai-agent)（複数のサービス提供者の協力が要る旅程を組むエージェント）に続く試作です。

## データの出典

- 天気予報・警報: 気象庁
- 地図: [OpenFreeMap](https://openfreemap.org/)（© OpenMapTiles、データは OpenStreetMap contributors）、国土地理院
- 場所の検索と道のり: [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)（[ODbL](https://opendatacommons.org/licenses/odbl/1-0/)）
