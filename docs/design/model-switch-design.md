# モデル切り替えの設計

管理者が、システム全体の LLM を「くわしく」と「はやい」の2つの間で切り替えます。実装は `backend/app/usecases/backends/llm_profile.py`、`model-switcher/`、`GET/POST /admin/model` です。操作の手順は `docs/operations.md`「管理画面とモデルの切り替え」にあります。

## 1. 目的と位置づけ

- 速さとくわしさのどちらを取るかを、管理者が切り替えられるようにします。開発と国際発表のデモで使います
- 実地実験は既定の「くわしく」に固定します。切り替えは管理者だけが、全体に対して行います
- 利用者には、入力欄に今のモデルを示す読み取り専用の `GET /model` だけを出します。利用者ごと・会話ごとの選択は設けません。GPU 1枚では 27B と軽いモデルが同居できず、会話ごとの即時の切り替えは同時利用と両立しないためです。両立させるなら GPU をもう1枚（または 24GB 以上の別機）足し、`base_url` を別 GPU の vLLM に向けます
- 本研究が埋めるのは、会話での提案が「XX に行きたい」に応えられないという穴（提案から始める対話・`plan_day` の構造化引数・ナレッジに根拠を持つ答え）です。モデルを軽くしてもこの部分を壊さないことを、軽いモデルの合格条件にします（§5）

## 2. 選択肢

| キー | 表示 | 中身 | compose のサービス |
| --- | --- | --- | --- |
| `detailed`（既定） | くわしく | `cyankiwi/Qwen3.8-27B-AWQ-INT4` | `vllm` |
| `fast` | はやい | `cyankiwi/Qwen3.5-9B-AWQ-4bit` | `vllm-fast`（profile `fast`） |

サンプリング・`enable_thinking=false`・parser（`qwen3` / `qwen3_coder`）・チャットテンプレートは共通です。

## 3. 仕組み

- **compose**：`vllm`（くわしく）と `vllm-fast`（はやい）を定義します。はやいは `--gpu-memory-utilization 0.90`・16k context で、ホストの `127.0.0.1:8000` は両方が公開します（片方しか動きません）。初回だけ `make fast-create`（= `docker compose --profile fast create vllm-fast`）でコンテナを作ります。
- **model-switcher**：標準ライブラリだけの小さな Python です。`POST /switch {target}` で、動いている方を止め（`stop?t=30`）、目的の方を起こし、`/health` と `/v1/models` が通るまで待ちます（上限 840 秒、`SWITCH_TIMEOUT_S`）。失敗したら目的の方を止めて元の方を起こし直します。`GET /status` は両方の Running と最後の切り替えを返します。切り替え中の再要求は 409 です。
- **backend**：どちらが動いているかを DB の `app_settings`（`llm_profile`）に持ち、`build_llm` などがその base_url / model を使います。管理画面の `POST /admin/model` が switcher を呼び、状態は `GET /admin/model` で取ります。切り替え中の `/chat` は 503「いまモデルを切り替えています。少し待ってからもう一度送ってください。」を返します。各 assistant の `messages.meta` に `llm_profile`・`llm_model` を書き、実験の書き出しにも同じ欄があります。
- **運用上の注意**：はやいが動いている間に全体の `docker compose up -d` をすると 27B も起きて GPU を取り合うため、サービス名を指定します。backend の `depends_on` から vllm を外しているのもこのためです。

### 3.1 Docker ソケットの危険と、ここで受け入れる理由

`/var/run/docker.sock` を渡したコンテナは、ホストの root と同じことができます（任意のコンテナを特権で起こし、ホストのファイルを書ける）。それでも受け入れる理由と、狭める手当てです。

1. **届く経路が内部だけ**：switcher はポートを公開しません。compose の既定ネットワークの中で、backend だけが呼びます。ホストの外からも、ブラウザからも直接は届きません。
2. **できることを固定**：Docker API で呼ぶのは「許可リストの2つのコンテナ（chokai-vllm / chokai-vllm-fast）の json・start・stop」だけです。コンテナ名・操作は外からの入力をパスに埋め込みません。許可リストは環境変数で広げられません。作成・exec・イメージの取得の関数は持ちません。
3. **呼び出しの前に管理者の確認**：backend の `/admin/model` は「パスワードを通した管理者のセッション」だけが呼べます。
4. **増える危険が小さい**：switcher に届くのは backend を乗っ取った攻撃者だけで、その時点で DB（実験データ）はすでに読めます。増分は「ホストの root 相当」ですが、研究室の1台・公開は研究期間だけ・利用者は招待した人という前提で受け入れます。
5. **公開前の代案**：外に公開する本番では、ソケットの代わりに docker-socket-proxy（start/stop/inspect だけ許す）か、ホスト側の systemd のユニットを sudoers で限定して呼ぶ方式に替えます。

## 4. 範囲外

- クラウド API を中身にすること（ChatGPT との比較が濁るため）。デモで使うなら別のプロファイルにし、画面に明記します
- thinking の ON、プロンプトのモデル別の作り分け

## 5. 候補モデルの評価

別のモデルを「はやい」に使う前に、次の手順で評価します。結果は `eval/results/model-switch-<key>.md` に残します。

vLLM を止めて候補を同じイメージで起動します（例：Qwen3.5-9B）。

```bash
docker compose stop vllm
docker run --rm --gpus all --ipc host -p 127.0.0.1:8000:8000 -v $HOME/.cache/huggingface:/root/.cache/huggingface \
  vllm/vllm-openai:v0.26.0 cyankiwi/Qwen3.5-9B-AWQ-4bit --max-model-len 16384 --gpu-memory-utilization 0.90 \
  --kv-cache-dtype fp8 --max-num-seqs 4 --language-model-only --reasoning-parser qwen3 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder --port 8000
export VLLM_BASE_URL=http://localhost:8000/v1 VLLM_MODEL=cyankiwi/Qwen3.5-9B-AWQ-4bit EMBED_DEVICE=cpu
backend/.venv/bin/python eval/e2e_runner.py --run-name ms-fast-46            # 46問：E1/E3/E4a-c/E5、aux.mean_elapsed_s
backend/.venv/bin/python eval/shishigahana_eval.py --run-name ms-fast-64 --note "Qwen3.5-9B AWQ"   # 64問
backend/.venv/bin/python eval/dialogue_runner.py --runs 1 --tags safety,english,plan_op,first_turn --run-name ms-fast-dlg
backend/.venv/bin/python eval/dialogue_runner.py --runs 3 --tags safety --run-name ms-fast-safety  # 安全は3回とも
```

- Llama 系は `--tool-call-parser llama3_json`、Nemotron-JP は NVIDIA の手順のプラグインと `--quantization fp8` を使い、`--language-model-only` は外します
- 基準線は同じ日に 27B で同じコマンド（`--run-name ms-detailed-*`）を流します。速さは他の負荷が無い状態で、プランだけ／プラン＋事実／通常の質問の3種を各2回測ります
- **合格線**：E1≥0.80、E4a=1.00、E4b 4/4、E4c 0件、安全の台本 3回とも合格、64問は 27B −5問以内、通常の質問の全体 ≤8秒。`plan_day` の引数が壊れる（error イベント）なら不合格です
