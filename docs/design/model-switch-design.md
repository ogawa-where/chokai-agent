# モデル切り替えの設計

実装したのは §8（管理者が全体のモデルを切り替える。`backend/app/usecases/llm_profile.py`、`model-switcher/`、`GET/POST /admin/model`）。§1〜§5 は利用者ごとに選ばせる形を含む設計の記述で、次は実装していない。

- 利用者ごとの選択（サイドバーの「答え方」、会話ごとの `conversations.llm_profile`、`LLM_PROFILES`、`GET /llm/profiles`、`EXPERIMENT_FIXED_PROFILE`）。利用者に出すのは、入力欄に今のモデルを示す読み取り専用の `GET /model` だけ
- sleep mode による切り替え（実装は止めて起こす入れ替え）
- 任意の `fast_ja`・`fast_en`（選択肢は `detailed` と `fast` の2つ）

決めたことと未決のことは §7。

## 1. 目的と位置づけ

- 利用者が「速さ」と「くわしさ」を選べるようにする。モデル名は見せない。英語は画面の言語（既存の `users.lang`）で選ぶ
- 実地実験の群 A（研究システム）は**既定のモデルに固定**し、選択肢を出さない。切り替えは開発・国際発表のデモ用
- 本研究が埋めるのは、会話での提案が「XX に行きたい」に応えられないという穴（提案から始める対話・`plan_day` の構造化引数・ナレッジに根拠を持つ答え）。モデルを軽くしてもこの部分を壊さないことが合格の条件（§5）

## 2. 選択肢（利用者向けの表示）

| キー | 日本語の表示 | 英語の表示 | 中身（暫定） | 目安 |
| --- | --- | --- | --- | --- |
| `detailed`（既定） | くわしい — 少し待つが正確さ優先 | Detailed (recommended) | `cyankiwi/Qwen3.8-27B-AWQ-INT4` | 最初の文字 約13秒、全体 約16秒（実測） |
| `fast` | はやい — 答えが早い。説明は短め | Fast | `cyankiwi/Qwen3.5-9B-AWQ-4bit` | 全体 5〜8秒（推定、§5 で実測） |
| `fast_ja`（任意） | はやい（日本語向け） | ― | 評価で勝てば Nemotron-9B-v2-Japanese／Llama-3.1-Swallow-8B | 同上 |
| `fast_en`（任意） | ― | Fast (English) | 評価で勝てば Llama-3.1-8B-Instruct／Gemma 4 E4B | 同上 |

- 任意の2つは、§5 で言語ごとの勝者が `fast` と違ったときだけ足す。画面には言語に合う2つだけを出す（日本語画面：くわしく／はやい）
- 使えないときは選択肢を灰色にし、理由を一言（「準備中（約1分）」「いまは使えません」）。黙って別のモデルに落とさない

## 3. 画面

- サイドバーの「設定」（言語の切り替えの隣）に「答え方」の2択。新しい会話の開始時の既定もここ
- 会話の途中で変えたら次の発話から効く。会話の見出しの横に小さく「はやい」と出す（既定のときは出さない）
- 実験の参加者のアカウント（群 A）では項目そのものを出さない（`EXPERIMENT_FIXED_PROFILE=detailed`）

## 4. 仕組み

- **設定**：`LLM_PROFILES`（JSON）＝キー → `{base_url, model, enabled, label_ja, label_en}`。既定は `detailed` だけ（今と同じ動き）。サンプリング・`enable_thinking=false` は共通。parser は vLLM 側の起動引数
- **DB**：`conversations.llm_profile`（既定 `detailed`）。各 assistant の `messages.meta` に `{"llm_profile": キー, "llm_model": 実際のモデル ID}` を必ず書く（書き直し `build_rewrite_llm` も同じプロファイル）。実験の書き出しに列を足す
- **backend**：`build_llm(settings)` → `build_llm(settings, profile)`。`chat_turn` は会話のプロファイルを読む。`GET /llm/profiles` は各プロファイルの状態（ready／switching／unavailable）を返し、`/health` も全プロファイルを確かめる
- **GPU 1枚の運用**：27B と軽いモデルは同居できない。vLLM を2つ `--enable-sleep-mode` で立て、backend の小さな切り替え役が「進行中のターンが0のときだけ」片方を `/sleep?level=1`、もう片方を `/wake_up` する（`VLLM_SERVER_DEV_MODE=1` の口は compose の内側だけに開く）。sleep で 27B が 16k を保てなければ、llama-swap による入れ替え（約40秒）に切り替える。ほかの人のターンが進行中なら切り替えずに「いまは使えません」
- **GPU を足したら**：`base_url` を別 GPU の vLLM に向けるだけで、待ちのない会話ごとの切り替えになる

## 5. 評価（候補ごと。結果は `eval/results/model-switch-<key>.md`）

vLLM を止めて候補を同じイメージで起動（例：Qwen3.5-9B）：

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

