# 技術監査（2026-11-19）

鳥海国定公園の日帰りプラン相談チャット（FastAPI、LangGraph、vLLM、PostgreSQL、React/Vite）を、バックエンド、API、データベース、画面、LLM と検索、インフラと運用の 6 領域で調べた結果です。
コードの読み取りによる監査、計測、外部情報のサーベイ（2 巡）、小さな修正の試行を材料にしています。
課題は監査が付けた重大度（高・中・低）に従って載せ、優先順位はこの文書で付け直しています。
CI/CD は対象外です。設計は `docs/superpowers/specs/2026-11-18-ci-cd-design.md` にあります。

## 先に結論

利用者の安全、データの正しさ、研究データの扱いに関わるものを先に、次に障害時に困るもの、最後に保守性の順に並べています。
状態は「develop に入れた」「ブランチで判断待ち」「未着手」のいずれかです。

| 課題 | なぜ困るか | 勧める手当て | 状態 |
|---|---|---|---|
| LLM-L01 火山の現況を断定 | 発表が見つからないだけで「レベル1・警報なし」と案内していた | 2 つの JSON で確認でき、取れなければ「確認できない」 | ブランチで判断待ち（`audit/safety`） |
| BE-A01・LLM-L02 回答照合の失敗 | 照合が例外で止まると未検証の本文が残る | 照合不能を別の結果にして定型文へ差し替え | develop に入れた（記録のみ） |
| API-A02・DB-D08・FE-F01・F02 再送と中断 | 再送で発話が重複し、中断後に画面と保存状態がずれる | `client_turn_id` を一意にした表で重複排除。中断後は再取得 | ブランチで判断待ち（`audit/idempotency`） |
| DB-D02・D12・D15 書き出しの識別性 | 名前を省いても login_id と発話全文が出る | 研究用 ID へ置換し、対応表を別に保管 | ブランチで判断待ち（`audit/export-pseudonym`） |
| API-A01 呼び名だけでログイン | 名前を知る人が他人の会話を読み、消せる | 端末トークンと復元コード | 未着手 |
| DB-D01 保存の原子性 | 途中で失敗すると履歴と嗜好がずれる | `PgRepos` に短い `transaction()` を足す | 未着手 |
| INF-02 管理者パスワードの例 | `.env.example` の値のまま公開すると管理者に入れる | 例を空にし、既知の例示値なら管理者ログインを無効にして警告 | develop に入れた |
| INF-01 Docker socket | model-switcher の侵害がホストの Docker 操作に直結 | socket-proxy で 2 コンテナの start/stop だけ許可 | 未着手 |
| DB-D03・INF-03 復元手順 | 先に DB を削除するので、復元失敗で使える DB を失う | 別名 DB に復元、検査してから切替 | 未着手 |
| BE-A02・LLM-L09 同期の検索 | 回答後の裏取りの間、他の要求と切断検知が待たされる | 上限付きワーカーへ退避 | ブランチで判断待ち（`audit/offload`） |
| INF-04・LLM-L07 依存の固定 | lockfile を使わず再現できない。イメージに 1.48GB の uv キャッシュ | `uv.lock` で固定、キャッシュを残さない | 未着手 |
| BE-A03・A04・FE-F06・LLM-L12 巨大関数 | 変更で回帰が起きやすい | 先に挙動を固定し、段階的に分割 | 未着手 |

補足は 3 点です。

- BE-A01 と LLM-L02、DB-D03 と INF-03 は同じ問題を別の領域から見たものです。
- 照合の失敗は、いまは `meta.answer_check_failed` を残すだけです。利用者に届く本文の差し替えは未着手です。
- ディスクの空きが 2GB 弱（457GB 中）です。あふれると本番の PostgreSQL が止まる恐れがあります。監査の課題ではありませんが、復元の試行や Dockerfile の確認が止まった原因でもあります。

## 測った現状

数字は計測結果のとおりです。リポジトリのファイルは変更していません。

| 項目 | 値 | 補足 |
|---|---|---|
| backend のテスト | 8589 passed、14 skipped、failed 0 | 収集 8613（10 件は既定で除外）。7 分 8 秒 |
| skip の理由 | 14 件すべて `DATABASE_URL_TEST` 未設定 | `tests/test_repos_pg.py` |
| 最も遅いテスト | `test_safety_invariants_time_grid_sampled` 198 秒 | 全体の約 46%。次は 4 秒 |
| frontend のテスト | 75 ファイル、1159 件すべて成功 | 88 秒 |
| backend の行カバレッジ | 93.8%（22132/23593 行） | `test_planning_invariants.py` を除く。分岐は未計測 |
| カバレッジが低いファイル | `build_index.py` 0%、`repos_pg.py` 38%、`startup.py` 46%、`knowledge_store.py` 67%、`main.py` 69% | 20 行以上のファイルを低い順に |
| 複雑度 15 超の関数 | 56 個 | 上位は `_run_plan_edit` 234、`stream_chat_turn` 167、`apply_args` 123 |
| 100 行超の関数 | 29 個（1575 関数中） | 最長は `_run_plan_edit` の 857 行 |
| 500 行超のファイル | backend 18、frontend 7 | `plan_day.py` 3696 行、`ChatScreen.tsx` 1837 行 |
| ruff（既定の規則） | 1371 件（954 件は自動修正可） | ruff 0.17.5。`ruff format --check` は 124 ファイル中 114 に差分 |
| 型検査（backend） | pyright で 535 エラー | 設定なしの既定。`reportArgumentType` 204、`reportOptionalMemberAccess` 116 |
| 型検査（frontend） | `typecheck` のエラー 0 | `strict: true`。lint はエラー 18、警告 26（計測時点） |
| 依存の脆弱性（backend） | 8 パッケージ・39 件 | aiohttp 17、filelock 12、urllib3 3 など。accelerate は修正版なし |
| 依存の脆弱性（frontend） | `npm audit` 15 件 | critical 2、high 5、moderate 8。すべて開発・ビルド側 |
| 古い依存 | backend 約 100、frontend 25 | react 18→19、vite 6→8、typescript 5.6→7.0 など |
| OpenAPI | 36 エンドポイント、スキーマ 87 | 応答スキーマが空 17 件。422 以外のエラー応答の定義は 0 件 |
| コンテナのイメージ | chokai-backend 4.13GB（同じ内容のタグが 6 つ） | `uv pip install` の層が 3.06GB。frontend 139MB、stt 846MB |
| frontend のバンドル | maplibre-gl 1,084 kB（gzip 295 kB）、index 721 kB（gzip 223 kB） | maplibre-gl-worker 508 kB。500 kB 超の警告が出る |
| コード量 | backend/app 36310 行、frontend/src 16531 行 | tests は 39417 行と 15509 行 |
| DB | 全体 12 MB、alembic は 0004 | 使われていない索引はなし |
| コンテナのメモリ | 上限はすべて無制限 | 実測は vllm 4.47GB、stt 1.87GB、backend 1.0GB |

