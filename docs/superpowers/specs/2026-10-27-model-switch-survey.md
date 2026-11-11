# モデル切り替えの調査（2026-10-27）

- 目的：研究者の要望「軽いモデルや英語に強いモデルなどでモデルを変更できる機能」の前に、2026年10月時点の公開モデルと、RTX 3090 Ti（24GB）1枚での実現性を確かめる
- 前提：vLLM v0.26.0、tool calling（`search_knowledge`・`plan_day` の構造化引数）、固定のプロンプト＋ツール定義 ≈6,379トークン、文脈 16k、同時 4 本、thinking は切る
- 設計は `2026-10-27-model-switch-design.md`。数値の出典は各行の URL（閲覧 2026-10-27）。**tok/s は推定と明記したもの以外は未測定**

## 1. 結論（先に）

1. **重い・英語の枠は今の Qwen3.8-27B のままでよい。**英語でも最上位級（IFBench 79.5、GPQA Diamond 89.2。[HF カード](https://huggingface.co/Qwen/Qwen3.8-27B)）。英語用に別の重いモデルを置く理由は見つからない
2. **軽い枠の第1候補は Qwen3.5-9B（AWQ 4bit）。**同じ parser（`qwen3_coder`）・同じテンプレート・同じ `enable_thinking=false` で動くので backend の変更が要らない
3. **24GB 1枚では 27B と軽いモデルを同時に載せられない**（§4）。「会話ごとに切り替える」は、1枚のままなら入れ替え（数十秒の停止）になる。同時に載せるなら軽いモデル同士だけ
4. **先行研究（Takahashi et al., 2025）は日本語に ELYZA-Llama3、英語に Llama3.1 を推す**が、検索の根拠なしの生成文の評価で、tool calling は見ていない。ELYZA-JP-8B は文脈 8k で本システムの固定分（6.4k）＋履歴が入らない（§3）

## 2. 公開モデルの動向（2026-10 時点、24GB 1枚の観点）

| 系列 | 主な公開（日付） | 24GB 1枚 | 出典 |
| --- | --- | --- | --- |
| Qwen3.8 | 27B dense（2026-08-14）、2.4T-A95B（08-12）。**小型の 3.8 は未公開** | 27B のみ○ | [Qwen3.8 README](https://raw.githubusercontent.com/QwenLM/Qwen3.8/main/README.md) |
| Qwen3.6 | 35B-A3B（04-16）、27B（04-22） | 35B-A3B の AWQ は 24.97GB で×、27B は○ | 同上、HF API |
| Qwen3.5 | 9B・4B・2B・0.8B（03-02）、27B・35B-A3B・122B-A10B（02-24） | 9B・4B は余裕 | 同上 |
| Gemma 4 | E2B・E4B・12B・26B-A4B（MoE）・31B（dense）。Apache-2.0、tool use 対応 | 26B-A4B AWQ 17.2GB、31B は AWQ で可 | [HF カード](https://huggingface.co/google/Gemma-4-31B)、[gizmodo 2026-05](https://www.gizmodo.jp/2026/05/google_gemma_4_series.html) |
| Llama | 4 Scout（109B MoE、2025-04）、Muse Spark Open 816B-A42B（2026-09〜10） | × | HF API、[LLM Daily 10-25](https://buttondown.com/agent-k/archive/llm-daily-october-25-2026) |
| Mistral | Small 4 = 119B MoE（2026-03、vLLM は独自イメージ推奨）、Ministral-3 3B/8B/14B（2025-10） | Small 4 ×、Ministral ○ | [HF](https://huggingface.co/unsloth/Mistral-Small-4-119B-2603) |
| 大型（DeepSeek V4.1、Kimi K3.1、GLM-5.3 等） | 2026-09〜10 | × | [LLM Daily](https://buttondown.com/agent-k/archive/llm-daily-october-25-2026) |
| Phi | Phi-5 の公開は確認できず（Phi-4 系のみ） | ― | HF API 検索 |

**要点：**24GB 1枚に載る新しいモデルは 2026-04 以降ほぼ出ていない（新作は MoE の大型化）。軽い枠は 2026-03 の Qwen3.5 小型と Gemma 4 小型が最新。

## 3. 候補の比較

### 3.1 軽い枠（日本語）

| 候補 | 公開 | 重み（HF の safetensors） | 指標 | tool calling（vLLM 0.26） | 判断 |
| --- | --- | --- | --- | --- | --- |
| **Qwen3.5-9B**（`cyankiwi/Qwen3.5-9B-AWQ-4bit`） | 2026-03 | 9.07GB（視覚を含む。`--language-model-only` で減る） | MMMLU 81.2、IFEval 91.5、BFCL-V4 66.1、TAU2 79.1（[カード](https://huggingface.co/Qwen/Qwen3.5-9B)） | `qwen3_coder`、今と同じ | **第1候補** |
| Qwen3.5-4B（`cyankiwi/Qwen3.5-4B-AWQ-4bit`） | 2026-03 | 4.04GB | MMMLU 76.1、IFEval 89.8、BFCL-V4 50.3 | 同上 | 予備（BFCL が低い） |
| NVIDIA-Nemotron-Nano-9B-v2-Japanese | 2026-02 | 17.8GB（BF16。`--quantization fp8` で約半分） | Nejumi 4 で 10B 以下 1位、JCommonsenseQA 91.2（[classmethod](https://dev.classmethod.jp/articles/nemotron-9b-v2-japanese-handson)、[lilting 2026-04](https://lilting.ch/en/articles/japanese-llm-options-compared)） | `nemotron_json`＋**外部プラグイン**、`--trust-remote-code`（[NVIDIA blog 2026-03](https://developer.nvidia.com/ja-jp/blog/nemotron-nano-9b-v2-japanese-inference-tutorial)） | 日本語の対抗馬。NVIDIA Open Model License、Mamba 混成 |
| Qwen3-Swallow-8B-RL-v0.2 | 2026-01 | 約16GB（BF16） | 日本語平均 0.557＝8B 以下の公開モデルで最高（[GIGAZINE 2026-02-24](https://gigazine.net/news/20260224-gptoss-qwen3-swallow-japanese-ai/)） | Qwen3 系（`hermes`）。推論型 | 候補。thinking 前提の調整が要る |
| Llama-3.1-Swallow-8B-Instruct-v0.5 | 2025-06 | 約16GB（BF16） | Swallow 系の日本語強化 | `llama3_json`。関数呼び出しの学習は未確認 | 先行研究の ELYZA の後継として比較 |
| Llama-3-ELYZA-JP-8B | 2024-06 | 約16GB | 先行研究で日本語最良（下表） | 学習なし。**文脈 8k** | **不可**（固定 6.4k＋出力 1.5k で溢れる） |
| llm-jp-4.1-8b-thinking | 2026-09 | ― | LLM-jp-4 32B-A3B が MT-Bench JA 7.82（[lilting](https://lilting.ch/en/articles/japanese-llm-options-compared)） | 未確認 | 見送り（thinking 専用） |

### 3.2 軽い枠（英語）・重い枠

| 候補 | 重み | 指標 | 判断 |
| --- | --- | --- | --- |
| Qwen3.5-9B（上と同じ） | 9.07GB | MMMLU 81.2、WMT24++ 72.6 | 英語の軽い枠も兼ねる第1候補 |
| Llama-3.1-8B-Instruct（`hugging-quants/...-AWQ-INT4`） | 約5.7GB | 先行研究で英語最良（下表）。2024 年の世代 | 比較候補（`llama3_json`） |
| Gemma 4 E4B | 16GB（BF16、8B 相当） | MMMLU 76.6、TAU2 42.2、MMLU-Pro 69.4（[カード](https://huggingface.co/google/Gemma-4-31B)） | 比較候補。vLLM の parser 名は要確認 |
| **Qwen3.8-27B（現行）** | 21.0GB（言語部 18.37GiB 実測） | IFBench 79.5、GPQA-D 89.2 | **重い枠（日英とも）** |
| Gemma 4 26B-A4B（`cyankiwi/...-AWQ-4bit`） | 17.2GB | MMMLU 86.3、TAU2 68.2（活性 3.8B で速い） | 「速くてそこそこ」の代案。27B と同居不可 |

**日本語の総合順位（Nejumi 4・Swallow リーダーボード）は表を取得できなかった**（W&B は表が描画されず、Swallow のページは 404）。採用前に [Nejumi 4](https://wandb.ai/llm-leaderboard/nejumi-leaderboard4/reports/Nejumi-LLM-Leaderboaed-4--VmlldzoxNDQyMzkxMA) を手で確認すること。最終判断は §6 の実測で行う。

### 3.3 先行研究（Takahashi et al., 2025, SEA preliminary draft (lab internal)）

`docs/research/prior/2025-Takahashi-SEA-preliminary-draft.pdf`（要約 `docs/research/prior/README.md`）。同じ研究室（秋田県立大学）・同じ鳥海国定公園。8B・Q4_K_M（Ollama）の4モデルで法体の滝の案内文を生成し、母語話者（日10・英2・中2名）が 0〜4 点で採点。

| 言語 | 最良（自然さ／固有名詞・文化の正確さ） | Qwen3 の正確さ |
| --- | --- | --- |
| 日本語 | ELYZA-Llama3（3.4／3.4） | 2.7（自然さは2位） |
| 英語 | Llama3.1（3.5／3.0） | 2.5 |
| 中国語 | Qwen3（3.5／3.0） | ― |

読み方：(1) 日本語強化の軽いモデルは「はやい（日本語）」の有力候補、(2) 英語の軽い枠は Llama 系を比べる価値がある、(3) Qwen3 の弱点は**根拠なしの生成での固有名詞の作話**（名前の由来の作話、「〜かもしれない」）。本システムは名前と事実をナレッジから引き、照合（21編 §17、計画23）で根拠の無い語を外すので、この差は縮む可能性がある——ただし未検証。英語の評価者は2名で、差は参考程度。DeepSeek-r1 は機能せず、ELYZA は中国語の指示に英語で答えた。

## 4. この GPU での実現性

**実測（`docker logs chokai-vllm`、2026-10-12 起動）：**27B は重み 18.37GiB＋活性 0.36＋CUDA グラフ 0.48＋KV 3.05GiB（73,728 トークン）＝約 22.3GiB。空きは約 1.2GiB。起動は**約 38 秒**（コンテナ開始 11:29:00 → startup complete 11:29:38。重みが OS のページキャッシュにある場合。RAM 125GB）。

KV の大きさ（fp8、1 トークンあたり＝2×全注意層×KV ヘッド×次元）：Qwen3.5/3.8 は 4 層に 1 層だけが全注意（Gated DeltaNet 混成）なので小さい。

| モデル | 全注意層×KVヘッド×次元 | 1トークン | 16k×4本 |
| --- | --- | --- | --- |
| Qwen3.8-27B | 16×4×256 | 32KiB | 2.0GiB |
| Qwen3.5-9B / 4B | 8×4×256 | 16KiB | 1.0GiB（＋線形注意の状態 少量） |
| Llama-3.1-8B 系 | 32×8×128 | 64KiB | 4.0GiB（2本なら 2.0GiB） |

| 方式 | 中身 | 判定 |
| --- | --- | --- |
| (a) 入れ替え（別コンテナを止めて起動） | 停止〜応答再開 約40秒〜（初回のディスク読みは数分）。**その間は全員の会話が止まる**。同時に1モデル | 発表・デモ用なら可。実地実験中は不可 |
| (a′) vLLM sleep mode | `--enable-sleep-mode`、`POST /sleep?level=1` で重みを CPU RAM へ、`/wake_up` で戻す。`VLLM_SERVER_DEV_MODE=1` が要り、利用者に晒さない（[vLLM docs](https://docs.vllm.ai/en/latest/features/sleep_mode.html)）。眠っている側も CUDA 文脈・グラフを GPU に残すので、27B の 0.95 と共存できるかは**要実験** | (a) の待ちを数秒に縮められる可能性。まず試す |
| (b) 同居 | 27B＋何か：不可（空き 1.2GiB）。軽いモデル同士：Qwen3.5-9B（〜9GB）＋8B AWQ（〜6GB）＋KV 各1〜2GiB＋プロセスごとの固定分 約1.5GiB ≒ 20GB で可（`--gpu-memory-utilization` を 0.45／0.40 等に分け、順に起動） | 「軽い組」なら可。27B を外すことになる |
| (c) クラウド API | 1ターン≈入力 25k・出力 1k トークン（LLM 呼び出し 2〜3 回）として：Claude Haiku 5.5（$0.10／$0.50 per MTok）≈$0.003、Gemini 3.8 Flash（$0.75／$3.75）≈$0.022、Claude Sonnet 5.5（$2／$10）≈$0.058（[Anthropic](https://platform.claude.com/docs/en/about-claude/pricing)、[Google](https://ai.google.dev/gemini-api/docs/pricing)。OpenAI の価格表は 403 で未取得）。送るのはニックネームと会話のみ | **実験では使わない**（下記） |
| (d) 複数モデルの配信 | vLLM・SGLang・LMDeploy は 1プロセス1モデル。複数は別プロセス＋GPU 比率の分割。llama-swap は `model` 名で上流を自動で入れ替えるプロキシ（vLLM も可、`groups` で同時ロード）（[betterstack](https://betterstack.com/community/guides/ai/llama-swap/)）。Ollama は自動ロード／解放だが tool call の忠実度と速度が vLLM より劣る | 入れ替えの制御は llama-swap か backend の小さな制御で足りる |

**(c) の公平性：**比較相手は ChatGPT。研究システムの中身を GPT（や他の最先端 API）にすると、「改善はシステムの設計か、中のモデルか」が分けられず、比較が濁る。中身が GPT なら「ChatGPT＋本システム」対「ChatGPT」となり、別の問い（設計の上乗せ）に変わる。さらにオープンウェイトでローカル完結（運用費ゼロ、先行研究も同じ理由で Qwen3 を選んだ）という主張も崩れる。**群 A（研究システム）は 27B 固定、API は発表のデモ専用でラベルを付ける**のが安全。

**推定の速さ（未測定、帯域 1,008GB/s からの上限見積もり）：**生成は重みの読み出しで律速。27B（18.4GiB）は 1本 ≈40〜50 tok/s 上限、9B AWQ（言語部 約6GiB）は ≈120〜150 tok/s 上限。本システムの実測は 27B で「最初の文字まで 12.9 秒・全体 16.3 秒」（21編 §18.2）、30B-A3B（活性3B）は全体 3.4 秒（05編 §9）。9B は両者の間（全体 5〜8 秒）と見込むが §6 で測る。

## 5. 推奨構成

| 期間 | GPU の中身 | 選べるもの |
| --- | --- | --- |
| 実地実験（群 A／B） | 27B のみ（今のまま） | 切り替えは出さない。全員 27B |
| 開発・発表 | 27B と「軽い組」（Qwen3.5-9B、比較で勝てば＋Llama-3.1-8B か Nemotron-9B-JP）を sleep mode／入れ替えで交互に | 「くわしく」「はやい」×（画面の言語 日／英） |
| GPU を足した場合 | 27B 常駐＋軽い組 常駐 | 会話ごとに即時に切り替え |

**4 つの組み合わせは「速さ2段 × 画面の言語」で満たす。**英語の重い枠は 27B そのもの。言語ごとに別の軽いモデルを置くのは、§6 で日本語／英語の勝者が分かれたときだけ（同居は可能）。

## 6. 評価の手順（候補ごと、約2時間）

詳細とコマンドは設計書 §5。46問（E1/E3/E4a〜c/E5・平均所要時間）、64問（獅子ヶ鼻湿原の正答数・安全）、対話台本の部分集合（`safety,english,plan_op,first_turn`）、先行研究の母語話者評価（自然さ・固有名詞の正確さ 0〜4）を、同じ vLLM 0.26 で回す。合格線：E1≥0.80・E4a=1.00・E4b 4/4・E4c 0件・安全の台本 全合格、64問は 27B −5 問以内、通常の質問の全体時間 ≤8 秒。
