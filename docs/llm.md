# LLM の構成と運用

回答を作る LLM（モデル、vLLM の起動構成、thinking の扱い、プロンプトとトークン予算）の説明と、運用上の注意です。モデルの比較の数字は [evaluation.md](evaluation.md) の §2.3・§2.4 にあります。

## 1. 使うモデル

| 用途 | モデル | 設定 |
| --- | --- | --- |
| 回答（既定・「くわしい」） | `cyankiwi/Qwen3.8-27B-AWQ-INT4`（dense 27B、AWQ INT4、重み約 21GB、Apache-2.0） | `VLLM_MODEL`、接続先は `VLLM_BASE_URL` |
| 回答（「はやい」。任意） | `cyankiwi/Qwen3.5-9B-AWQ-4bit` | `VLLM_FAST_MODEL`、接続先は `VLLM_FAST_BASE_URL` |
| 埋め込み・疎検索 | `cl-nagoya/ruri-v3-310m`・`BAAI/bge-m3` | CPU で動かし、GPU は使わない |

- GPU は 24GB（RTX 3090 Ti）1 枚です。回答用のモデルが GPU を専有します。「くわしい」と「はやい」は同時には動かせず、管理画面の切り替え（`model-switcher`）で入れ替えます（[design/model-switch-design.md](design/model-switch-design.md)、[operations.md](operations.md)）。実地実験は「くわしい」に固定します。
- 27B を既定にした理由は精度です。同じコード・ナレッジで 30B-A3B（MoE、非 thinking）と比べると、64 問の合格数、ツール選択（E1）、再検索（E3）で 27B が上回りました。代償は速度です（[evaluation.md](evaluation.md) §2.4）。
- dense 32B（AWQ）は 24GB で 12k 以上の文脈を確保できず、検索結果を載せる予算（§4.2）を満たせないため使えません。
- 旧既定の `cpatonn/Qwen3-30B-A3B-Instruct-2507-AWQ-4bit` には `VLLM_MODEL` で戻せます。戻すときは vLLM の `--tool-call-parser` を `hermes` にし、非 thinking のモデルなので `--reasoning-parser` は外します。
- 既定モデル以外の vLLM を足せます。`VLLM_EXTRA_BASE_URLS`（カンマ区切り）に「くわしい」と同じモデルのサーバを並べると、backend は会話 ID から決まるサーバ（rendezvous hashing）へ同じ会話のターンを寄せ、プレフィックスキャッシュを効かせます。寄せ先が不健全なとき、または進行中のターン数が最も空いているサーバより `VLLM_AFFINITY_MAX_LEAD`（既定 2）以上多いときは、進行中が最も少ない健全なサーバへ逃がします（ログ「LLM 台の寄せを外す」、記録の host で追えます）。`VLLM_AFFINITY_ENABLED=false` で寄せを切れます。会話 ID が無い呼び出しは進行中が最も少ないサーバへ振り分けます。接続できない・5xx のときは別のサーバで再試行します（`backend/app/usecases/backends/llm_pool.py`）。

## 2. vLLM の起動構成

`compose.yaml` の `vllm` サービスです（イメージは `vllm/vllm-openai:v0.26.0`）。

| 引数 | 値 | 理由 |
| --- | --- | --- |
| `--max-model-len` | 16384 | backend の文脈予算（§4.2）と同じ前提 |
| `--gpu-memory-utilization` | 0.95 | 重み 21GB の残りで KV キャッシュを確保する |
| `--kv-cache-dtype fp8`・`--max-num-seqs 4` | | 16k の文脈を 24GB に載せる（KV は約 23,400 トークン） |
| `--language-model-only` | | 視覚エンコーダを載せない（本システムは文字だけ） |
| `--enable-prefix-caching` | | 同じターンの 2 回目以降の呼び出しで、共通の前置き（ツール定義・指示文・履歴）を読み直さない。このモデルの種類では v0.26 の既定が無効なので明示する |
| `--reasoning-parser qwen3` | | テンプレートが `<think>` を開くため必須。無いと推論が本文に混ざる |
| `--enable-auto-tool-choice`・`--tool-call-parser qwen3_coder` | | Qwen3.5 以降の tool_call 形式。`hermes` では解析できない |

- `--enforce-eager` は付けません。CUDA グラフ（約 0.48GiB）を有効にしても 16k を保てます。
- 環境変数 `VLLM_USE_FLASHINFER_SAMPLER=0` で FlashInfer のサンプラを使わず、起動時の JIT と精度差を避けます。モデルの重みはホストの Hugging Face キャッシュ（`HF_CACHE_DIR`）を共有します。
- ポートは `127.0.0.1:8000` にだけ公開します（ホストからの `make eval` が使います）。
- ロードに数分かかります。ヘルスチェックの `start_period` は 600 秒です。
- 「はやい」の `vllm-fast` は profile `fast` のサービスで、同じホストポートと GPU を共有します。`--gpu-memory-utilization` は 0.90 です。