- API は稼働中のコンテナ内の `/openapi.json` を取得して数えました。ワーキングツリーとの差は未確認です。
- 空の応答スキーマは `/chat`、`/events`、`/admin/*`、`/conversations/{id}` の PATCH・DELETE など 17 件です。
- `/plans/saved/{id}` と `/saved-plans/{id}` が並存し、同じ PATCH が 2 つの URL にあります。
- 層分離の禁止 import は、`backend/app` 全 124 ファイルの集計で違反 0 件でした。

## 課題の一覧

ID は監査の ID に領域の頭文字を付けています。優先度は監査の重大度です。
状態の「判断待ち」はブランチに残してあり、develop には入っていません。「develop」は入れたものです。
複数の領域にまたがる課題は、それぞれの領域に載せています。

### バックエンド

| ID | 課題 | 影響 | 優先度 | 手当て | 状態 |
|---|---|---|---|---|---|
| BE-A01 | 回答照合の例外で未検証の本文が残る | 照合の失敗が利用者に区別されない | 高 | 照合不能を別の結果にして定型文へ | develop（記録のみ） |
| BE-A02 | ストリーム内の裏取り検索が同期処理 | 他の要求と切断検知が待たされる | 高 | 上限付きワーカーへ退避 | 判断待ち（`audit/offload`） |
| BE-A03 | 巨大関数に分岐と状態変更が集中 | 変更で回帰が起きやすい | 中 | 挙動を固定してから段階分割 | 未着手 |
| BE-A04 | 計画の調整と編集処理が双方向に依存 | 循環 import が顕在化し得る | 中 | 共通型を下位へ。import-linter | 未着手 |
| BE-A05 | Any、構造不明の dict、注釈欠落が多い | 変更ミスを型で検出しにくい | 中 | Protocol と TypedDict を境界から | 未着手 |
| BE-A06 | 静的検査を再現できる設定がなかった | 違反が機械的に見つからない | 中 | ruff と basedpyright の設定 | develop（設定のみ） |
| BE-A07 | 同時実行制限などがプロセスごとに独立 | 複数プロセスでは効かない | 中 | 単一プロセス前提を明記して検査 | 未着手 |
| BE-A08 | DB エンジンと切替タスクの終了処理がない | 停止時に資源が残る | 中 | lifespan で所有して dispose | 未着手 |
| BE-A09 | 数値設定の範囲を起動時に検証しない | 誤設定に実行時まで気づかない | 中 | Field で範囲を検証 | 未着手 |
| BE-A10 | 縮退経路で例外が記録されない | 障害と判定不能が区別できない | 中 | 例外を絞り、種別をログに残す | develop に入れた |
| BE-A11 | LLM 向けスキーマが二重管理でずれている | 人数の 1〜50 の制約が手書き側にない | 中 | モデルからスキーマを生成 | 未着手 |
| BE-A12 | 中継キューに上限と流量制御がない | 詰まりが生成側へ伝わらない | 中 | 容量を制限し await で待たせる | 未着手 |

### API

| ID | 課題 | 影響 | 優先度 | 手当て | 状態 |
|---|---|---|---|---|---|
| API-A01 | 一般利用者は呼び名だけで他人のセッションを取得できる | 他人の会話を読み、変更・削除できる | 高 | 端末トークンと復元コード | 未着手 |
| API-A02 | `client_turn_id` があっても `/chat` の再送を重複排除しない | 発話と会話が二重に作られる | 高 | 利用者と ID で一意にした表 | 判断待ち（`audit/idempotency`） |
| API-A03 | `/plan` の再送と古い画面の操作を識別できない | 古い画面から最新状態を上書きする | 中 | `expected_snapshot_id` を本文に置く | 未着手 |
| API-A04 | エラーの形が API と応答形式ごとに違う | 機械的な判定ができない | 中 | `code/message/field_errors` に統一 | 未着手 |
| API-A05 | `/plan` は Accept で業務エラーの HTTP 状態が変わる | SSE では 200 で始まりエラーが埋もれる | 中 | 事前検証を共通化 | 未着手 |
| API-A06 | 座標の入力制約が入口ごとに違う | 不正値を受け付ける入口がある | 中 | 制約つきの座標型を共通化 | develop に入れた |
| API-A07 | `PUT /auth/interests` が置換でなく加算 | 再送で嗜好が二重に加算される | 中 | 置換にするか POST に分ける | 未着手 |
| API-A08 | 一覧と履歴に上限と継続取得の契約がない | 履歴が増えると取得が重くなる | 中 | cursor ページング | 未着手 |
| API-A09 | 二段 nginx でクライアント IP が上書きされる | 管理者ログインの制限と記録が中継元 IP になる | 中 | 信頼する中継を限定して実 IP を復元 | 未着手 |
| API-A10 | 別オリジン想定の設定と Cookie・CORS が不整合 | 別オリジンでは認証が通らない | 中 | 同一オリジン専用に統一 | 未着手 |
| API-A11 | 出典 API が提示の nginx 設定で届かない | 出典の取得が SPA の応答になり得る | 中 | 中継を追加し到達性を検査 | 未着手 |
| API-A12 | OpenAPI と画面の型が単一の情報源でない | 契約のずれに気づきにくい | 中 | 応答を型付けして TS の型を生成 | 未着手 |
| API-A13 | `docs/04_api.md` が現行実装とずれている | 文書を信じると誤る | 中 | 文書を更新し契約テストで固定 | 未着手 |
| API-A14 | レート制限の拒否応答がアプリの体系と別 | 画面が拒否を判別しにくい | 低 | 429 と共通 JSON に揃える | 未着手 |

### データベース