- Llama 系は `--tool-call-parser llama3_json`、Nemotron-JP は NVIDIA の手順のプラグインと `--quantization fp8`、`--language-model-only` は外す
- 基準線は同じ日に 27B で同じコマンド（`--run-name ms-detailed-*`）。速さは他の負荷が無い状態で、21編 §18.2 の3種（プランだけ／プラン＋事実／通常の質問）を各2回
- **合格線**：E1≥0.80、E4a=1.00、E4b 4/4、E4c 0件、安全の台本 3回とも合格、64問は 27B −5問以内、通常の質問の全体 ≤8秒。`plan_day` の引数が壊れる（error イベント）なら不合格
- **母語話者の評価（先行研究の方式を再利用）**：法体の滝・獅子ヶ鼻湿原・象潟の3か所の案内を、各候補が本システム経由（根拠あり）で日英に生成し、順番を混ぜて提示。「表現の自然さ」「固有名詞・文化の正確さ」を 0〜4 点。日本語 5名以上・英語 2名以上（先行研究は日10・英2）。先行研究の数値（ELYZA 3.4／3.4、Llama3.1 3.5／3.0、Qwen3 の正確さ 2.7／2.5）と並べ、根拠づけで Qwen 系の固有名詞の弱さが消えるかを見る

## 6. 範囲外

- クラウド API を中身にすること（ChatGPT との比較が濁る。調査 §4）。発表のデモで使うなら別のプロファイルにし、画面に明記
- thinking の ON、プロンプトのモデル別の作り分け（必要なら評価のあとで別計画）

## 7. 決めたことと未決のこと

1. **決めた**：実地実験は 27B 固定で、切り替えは管理者が全体に対して行う（GPU 1枚では会話ごとの即時切り替えは同時利用と両立しない）。両立させるなら GPU をもう1枚（または 24GB 以上の別機）
2. **決めた**：選択肢は `detailed`（くわしい）と `fast`（はやい）の2つ。言語別の軽いモデル（`fast_ja`・`fast_en`）は足していない
3. **未決**：クラウド API は実験に入れない（発表のデモでも使わない）か、ラベル付きで使うか。母語話者評価の人数（日・英）と依頼先

## 8. 実装（計画42、2026-10-27）— 管理者による全体の切り替え

研究者の決定で、最初の実装は「利用者ごとの選択」ではなく**管理者が全体のモデルを切り替える**形にした（§3 の利用者向けの選択は出さない）。§4 の sleep mode ではなく、入れ替え（止めて起こす）を採った。

- **compose**：`vllm`（くわしく、`cyankiwi/Qwen3.8-27B-AWQ-INT4`）と `vllm-fast`（はやい、`cyankiwi/Qwen3.5-9B-AWQ-4bit`、profile `fast`）。parser（`qwen3` / `qwen3_coder`）・テンプレート・`enable_thinking=false` は共通。はやいは `--gpu-memory-utilization 0.90`・16k context。ホストの `127.0.0.1:8000` は両方が公開する（片方しか動かない）。初回だけ `make fast-create`（= `docker compose --profile fast create vllm-fast`）。
- **model-switcher**：標準ライブラリだけの小さな Python。`POST /switch {target}` で、動いている方を止め（`stop?t=30`）、目的の方を起こし、`/health` と `/v1/models` が通るまで待つ（上限 840 秒）。失敗すれば目的の方を止めて元の方を起こし直す。`GET /status` は両方の Running と最後の切り替え。
- **backend**：どちらが動いているかを DB の `app_settings`（`llm_profile`）に持ち、`build_llm` などがその base_url / model を使う。管理画面の `POST /admin/model` が switcher を呼ぶ。切り替え中の `/chat` は 503「いまモデルを切り替えています。少し待ってからもう一度送ってください。」。各 assistant の `meta` に `llm_profile`・`llm_model`、実験の書き出しにも同じ欄。
- **運用上の注意**：はやいが動いている間に全体の `docker compose up -d` をすると 27B も起きて GPU を取り合う（サービス名を指定する）。backend の `depends_on` から vllm を外したのはこのため。

### 8.1 Docker ソケットの危険と、ここで受け入れる理由

`/var/run/docker.sock` を渡したコンテナは、ホストの root と同じことができる（任意のコンテナを特権で起こし、ホストのファイルを書ける）。それでも受け入れる理由と、狭める手当て：

1. **届く経路が内部だけ**：switcher はポートを公開しない。compose の既定ネットワークの中で、backend だけが呼ぶ。ホストの外からも、ブラウザからも直接は届かない。
2. **できることを固定**：Docker API で呼ぶのは「許可リストの2つのコンテナ（chokai-vllm / chokai-vllm-fast）の json・start・stop」だけ。コンテナ名・操作は外からの入力をパスに埋め込まない。許可リストは環境変数で広げられない。作成・exec・イメージの取得の関数は持たない。
3. **呼び出しの前に管理者の確認**：backend の `/admin/model` は「パスワードを通した管理者のセッション」だけが呼べる。
4. **増える危険が小さい**：switcher に届くのは backend を乗っ取った攻撃者だけで、その時点で DB（実験データ）はすでに読める。増分は「ホストの root 相当」だが、これは研究室の1台・公開は研究期間だけ・利用者は招待した人という前提で受け入れる。
5. **公開前の代案**：外に公開する本番では、ソケットの代わりに docker-socket-proxy（start/stop/inspect だけ許す）か、ホスト側の systemd のユニットを sudoers で限定して呼ぶ方式に替える。