## 3. thinking の扱い

Qwen3.8 は thinking が既定で ON です。backend はリクエストごとに `chat_template_kwargs.enable_thinking=false` を送ります（`LLM_ENABLE_THINKING`、既定 false。`backend/app/usecases/chat_turn/llm_factory.py`）。

- thinking を ON にすると推論トークンが `llm_max_tokens`（1536）を使い切り、本文が空のまま終わることがありました。OFF のほうが速く、正解も多くなりました。
- ON にする場合は `LLM_MAX_TOKENS` も上げます。`LLM_REASONING_EFFORT`（`xhigh`・`medium`・`low`）は ON のときだけ送ります。
- 本文が空のままターンが終わったときは、定型文（`answer.empty`）を返し、会話が無言で止まらないようにします（`chat_turn/finalize.py`）。
- 実装はどちらの形式でも安全です。`AnswerStreamer`（`chat_turn/answer_stream.py`）は、`--reasoning-parser` が分離する `reasoning_content` を本文として扱わず、本文に `<think>…</think>` が混ざる構成でもタグの内側を落とします。モデルを thinking のあるものへ替えても、ストリームの実装は変えなくて済みます。

サンプリングは温度 0.2（接地を優先する低温）、`top_p` 0.8、`top_k` 20 です（Qwen3.8 のモデルカードの非 thinking の推奨値に合わせました）。`presence_penalty` はカードの推奨が 1.5 ですが、言語が混ざる副作用が記載されているため既定 0 です（`LLM_PRESENCE_PENALTY`）。

## 4. プロンプトとトークン予算

### 4.1 プロンプト

システムプロンプトは `backend/app/usecases/prompts/system.py` が組み立てます。

- ツールの使い分け（`grep_knowledge` は連絡先・所在地・開館時間・入館料と正式名称、`search_knowledge` は理由・仕組み・条件・料金・期間、`scope_note` は挨拶・雑談・無関係な話題、天気は `get_forecast`、プランは `plan_day`、プラン表示中の直しは `edit_plan`）と、進め方を書きます。
- 回答の絶対規則は、出典（「編名 > 見出し」）を添えること、ナレッジに無いことは「手元の資料では確認できませんでした」と言うこと、質問の対象がナレッジに無いとき別の対象で答えないこと、成立可否を断定しないこと、料金・期間・運行日に年度の注記を添えること、禁止表現、変動する情報は一次情報の確認を促すことです。
- 目次ツールを持たない代わりに、ナレッジの目次を静的に埋め込みます。
- プランの説明文は LLM に書かせません（システムが書いて表示します）。プランの状態があるときは、末尾に「現在のプラン」（約 210 トークン）を足します。
- 質問と同じ言語で答えます。

未検索のまま事前知識で答え、それらしい出典を書く失敗は、文言を強めても消えませんでした。そのため構造で塞いでいます。ターンの最初の呼び出しだけ `tool_choice="required"` にし（`FORCE_FIRST_TOOL_CALL`、既定 true）、ツールを 1 回も呼ばずに本文を書き始められなくします。挨拶や範囲外の逃げ道が `scope_note` です。どのツールをどう束ねて呼ぶかは、状態（予算の枯渇・先行検索済み・プラン後）、質問・安全・天気、プランの有無と発話の種類の順に `chat_turn/model_choice.py` の `model_for` が決めます。効果は [evaluation.md](evaluation.md) §2.3 です。

### 4.2 トークン予算

文脈は 16384 トークンです。

| 内訳 | 大きさ |
| --- | --- |
| システムプロンプト＋ツール定義（常に積む） | 約 6.4k トークン（`backend/tests/architecture/test_prompt_budget.py` の `PROMPT_TOKEN_BUDGET` = 6400 で守る） |
| 同一ターンのツール結果の累積 | 9500 字まで（`TURN_CONTEXT_BUDGET_CHARS`。`CONTEXT_CHAR_BUDGET` でも上書きできる）。1 回の結果は 6000 字まで |
| 履歴 | 上の残り（約 1.7k トークン） |
| 出力 | `LLM_MAX_TOKENS` = 1536 |

- 入力と出力の合計が `--max-model-len` を超えると vLLM は HTTP 400 を返し、応答が空になります。予算の字数は、プロンプト・ツール定義・現在のプランの固定分（6.3〜6.5k トークン）に、最大の履歴と出力枠を足しても 16384 を超えないように決めています。プロンプトやツール定義を増やすときは、同じテストで固定分の大きさを確かめます。
- 1 ターンのツール呼び出しは `LOOP_MAX_TOOL_CALLS`（既定 6）までです。ツール結果の `budget_remaining` が 0 に近づくと、検索をやめて手元の情報で答えさせます。
- 検索の対象は、`corpus_file_pattern` が決める 01〜12 編と 15 編です（`backend/app/core/settings.py`）。

### 4.3 回答の流し方と後処理