| ID | 課題 | 影響 | 優先度 | 手当て | 状態 |
|---|---|---|---|---|---|
| DB-D01 | プラン・嗜好・イベント・返信が別々に確定する | 途中失敗で履歴と嗜好がずれる | 高 | 保存段階を 1 つの短いトランザクションに | 未着手 |
| DB-D02 | 名前を省いた書き出しにも呼び名と発話全文が残る | 共有した分析表から個人が分かり得る | 高 | 研究用 ID へ置換、対応表を分離 | 判断待ち（`audit/export-pseudonym`） |
| DB-D03 | 復元の妥当性を見る前に対象 DB を強制削除 | 復元失敗で使える DB を失う | 高 | 別名 DB に復元して検証後に切替 | 未着手 |
| DB-D04 | 嗜好 JSON の読み取りと全置換に競合検知がない | 同時操作で更新を失う | 中 | 行ロック（`FOR UPDATE`） | 未着手 |
| DB-D05 | 古い状態からの更新を検知しない | undo と案番号が古い状態で決まる | 中 | 基準 snapshot_id を保存時に比較 | 未着手 |
| DB-D06 | 書き出しが同一時点を保証しない | 表どうしの内容が食い違い得る | 中 | 読み取り専用の REPEATABLE READ | 未着手 |
| DB-D07 | 書き出しと保存プラン一覧に N+1 | 件数に比例してクエリが増える | 中 | 一括取得、バッチ化 | 未着手 |
| DB-D08 | `client_turn_id` 検索の索引がなく履歴取得も無制限 | 履歴が増えると遅くなる | 中 | 列または式索引、取得範囲を限定 | 判断待ち（`audit/idempotency`） |
| DB-D09 | 保存プランなどの所有者・会話の一致を DB で保証しない | 不整合な行を作り得る | 中 | 複合外部キー | 未着手 |
| DB-D10 | イベントの snapshot_id が JSON 参照 | 欠落と誤参照を検知しにくい | 中 | 任意の外部キー列と版番号 | 未着手 |
| DB-D11 | スナップショットとメッセージにプランが重複 | 履歴の読み取りが重い | 中 | 返信は参照にして展開 | 未着手 |
| DB-D12 | 論理削除後も発話と状態が残り書き出しに含まれる | 削除した会話が研究データに残る | 中 | 非表示と物理消去の方針を分ける | 判断待ち（`audit/export-pseudonym`） |
| DB-D13 | CSV に利用者入力をそのまま書く | 表計算ソフトで数式として実行され得る | 中 | 数式開始文字を無害化 | develop に入れた |
| DB-D14 | 保存プランの復元競合が未変換の例外になる | 競合時に 500 になり得る | 中 | 一意違反を 409 相当へ | 未着手 |
| DB-D15 | 書き出し CLI が DB 移行を実行し終了処理もない | 書き出しが移行を起こす | 低 | 移行と接続初期化を分離 | 判断待ち（`audit/export-pseudonym`） |

### 画面

| ID | 課題 | 影響 | 優先度 | 手当て | 状態 |
|---|---|---|---|---|---|
| FE-F01 | `/plan` の中断後、サーバーの確定状態と再同期しない | 保存された変更が画面に出ない | 高 | 中断後に会話とプランを再取得 | 判断待ち（`audit/idempotency`） |
| FE-F02 | 失敗したチャットの再送でターン ID を作り直す | 元のターンと照合できず二重になる | 高 | 元の ID を失敗状態に保持 | 判断待ち（`audit/idempotency`） |
| FE-F03 | 経路キャッシュが失敗を保持し続ける | 一度の失敗が居座る | 中 | 失敗は次の呼び出しで取り直す | develop |
| FE-F04 | 地図の遅延読み込み失敗が画面全体の障害になる | 白画面になり得る | 中 | Error Boundary と再試行 | develop |
| FE-F05 | 外部 JSON を型アサーションで受け入れる | 契約違反が実行時に素通りする | 中 | 境界でスキーマ検証 | 未着手 |
| FE-F06 | ChatScreen に責務が集中（1837 行、useState 41） | 変更の影響範囲が読めない | 中 | ターン制御を reducer へ | 未着手 |
| FE-F07 | ストリーミング描画で履歴を毎回走査 | 行数の二乗の処理が出る | 中 | 位置の集計を 1 回の走査に | develop |
| FE-F08 | 地図の更新キーが座標の内容を表さない | 同じ点数の別経路が更新されない | 中 | 座標内容を含むキー | develop |
| FE-F09 | BottomSheet のフォーカス初期化が再実行される | 入力中にフォーカスが戻る | 中 | `onClose` を ref にする | develop |
| FE-F10 | モバイルのサイドバーがフォーカスを閉じ込めない | キーボード操作で背景に出る | 中 | 共通のモーダル制御、背景を inert に | 未着手 |
| FE-F11 | `/chat` の reader を例外時に解放せず SSE 処理も二重 | 接続が残り、解析が食い違う | 中 | 共通の SSE 読み取り | develop |
| FE-F12 | 実ブラウザでの見た目を現在のテストで確認できない | レイアウトや地図の崩れを検出できない | 中 | 少数のブラウザテスト | 未着手 |
| FE-F13 | 地図の静的 import が初期読み込みから分離しきれない | 初期の読み込みが重い | 中 | `AreaMapSheet` を遅延境界へ | 未着手 |
| FE-F14 | build が型検査を含まず、型つき lint がない | 未処理の Promise などを見逃す | 中 | 型検査を build 前に、lint を警告で | develop（一部） |
| FE-F15 | 翻訳の補間引数がキーと結び付かない | 引数の欠落を検出できない | 低 | キーごとに引数を型付け | 未着手 |

### LLM と検索

| ID | 課題 | 影響 | 優先度 | 手当て | 状態 |
|---|---|---|---|---|---|
| LLM-L01 | 火山フィードに対象情報がないだけでレベル 1・警報なしと確定 | 現況を確認せずに安全と案内する | 高 | 3 状態に分け、確認できなければ不明 | 判断待ち（`audit/safety`） |
| LLM-L02 | 通常回答は検証前に表示され、検証例外時はそのまま残る | 安全に関わる誤案内が先に読まれ得る | 高 | 検証失敗時は定型文。配信前検証を検討 | develop（記録のみ） |
| LLM-L03 | 生成枠を占有するターン全体の期限がない | 待ち時間が積み重なり枠を占有する | 中 | ターン共通の期限を各段へ | 未着手 |
| LLM-L04 | 障害時の退避が「ターン最初の呼び出し」だけ | 2 回目以降は退避しない | 中 | 呼び出し単位で退避可否を決める | 未着手 |
| LLM-L05 | 検索キャッシュの識別子が不足 | モデルや設定が変わっても古い索引を使う | 中 | revision と設定を指紋に含める | 未着手 |
| LLM-L06 | 索引の全量構築と 2 モデルの準備が起動の必須経路 | 起動に 18 分かかり得る | 中 | 索引を事前に作り、起動は検証と読込のみ | 未着手 |
| LLM-L07 | Docker ビルドが lockfile を使わない | 依存が毎回変わり得る | 中 | CPU 版 torch を含め固定 | 未着手 |
| LLM-L08 | 疎検索のために学習用の依存群まで導入 | イメージが大きくなる | 中 | FlagEmbedding を外す案 | 未着手 |
| LLM-L09 | 各検索で 2 モデルを推論し、場所別検索は逐次 | 検索の遅延が重なる | 中 | 同期処理の退避と、クエリのまとめ | 判断待ち（`audit/offload`） |
| LLM-L10 | LLM と検索の各段を後から比較する記録が不足 | 遅延や失敗の原因を追えない | 中 | 段ごとの時間とトークンを保存 | 未着手 |
| LLM-L11 | コンテキスト上限を文字数で管理している | 実際のトークン上限を保証しない | 中 | tokenizer で計量 | 未着手 |
| LLM-L12 | 対話制御と計画更新が巨大モジュールと隠れた状態に跨る | 回帰を起こしやすい | 中 | 境界を固定し段階的に抽出 | 未着手 |
| LLM-L13 | 道路の移動時間を往復同一に変換する | 片道の差が計画に反映されない | 中 | 有向ペアを保持 | 未着手 |
| LLM-L14 | モデル切替が実行中のターンを待たない | 回答の途中でモデルが止まり得る | 中 | 新規受付を止め、期限付きで待つ | 未着手 |
| LLM-L15 | OSRM クライアントが同一経路でも接続と取得を繰り返す | 無駄な取得が増える | 低 | 限定キャッシュと接続の共有 | 未着手 |