- 本文はトークンごとに流しますが、生成の先頭 48 字（`STREAM_TOKEN_GRACE_CHARS`）は保留します。その間に tool_call が現れた生成は、本文を 1 文字も流さずに破棄します。モデルが `<tool_call>` の開始タグを欠いた出力をして、tool_call の JSON（`{"name": …` や `</tool_call>`）が本文に漏れた場合も、この猶予窓の中で見つけて捨てます（50 ターンに 1 回未満の稀な事象です）。
- 流し終えた本文は機械的に照合し、違反があれば LLM で 1 回だけ書き直して SSE の `answer_replace` で差し替えます（`ANSWER_CHECK_ENABLED`、書き直しは温度 0・出力 700 トークン・30 秒まで）。「確認できませんでした」と述べた本文は、話題の語でコードが 1 回だけ裏取りします（`ABSENCE_RECHECK_ENABLED`）。
- 回答のほかに、短い意図判定（温度 0・出力 64 トークン・3 秒、JSON スキーマ指定。失敗したときは規則による判定のまま）と、聞き取りの質問文の生成（6 秒まで）にも同じ LLM を使います。

### 4.4 呼び出しごとの使用量の記録

LLM を 1 回呼ぶごとに、数字だけを記録します（発話・回答の本文は入れません）。`LLM_USAGE_LOG_ENABLED`（既定 true）で切れます。

| 項目 | 意味 |
|---|---|
| `purpose` | 用途。`agent`（回答・雑談・書き直しの再生成など。ツールの有無は `tools` で見分ける）・`intent`・`rewrite`・`writer`・`title` |
| `tools` | その呼び出しに束ねたツール名の並び（束ねていなければ空） |
| `prompt_tokens`・`completion_tokens` | サーバーが返した入力・出力のトークン数 |
| `cached_tokens` | プレフィックスキャッシュに命中した入力のトークン数。サーバーが返さないときは null |
| `ttft_ms`・`total_ms` | 最初のチャンクまでと全体の時間（ミリ秒）。流さない呼び出しの `ttft_ms` は null |
| `host` | 使った台のホスト名 |

- 1 回ごとにログへ 1 行（`LLM call conversation_id=… purpose=… tools=…`）出し、ターンの終わりに assistant の `messages.meta.llm_calls` へ配列で残します。DB のスキーマは変わりません。
- `meta.llm_calls` は会話の取得（`GET /conversations/{id}`）では返しません（台の名前を画面へ出さないため）。実験データの書き出しは項目を選んで出すので含まれません。
- 流す呼び出しには `stream_options.include_usage` を付けます。`cached_tokens` は vLLM の起動引数に `--enable-prompt-tokens-details` が無いと返りません（v0.26.0 のソースで確認）。
- 同じ会話を決めた順に流して表にするには `eval/usage_replay.py`（同時 1 本。DB は使わず、LLM だけ実サーバーへ送る）を使います。

```bash
VLLM_BASE_URL=http://HOST:8000/v1 EMBED_DEVICE=cpu backend/.venv/bin/python eval/usage_replay.py --run-name base
```

`eval/results/usage-<名前>.json`・`.md` に、呼び出しごとの表（用途・ツールの集合・入力・命中・TTFT・所要）と、命中率・TTFT の中央値、会話ごとの台が出ます。vLLM の `/metrics` に届くときは、呼び出しの前後の `vllm:prefix_cache_queries`・`vllm:prefix_cache_hits` の差分（同時 1 本ならその呼び出しの分）も添えます。`--ids` で会話を選べます（既定は 5 本）。キャッシュの刻みと `cached_tokens` の出方を確かめる短い試験は `eval/cache_probe.py HOST:8000/v1` です。

## 5. 運用の注意

- 入力が長いと 400 になります（§4.2）。モデルやプロンプトを替えたときは `make eval`（例: `make eval RUN=v9`。vLLM はコンテナのものを使います）で 46 問を回し、空の応答やエラーが出ないことを確かめます。数字の読み方は [evaluation.md](evaluation.md) です。
- tool_call のパーサーはモデルの形式に合わせます（Qwen3.5 以降は `qwen3_coder`、Qwen3 は `hermes`）。合わないと、ツールが呼べず本文に JSON が出ます。
- 「はやい」が動いている間は、全体の `docker compose up -d`（`make up`）をしません。「くわしい」も起きて GPU を取り合います。サービス名を指定して更新します（[operations.md](operations.md)）。
- 切り替え中は、チャットが「いまモデルを切り替えています」を返し、全員の会話が止まります。
- vLLM に届かないときは、チャットが `llm_unreachable` を返します。コンテナが healthy になるまで待ちます。
- 複数のサーバを並べているとき、同時に処理できるチャットの数は健全なサーバ数に比例します。順番待ちが長いときはサーバの死活確認と `VLLM_EXTRA_BASE_URLS` を確かめます（[operations.md](operations.md)）。