### インフラと運用

| ID | 課題 | 影響 | 優先度 | 手当て | 状態 |
|---|---|---|---|---|---|
| INF-01 | model-switcher の侵害が Docker 操作権限に直結 | ホストの Docker を操作され得る | 高 | socket-proxy と専用ネットワーク | 未着手 |
| INF-02 | `.env.example` の既知の管理者パスワードが有効になる | 例の値のまま公開すると管理者に入れる | 高 | 例を空にし既知値を拒否 | develop に入れた |
| INF-03 | 復元は既存 DB を先に削除し、失敗で部分復元が残る | 使える DB を失う | 高 | 別名 DB に復元して切替（DB-D03 と同じ） | 未着手 |
| INF-04 | backend のビルドが lockfile を無視する | 再現できず、4.13GB のイメージになる | 中 | frozen インストール、キャッシュを残さない | 未着手 |
| INF-05 | DB の誤設定でも統合テストが skip で成功 | DB を試さないまま緑になる | 中 | DB 必須モード（`REQUIRE_DB=1`） | develop に入れた |
| INF-06 | commit を伴う DB テストが共有 DB の全表を消す | 同時に実行できない | 中 | 実行単位で DB を分離 | 未着手 |
| INF-07 | ブラウザ・nginx・Cookie・SSE を通す自動テストがない | 配備経路の不具合を見逃す | 中 | 少数のブラウザテスト | 未着手 |
| INF-08 | 一部のテストが書き方そのものに固定される | 正しい変更で落ちる | 中 | 動作と契約の検証へ置換 | 未着手 |
| INF-09 | 静的検査が標準の検証経路にまとまっていない | 実行を忘れる | 中 | `make check` | develop（一部） |
| INF-10 | E2E 評価は指標不合格でも終了コード 0 | 失敗に気づかない | 中 | `--strict` で非 0 | develop に入れた |
| INF-11 | 公開手順が通常設定で起動と公開確認を先に行う | 本番設定の前に公開してしまう | 中 | 初回から `PROD=1` | 未着手 |
| INF-12 | 公開 HTML を直接配る nginx に安全ヘッダがない | 外側の配信では保護が効かない | 中 | 共通ヘッダを snippet で適用 | 未着手 |
| INF-13 | メモリ・CPU・プロセス数の上限が未定義 | 1 つの暴走が同居を巻き込む | 中 | 実測に基づく上限 | 未着手 |
| INF-14 | 要求を横断するログ相関と容量管理が不足 | 障害の追跡とログの肥大 | 中 | 要求 ID、ログのサイズ・世代数 | 未着手 |
| INF-15 | frontend 更新が非原子的で旧 assets も消える | 開いたままの画面が壊れる | 中 | リリース別ディレクトリと symlink | 未着手 |

## 技術選定の見直し

サーベイの結論を、版の数字と日付は 2 巡目の確認に従って書いています。`[n]` は「出典」の番号です。
「採る」は手当ての方針として使うこと、「今は見送る」は理由があって採らないこと、「保留」は条件がそろってから決めることです。

### 1 巡目から変わった点

- **socket-proxy の許可例**：1 巡目の `SP_ALLOW_GET` の例は、`|` を括弧で包んでいないため `/version/anything` なども通ります。複数の許可は 1.12.0 以降の `SP_ALLOW_GET`、`SP_ALLOW_GET_2` … と分けて書くのが確実です。名前でコンテナを固定する書き方は、公式の例になく未検証です [52]。
- **SSE の型**：FastAPI 0.135.0 以降は、判別共用体の型注釈から OpenAPI に `itemSchema` を出します（実測）。ただし `openapi` は 3.1.0 のままで、openapi-typescript 7.13.0 は SSE の本文を `unknown` にします。手書きの `responses=` は不要になりましたが、イベントの共用体は `components.schemas` の型から TS 側で組む必要があります [13][14][15]。
- **bge-m3 の疎出力**：sentence-transformers の SparseEncoder は、bge-m3 に公式には対応していません（1 巡目は「保証なし」）。FlagEmbedding を外す案は、`sparse_linear.pt` を自前で適用する場合だけ成り立ちます [33][34]。
- **Playwright の SSE**：`route.fulfill` が全イベントを一括で配信することを公式の issue で確認しました。ストリーム本文の要望は「not planned」で閉じられ、メンテナは自前のローカルサーバーを勧めています。遅延付きの小さな偽 SSE を用意する案はこれと一致します [48][49][50]。

版などの細部も訂正しています。ty は 0.0.106（Beta）、pyrefly は 1.4.1、basedpyright は 1.40.2、import-linter は 2.17、FastAPI は 0.164.0、SQLAlchemy は 2.1.9（制約が `>=2.0` のままだと再ロックで 2.1 が入ります）です。
nginx は stable 1.30.7、mainline 1.31.9 で、1 巡目の「1.29 に固定」は実際の最新に合わせます。

### Python とバックエンド

- **ruff と basedpyright の baseline（採る）**：段階導入と既存違反の凍結ができます [1][2]。ty は baseline が Preview で Beta のため今は見送り [3]。pyrefly は有力ですが保留です [4]。
- **import-linter（採る）**：関数内 import も違反として検出されることを実測で確認しました。導入初日に違反が増えるため、`ignore_imports` で凍結します [5]。
- **巨大関数は先に挙動を固定して分割（採る）**：全面の状態機械化は書き直しになるため見送ります [6]。
- **同期検索は専用の制限つきでスレッドへ退避（採る）**：別プロセス化はモデルの二重ロードになるため見送ります [7]。
- **LLM 向けスキーマは Pydantic から生成（採る）**：小さな縮約関数を自前で書きます。vLLM が `$defs` を扱えるかは未確認です [8]。
- **エラーは RFC 9457 に自前のハンドラで統一（採る）**：ライブラリは SSE に効かず、得が小さいため見送ります [9][10]。
- **観測は自前の表で段ごとに記録（採る）**：Phoenix は UI が欲しくなったら保留、Langfuse は構成が重く見送り、OpenTelemetry の GenAI 規約は安定版がなく見送りです [37][38]。

### API と認証

- **冪等性は `client_turn_id` と専用の表で（採る）**：ヘッダ方式の draft は -08（2026-10-22、期限 2027-04-25）でまだ RFC ではないため、意味だけ合わせます。途中再開できるストリームは過剰で見送ります [11][12]。
- **`/plan` の競合は本文の `expected_snapshot_id` で（採る）**：`ETag`/`If-Match` は GET→PUT 向けでこの API の形に合わず見送ります [19]。
- **型は openapi-typescript 7.13.0 と valibot で（採る）**：実行時検証は SSE と `/plan` の境界だけに置きます。hey-api と orval は見送りです [15]。
- **CSRF は `Sec-Fetch-Site`・Origin の検証と SameSite=Lax（採る）**：トークン方式は見送りです。実装には 3 点を足します。Origin がなければ Referer を見る、`Vary: Sec-Fetch-Site, Origin` を付ける、`Origin: null` を許可しない [16]。
- **呼び名ログインは端末トークンと復元コード（採る。決定待ち）**：4 桁の合言葉は総当たりに弱く見送ります。既存参加者の移行方法が先です [17][18]。

### データベース

- **トランザクションは `PgRepos` に session を渡せる口を足す（採る）**：全面の Unit of Work への作り直しと outbox は見送ります [20]。
- **嗜好の競合は行ロック（採る）**：version 列は Core 中心の構成と合わず見送ります。AsyncSession での `with_for_update()` は公式の記述がなく未検証です [21]。
- **書き出しは読み取り専用の REPEATABLE READ で同一時点に（採る）**：`pg_export_snapshot` は見送りです [22]。
- **復元は `pg_dump -Fc` と別名 DB と `pg_restore`（採る）**：最小案は平文 SQL に `ON_ERROR_STOP` と `--single-transaction` です。PITR は過剰で見送ります [23][24]。
- **仮名化は連番の研究用 ID と別保管の対応表（採る）**：HMAC は次点で、鍵を対応表と同格に管理します。個人情報保護委員会の原文で、乱数を加えたハッシュ、対応表の安全管理、自由記述の加工の必要を確認しました [25][26]。
- **移行は expand/contract と `alembic check`（採る）**：squawk は保留です [27][28]。

### LLM と検索

- **火山は気象庁の 2 つの JSON を一次、Atom を補助（採る）**：安全側（確認できなければ不明）に倒すことが前提です。JSON を公式にどう位置づけているかは確認できず、形式が変わったら Atom に戻す備えは必須です [29][30][31][32]。
- **FlagEmbedding を外して疎重みを自前で（採る。未実施）**：3 文の実測でトークン集合は一致し、重みの最大差は 1.8e-7 でした。索引の再構築を伴うため実験後に回します [33]。
- **トークン予算は vLLM の `/tokenize`、期限は `asyncio.timeout_at`（採る）**：CVE-2025-62426 の修正状況は未確認です [35][36]。
- **索引は事前に作り、起動は検証と読込のみ（採る）**：一次の文書はなく、設計案です。
- **uv は `[tool.uv.sources]` と明示 index で CPU 版 torch を固定（採る）**：依存層は `--frozen`、最後の層は `--locked`、キャッシュは cache mount にします [39][40]。

### 画面

- **ターン制御だけ `useReducer` に切り出す（採る）**：XState と Zustand は見送り、TanStack Query は経路キャッシュに限って保留です [41]。
- **TypeScript 6 系と Tailwind 4.3 は上げる（採る）**：React 19（最新 19.3.1）と Vite 8（最新 8.3.8）は実験後の別ブランチ。TypeScript 7.0.2 は typescript-eslint 8.73.0 の peer が `<6.1` のため見送りです [42][43]。
- **型つき lint は必要な 3 規則だけ警告で（採る。develop に入れた）**：oxlint は保留、Biome は見送りです [44][45]。
- **モーダルはネイティブの `<dialog>` と inert（採る。試す段階）**：Radix は保留です。出典は二次情報で、iOS Safari の実機確認が要ります [51]。
- **実ブラウザのテストは Playwright と axe を数本（採る）**：Vitest の browser mode は代わりにならず見送りです。ブラウザの取得は圧縮で約 450MB です [48][49][50]。
- **遅延読み込みの失敗は `vite:preloadError`、Error Boundary、旧 assets の保持（採る）**：前の 2 つは develop に入れました [46][47]。

### インフラ

- **socket-proxy は wollomatic 1.13.2（採る）**：Tecnativa は名前で絞れず見送り、ホストの systemd は自作が増えるため見送りです [52][53]。
- **Compose の上限とログは `mem_limit`、`pids_limit`、`logging`（採る）**：vLLM には付けないか大きくします [54][55]。
- **ログは標準 logging の JSON と asgi-correlation-id（採る）**：structlog は見送りです [56]。
- **nginx の安全ヘッダは snippet 化（採る）**：`add_header_inherit` は 1.29.3 以上でしか使えず、Ubuntu 標準の 1.18 では snippet の再 include が確実です。CSP は先に Report-Only です [58]。
- **ベースイメージの digest 固定は保留**：更新の通知が仕組みになってからにします。Dependabot は `uv` に対応しています [57][60]。
- **配備はリリース別ディレクトリと symlink（採る）**。
- **DB テストは `REQUIRE_DB=1`（採る）**：xdist は所要時間の内訳を測ってから保留、testcontainers は見送りです [59]。

## 今夜試したこと

### (a) develop に入れたもの

develop に push 済みです（083eb3a から fe74bff）。統合後の確認結果は次のとおりです。

- `make check` は緑です（eslint エラー 0、警告 91）。
- frontend のテストは 80 ファイル 1179 件、`build` も通りました。
- backend 全体は 8648 passed、14 skipped、失敗 0 です。

- **画面の小修正 6 件**（FE-F03・F04・F07・F08・F09・F11）。テストは 80 ファイル・1179 件が成功し、`typecheck` と `build` も通りました。利用者に見える変化は次のとおりです。
  - 地図の読み込みに失敗すると「もう一度」を出し、押すと再試行します。以前は白画面か落ちていました。
  - 古い assets による読み込み失敗では、1 セッションに 1 回だけ自動で再読み込みします。
  - 同じ点数で形が違う経路を正しく描き直します。道順の取得失敗は次の呼び出しで取り直します。
  - BottomSheet の入力中に親が再描画しても、フォーカスが先頭に戻りません。
  - 検証で 1 件直しました。F08 のテストが誤りで落ちていたため修正し、座標全体のキーは再計算を避けるため `useMemo` に包みました。
- **ツールの整備**。
  - ruff は既定で違反が 0 になる規則だけを有効にしました（`E401`、`E7`、`E9`、`F401`、`F541`、`F63`、`F7`、`F82`。行長は 120）。自動修正で未使用 import を整理しています。tests の `F401` は fixture を import で持ち込むため対象外です。
  - basedpyright は `standard` で、`.basedpyright/baseline.json` つきです。対象は `app` のみで、既定では走らせません。
  - frontend に型つき lint 3 規則を警告で追加しました（`no-floating-promises` 47、`no-misused-promises` 13、`await-thenable` 3）。`build` の前に `typecheck` を入れ、`make check` を足しました。
- **eslint の既存エラー 18 件の修正**。`frontend/src/app/lib/basemap.ts` の `timer` を `const` にした変更は、地図レイヤーの追加が同期で失敗したとき未初期化の変数を参照して落ちるため、`let` に戻しました（理由つきの disable コメントあり）。この中の `no-unexpected-multiline`（`PlanItinerary.tsx:523`）は実バグの可能性が指摘されていましたが、実際に挙動が変わるかは未確認です。
- **照合の例外の記録**（BE-A01・LLM-L02）。例外時に `logger.warning`（本文は出さない）を出し、完了イベントに `meta.answer_check_failed` を付けます。本文と既存の安全注意の付き方は変わらず、画面の表示も変わりません。
- **backend の小修正 6 件**。すべて検証を通り、develop に入れました。
  - DB-D13：CSV の書き出しで、`=` `+` `-` `@` などで始まる文字列を無害化します。数値は数値のままです。原文を分析するときは先頭の `'` に注意が要ります。
  - INF-05：`REQUIRE_DB=1` のとき、DB テストの skip を失敗にします。未設定なら従来どおりです。
  - INF-10：`eval/e2e_runner.py --strict` で、未達や実行エラーがあれば終了コード 1 にします。既定は従来どおり 0 です。
  - INF-02：`.env.example` の `ADMIN_PASSPHRASE` を空にしました。旧い例示値のままなら管理者ログインを無効にして警告します。いまの本番の `.env` は旧例示値とは別の値であることを確認済みです（値は表示していません）。
  - BE-A10：意図判定と予報で握りつぶしていた例外に、型だけの warning ログを足しました。発話の本文は出さず、フォールバックの挙動は変わりません。
  - API-A06：緯度・経度の検証を共通の型にしました。chat と plan の `here` は、範囲外・NaN・Infinity で 422 になります（従来は無制約）。画面は有効な値しか送りません。
  - 検証で 1 件直しました。`test_routes.py` の import の許可リストが、schemas 間の import で落ちたため 1 行足しました。

### (b) ブランチに残して判断を待つもの

4 本ともローカルのブランチで、origin には上げていません。どれも develop（083eb3a）から分岐しており、入れるときは develop へ取り込み直します。

- **`audit/safety`（LLM-L01 火山の現況）**：「発表が見つからない」を「レベル 1・警報なし」と断定していた誤りを直します。検証済みで、2 コミットです（70e4387 断定をやめる、8acab9a 現況を気象庁の 2 つの JSON で確かめる）。backend 全体は 8623 passed、15 skipped、失敗 0、安全の不変条件（slow）は 2 passed です。
  - 状態は 3 つです。「警報あり」「警報なしを確認」「確認できない」。
  - 「警報なしを確認」になるのは、取得のエラーが 0 件、警報一覧（`bosai/volcano/data/warning.json`）に鳥海山が無い、鳥海山の現況（`warning/209.json`）がレベル 1、の 3 つがそろったときだけです。取得の失敗、HTML が返る、構造が違う、火山名が違う、日時がおかしい、などはすべて「確認できない」に倒れます。一覧か現況のどちらかが警報なら「警報あり」です。テスト 25 件で確かめました。
  - ふだんの日の表示：「気象庁の発表では、鳥海山に噴火警報は出ていません（噴火予報・噴火警戒レベル1、活火山であることに留意）。出典：気象庁ホームページ（…、取得して表示用に整理）」。英語も同じ内容です。時刻は出しません。
  - 確認できない日の表示：「火山の最新の状況は確認できませんでした。出かける前に気象庁の火山情報を確かめてください」。山頂・山域を含むプランには注意カードも付きます。レベル 2 以上でプランを止める動きは変わりません。
  - 実際に各 URL を 1 回ずつ取得し、今日の鳥海山は「警報なしを確認」になりました。
  - 外に出る通信が 2 つ増えます（どちらも気象庁）。取得は成功時 10 分、失敗時 1 分のキャッシュで、発話ごとには取りに行きません。「警報なし」は最長 10 分古い可能性があります。
  - 残る注意：この JSON は公式の API として保証されていません。構造が変わると「確認できない」に倒れます。警報一覧に鳥海山が未知のコードで載った場合は、「警報あり」ではなく「確認できない」になります。
  - 言えないのは、火山活動が静かなこと、秒単位の現況、解説情報が最近出ていないことです。
- **`audit/idempotency`（API-A02・DB-D08・FE-F01・F02）**：検証済みで、DB の移行を含みます。3 コミットです（b012093 画面の再送で同じ ID を保つ F02、13f5f05 backend と移行 0005、8002612 取り消し後の取り直し F01）。backend 全体は 8595 passed、失敗 0、frontend は 1160 件です。
  - 変わること：同じ発話の再送が二重に登録されません。応答済みの同じ ID の再送は、LLM を回さず保存済みの応答を返します。部分ユニークインデックスを 2 本足します。
  - 検証で直した欠陥：実装のままだと、LLM の失敗、通信の切断、サーバーの異常終了のあとに応答の無い発話が残り、同じ ID の再送が永久に 409 になりました。通信が切れて再送する主なケースが壊れていました。事前確認で、未応答かつその利用者が生成枠を持っていなければ生成は止まっていると見て、未応答の発話を消して取り直すようにしました。枠を持つ間だけ 409 です。単一プロセスが前提です。
  - 残っている穴：
    - プラン確定済みの取り消しターンに同じ ID を再送すると、409 のままです。画面は取り消した発話を再送しないので、実害は小さいです。
    - `turn_in_progress` の 409 の文言が辞書になく、画面には code の文字列が出ます。
    - 保存する応答の再生イベントが meta に重複して入り、会話取得の meta が増えます。
  - 移行 0005 の SQL は `alembic upgrade 0004:0005 --sql` で読んだだけです。PostgreSQL には当てていません。PG 版の契約テスト（skip の 15 件）も未実行です。
  - F01 は単独で develop に入れることも検討しましたが、見送りました。会話 ID がまだ無い新規会話の最初の発話を取り消すと、「最新の会話」を読み込むため、前の会話が開く恐れがあります。取り消すたびに画面全体が読み込み表示になり、通信に失敗すると全体のエラー表示になります。実機で見て決めます。
- **`audit/export-pseudonym`（DB-D02・D12・D15）**：書き出しの既定の列が login_id から pid（P001 など）に変わります。
  - 既定の出力に login_id と表示名は残りません。対応表 `id_map.csv` が増えます。
  - 論理削除した会話を既定で除きます（集計値が変わります）。`--include-deleted` で従来どおりです。
  - CLI は DB 移行をせず、終了時にエンジンを dispose します。未移行の DB では「接続不可」に近い紛らわしい文言で止まります。
  - `events.data` に自由文が入り得ます（質問文、選択肢のラベル、編集の要求など）。ID の置換だけでは消えません。
  - 利用者を物理削除すると後ろの pid がずれます。既存の分析スクリプトが login_id の列に依存していれば壊れます。
  - 検証で 2 件直しました。CLI が `app.crud` を直接 import していた層違反と、削除済み会話を除く契約に合わせたテストです。直した後の backend 全体は 8592 passed、15 skipped、失敗 0 でした。
  - `id_map.csv` は他の CSV と同じフォルダに出ます。共有時に混ざる恐れが残るため、別フォルダ（例 `export/<日時>/private/`）に出すことを勧めます。
- **`audit/offload`（BE-A02・LLM-L09）**：検証済みで、実モデルで計測しました。backend 全体は 8591 passed、15 skipped、失敗 0 です。
  - 条件：CPU、ruri-v3-310m、rerank なし、8 スレッド、既存の索引を読むだけです。10 クエリを逐次に流し、10 ms 間隔の heartbeat でイベントループの遅れを測りました。本番のサーバーには触れていません。
  - 変更前：検索 1 回ごとにイベントループが約 0.25〜0.3 秒止まります。
  - 変更後：遅延は最大 4〜7 ms（p95 0.5〜0.7 ms）で、検索自体は約 238 ms です（変更前は約 251〜263 ms でほぼ同じ）。
  - 同時に来た 2 本目の検索は、約 0.25 秒待ちます（直列に処理されるため）。
  - `/knowledge/section` と grep も同じ制限の列に並びます。`/knowledge/section` は検索の後ろに並ぶので、出典の本文表示が検索待ちになります。
  - 中断すると呼び出し元は即座に戻りますが、スレッドの推論は終わるまで枠を持ちます。次の検索は最大 1 検索分待ちます。
  - 未計測：GPU（本番）、rerank 有効、本物の LLM ストリーミングとの併用です。
  - 勧め：入れる。

### (c) 試せなかったこと

- **安全な復元手順の試行**：ディスクの空きが 2GB 弱のため。
- **Dockerfile の uv キャッシュの修正**：イメージに 1.48GB 残っています。`UV_NO_CACHE=1` で消せる見込みですが、ディスク不足でビルドして確かめられません。原因は、`HOME=/tmp` なのに `/root/.cache/uv` を消している点です。
- **検索インデックスの指紋に関わる変更**：再構築に 18 分かかり、本番の `.cache` を書き換えるため。
- **CI/CD**：依頼により対象外。

既知の未修正が 2 件あります。

- `eval/stage2/writer_live.py:29` で、最初の質問が既に `candidate_id` を持つと `last` が未代入のまま参照されます。
- ホストから 127.0.0.1 の 8100、8190、8000、5000、5433 に接続はできますが応答が返りません（以前から。原因は未調査で、sudo が要ります）。コンテナの中からは正常で、公開側の動作には影響していません。

## 決めてほしいこと

1. **火山の表示**（`audit/safety`）
   - 選択肢：(a) ブランチの 2 コミットとも入れる（ふだんは「気象庁の発表では…警報は出ていません」、取れない日は「確認できませんでした」）、(b) 1 つ目だけ入れる（毎日「確認できませんでした」が出る）、(c) 入れない。
   - 勧め：(a)。誤って「警報なし」になる経路は検証で見つかっていません。決めるのは、利用者に見える文言と、気象庁への通信先が 2 つ増えることです。
   - 決めないと：LLM-L01 を develop に入れられません。いまの公開側は「レベル 1」と断定する元の挙動のままです。
2. **書き出しの既定と配布済みのログ**（`audit/export-pseudonym`）
   - 選択肢：既定を pid にする、`id_map.csv` を別フォルダに出す、論理削除の会話を既定で除く。pid は登録順に振るため、利用者を物理削除すると後ろがずれます。`events.data` の自由文は、ID の置換では消えません。配布済みの `export/chokai-logs-20261116.zip` の `standard/*.csv` には login_id が入っています（表示名は入っていません）。
   - 勧め：pid を既定にし、対応表は別フォルダ（例 `export/<日時>/private/`）へ。配布済みの zip は、配布先と取り決めを確かめたうえで pid 版に作り直すかを決めます。`export/build_log_bundle.py` が pid に対応するかは未確認です。
   - 決めないと：次回の書き出しと、DB-D02・D12・D15 が止まります。
3. **再送の重複排除**（`audit/idempotency`）
   - 選択肢：実験期間中に DB の移行つきで入れる、実験の合間に入れる。
   - 勧め：バックアップを取ったうえで実験の合間に。検証は済んでいます。残る穴が 3 つあり（取り消し済みターンへの再送が 409 のまま、`turn_in_progress` の文言が辞書にない、meta が増える）、移行は実 DB に未適用です。
   - 決めないと：API-A02、DB-D08、FE-F01・F02 が止まります。
4. **呼び名ログインの扱い**（API-A01）
   - 選択肢：端末トークンと復元コードにする、呼び名のまま試作として許容する、参加者ごとの招待 URL にする。
   - 勧め：復元コード。ただし既存参加者の移行手順（管理者が一時コードを出す）を先に決めます。
   - 決めないと：次の実験の受付方法が決まりません。
5. **同期検索の退避を入れるか**（`audit/offload`）
   - 計測は済みました。変更前は検索 1 回ごとにループが約 0.25〜0.3 秒止まり、変更後は遅延が最大 4〜7 ms です。
   - 選択肢：develop に入れる、実験が終わるまで待つ。
   - 勧め：入れる。公開側への反映は実験のない時間に。
   - 決めないと：BE-A02・LLM-L09 がブランチのままです。
6. **復元手順の作り直し**（DB-D03・INF-03）
   - 選択肢：最小案（平文 SQL に `ON_ERROR_STOP` と `--single-transaction`）、推奨案（`-Fc` と別名 DB と切替）。
   - 勧め：推奨案。DB は 12 MB なので、2 倍の容量が要っても小さく済みます。
   - 決めないと：復元の試行ができず、バックアップが戻せる保証がないままです。
7. **ディスクの整理**
   - 選択肢：同じ内容の backend イメージ 6 タグを整理する、古いバックアップや書き出しを移す、uv キャッシュの修正を先に確かめる。
   - 勧め：何を消すかを研究者が決めたうえで、先に実施します。
   - 決めないと：復元の試行と Dockerfile の確認ができません。あふれると本番の PostgreSQL が止まる恐れがあります。
8. **model-switcher の隔離**（INF-01）
   - 選択肢：socket-proxy を導入する、現状の許可リスト（Python プロセス内）のままにする。
   - 勧め：実験の合間に導入します。先に switcher の実際のリクエストを proxy のログで確かめ、許可の正規表現を決めます。
   - 決めないと：Docker 操作権限の課題が残り、モデル切替が止まる恐れがあるため実験中は触れません。
9. **依存の更新の時期**
   - 選択肢：backend の脆弱性（aiohttp は 3.14.4 で修正）を実験の合間に更新する、frontend の React 19 と Vite 8 を実験後の別ブランチで検証する。
   - 勧め：backend は合間に、frontend は実験後に。TypeScript 7 は typescript-eslint の対応まで待ちます。
   - 決めないと：脆弱性 39 件が残ります。frontend の 15 件はすべて開発・ビルド側です。
10. **検索インデックスを触る変更の時期**（LLM-L05・L06・L08）
    - 選択肢：実験後に行う、別の場所で構築して差し替える。
    - 勧め：実験後。再構築に 18 分かかり、本番の `.cache` を書き換えます。
    - 決めないと：索引の指紋、事前生成、FlagEmbedding の除去が止まります。
11. **研究データの扱いの確認**（DB-D12 の残り）
    - 選択肢：所属の倫理審査担当に、利用者実験の自由記述ログの扱い、保持期限、バックアップに残る論理削除分の扱いを確かめる。
    - 勧め：確かめる。個人情報保護委員会のガイドラインは仮名加工情報・匿名加工情報編しか読めておらず、学術研究の例外は未確認です。
    - 決めないと：保持期限と消去の方針が決まらず、DB-D12 の手当てが決まりません。
12. **取り消し後の取り直し**（FE-F01）
    - 選択肢：実機で確かめてから入れる、入れない。
    - 勧め：スマホの実機で、新規会話の最初の発話を取り消す場合を見てから。前の会話が開かないか、取り消すたびの全体の読み込み表示が気にならないかを確かめます。
    - 決めないと：FE-F01 が `audit/idempotency` のブランチのままです。
13. **追跡されていないファイル**
    - リポジトリ直下の `.agents/`、`.claude/`、`skills-lock.json` は、コミットも `.gitignore` もされていません。
    - 選択肢：コミットする、`.gitignore` に入れる。
    - 触っていません。

## 確かめられなかったこと

2 巡目で一次情報に当たれなかった点です。

- ruff の `--add-noqa` が、既存の別コードの `noqa` に追記する挙動（文書に記述なし。同一コードの重複がないことのみ実測）。
- SQLAlchemy の AsyncSession での `with_for_update()` の制約。実 DB での検証はしていません。
- 気象庁が `bosai` の JSON の利用を公式にどう述べているか。
- 火山の `warning.json` から要素が消える条件。雌阿寒岳が警報解除の 15 日後も残っていることだけ分かっています。
- 厚労省・文科省の生命科学・医学系指針の適用範囲の原文（文科省の URL が 404）。
- Playwright のブラウザを展開した後のディスク量（圧縮ファイルの大きさのみ実測）。
- 学術研究の例外（通則ガイドライン側）。今回は取得できていません。

調べきれていない点です。

- `SparseEncoder("BAAI/bge-m3")` の実機での確認（約 2GB の取得のため未実施）。
- vLLM の `/tokenize` の速度（数 ms は目安で未測定）と CVE-2025-62426 の修正状況。
- 索引の起動 18 分の内訳（モデル読込か埋め込みか）。
- 配備経路（nginx 経由）での Secure Cookie と SSE の実動作。
- 実際の誤回答の発生件数、ストリーム中のイベントループの停止時間、稼働中の worker 数。
- 実際のクライアント IP（API-A09）と、既存データに不整合な行があるか（DB-D09）。
- 道路の移動時間に往復の差があるか（LLM-L13）。

環境の制約で試せなかったことは、「今夜試したこと」の (c) に挙げた 4 件と、ホストからの 127.0.0.1 の応答です。
監査は読み取りが中心で、実際の負荷、性能、稼働中の設定は確認していません。

## 出典

本文の `[n]` に対応します。サーベイで取得した URL だけを載せています。

[1] https://docs.astral.sh/ruff/linter/
[2] https://docs.basedpyright.com/latest/benefits-over-pyright/baseline/
[3] https://docs.astral.sh/ty/suppression/
[4] https://github.com/facebook/pyrefly
[5] https://import-linter.readthedocs.io/en/stable/contract_types/
[6] https://en.wikipedia.org/wiki/Characterization_test
[7] https://dokk.org/documentation/anyio/4.1.0/versionhistory/
[8] https://docs.pydantic.dev/latest/usage/schema/
[9] https://www.rfc-editor.org/rfc/rfc9457
[10] https://pypi.org/project/fastapi-problem-details/
[11] https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/
[12] https://docs.stripe.com/api/idempotent_requests
[13] https://fastapi.tiangolo.com/tutorial/server-sent-events/
[14] https://github.com/fastapi/fastapi
[15] https://openapi-ts.dev/
[16] https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html
[17] https://compasspathways.com/digital-technology-blog/authentication-for-anonymous-data-collection-in-a-study
[18] https://m-path.io/manual/?p=7351
[19] https://http.dev/if-match
[20] https://docs.sqlalchemy.org/en/20/orm/session_transaction.html
[21] https://docs.sqlalchemy.org/en/20/orm/versioning.html
[22] https://www.postgresql.org/docs/current/transaction-iso.html
[23] https://www.postgresql.org/docs/current/app-pgrestore.html
[24] https://www.postgresql.org/docs/current/app-pgdump.html
[25] https://www.ppc.go.jp/files/pdf/260401_guidelines04.pdf
[26] https://www.ppc.go.jp/personalinfo/legal/guidelines_anonymous/
[27] https://alembic.sqlalchemy.org/en/latest/autogenerate.html
[28] https://github.com/sbdchd/squawk
[29] https://www.jma.go.jp/bosai/volcano/data/warning.json
[30] https://www.jma.go.jp/bosai/volcano/const/volcano_list.json
[31] https://www.jma.go.jp/jma/kishou/info/coment.html
[32] https://www.data.jma.go.jp/developer/index.html
[33] https://huggingface.co/BAAI/bge-m3
[34] https://github.com/huggingface/sentence-transformers/issues/2585
[35] https://docs.vllm.ai/en/stable/api/vllm/entrypoints/serve/tokenize/serving/
[36] https://docs.python.org/3.12/library/asyncio-task.html
[37] https://github.com/open-telemetry/semantic-conventions-genai
[38] https://langfuse.com/self-hosting
[39] https://docs.astral.sh/uv/guides/integration/pytorch/
[40] https://docs.astral.sh/uv/guides/integration/docker/
[41] https://ai-sdk.dev/docs/ai-sdk-ui/chatbot
[42] https://vite.dev/blog/announcing-vite8
[43] https://react.dev/blog/2024/04/25/react-19-upgrade-guide
[44] https://typescript-eslint.io/getting-started/typed-linting
[45] https://typescript-eslint.io/blog/project-service
[46] https://vite.dev/guide/build.html
[47] https://vite.dev/guide/troubleshooting.html
[48] https://github.com/microsoft/playwright/issues/44159
[49] https://github.com/microsoft/playwright/issues/33564
[50] https://playwright.dev/docs/api/class-route
[51] https://blog.openreplay.com/accessible-modals-dialog-vs-library/（二次情報）
[52] https://github.com/wollomatic/socket-proxy
[53] https://github.com/Tecnativa/docker-socket-proxy
[54] https://docs.docker.com/reference/compose-file/services/
[55] https://docs.docker.com/engine/logging/drivers/json-file/
[56] https://github.com/snok/asgi-correlation-id
[57] https://docs.docker.com/build/building/best-practices/#pin-base-image-versions
[58] https://nginx.org/en/docs/http/ngx_http_headers_module.html
[59] https://pytest-xdist.readthedocs.io/en/stable/how-to.html
[60] https://docs.github.com/en/code-security/reference/supply-chain-security/supported-ecosystems-and-repositories
