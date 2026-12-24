# コードを手本に近づける調査：まとめ

作成日 2026-12-06。対象は develop の 14e8cda。リポジトリは読み取りだけで、何も変更していません。
前提は、技術の入れ替えと機能追加はしないこと、提案は日帰りのプランだけを対象にすること、の 2 つです。
行番号つきで書いた箇所は、別の人が開き直して確かめたものだけです。確かめられなかった箇所はファイル名だけにしてあります。

---

## 1. 先に結論

1. 手本どおりの所は多いです。routers → usecases → crud の層分け（先頭の import に循環 0）、LLM の提案をコードが検証して規則に戻す設計、MemoryRepos と PgRepos を同じ契約テストで確かめる作り、時刻をすべて timestamptz にする DB の持ち方です。ここは直さなくてよいです。
2. 手本から遠い所の 1 つ目は「エラーの形」です。HTTP の本体が 4 種、SSE の `error` が 3 種あり、画面は正規表現（ChatScreen.tsx:725）と入れ子の `detail.detail.code`（LoginScreen.tsx:41）で読み分けています。SSE の型表（`SSEEventType`）も実装とずれています。
3. 2 つ目は「1 回の保存が 1 つのトランザクションになっていない」ことです。履歴だけ入って嗜好が古い、という中途半端な状態が起こりえます。PostgreSQL 上の動作確認はまだです。
4. 3 つ目は Python の書き方です。注釈の欠けた関数が 1577 個中 615 個（39%）、関数内 import が 648 文、100 行超の関数が 29 個で、上位 3 つ（857・854・460 行）が突出しています。手本にした実プロジェクトの標本では、注釈の欠けた関数はほぼ 0、100 行超も 0〜数個でした。
5. 4 つ目は画面です。ChatScreen が 1 関数 1520 行（状態 74 個、effect 18 本）です。見た実プロジェクトに画面ファイルへ状態を 74 個置くものはありませんでした。スクロール追従が 9 本の effect に散っているのが本体です。
6. テストは数も作りも良好です。直す点は、最遅の 1 件が全体の約 46%（監査の実測）、共有の偽物がテストファイルに同居、画面テストが `data-testid` に偏る、の 3 つです。
7. 数え直した結果、元の推奨で「挙動もテストも変わらない」とされていたもののうち、数件は成り立たないと分かりました。依存の別名化、chat_busy の集約、エラー形の変更、import の先頭化、LLM 構築の集約、ChatScreen の分割 2 段階などです。該当の推奨のすぐ横に「影響」として書いてあります。
8. 最初に着手してよいもの（第 1 段）は、ruff の自動修正、tsconfig の 0 件オプション、SSE 型表の整備、文書（データ辞書と移行の運用規則）です。本番 DB に触るものは第 3 段にまとめ、実験の合間に行う前提にしています。
9. 実 DB・pytest・vitest・`vite build` は一度も動かしていません。動かして確かめる前提の項目は、第 7 章に一覧にしてあります。

---

## 2. 調べ方

- 読んだもの：backend の `app/`（約 36,300 行、125 ファイル）、`alembic/`、`tests/`、frontend の `src/` と `test/`、docs/04 と docs/24。実プロジェクト（FastAPI 公式テンプレート、Polar、Netflix の Dispatch、pydantic、httpx、fastapi、flask、pydantic-ai、langgraph、vercel の chatbot、lobehub、assistant-ui、cal.com ほか）の設定と実ファイルを raw で取得して開きました。
- 規格・指針：RFC 9457・9110、WHATWG の SSE、PostgreSQL 16 の文書、SQLAlchemy・Alembic、react.dev、pytest、Testing Library、Fowler、Google のスタイルガイド ほか（第 8 章）。
- 測ったもの：`ast` による関数の行数・注釈・例外・import、ruff の規則群ごとの件数（実行は `--no-fix`）、tsconfig と eslint を一時設定で厳しくしたときの件数、`alembic upgrade head --sql` によるオフラインの DDL 生成と models との突き合わせ。
- DB には接続していません。`.env` の値も見ていません。
- 数え直し：調べた内容を、別の人が数え直し・原典を開き直して確かめました（repo の主張は grep と読み直し、外部の引用は原文のページ・raw ファイル）。調査と食い違った箇所は数え直しの値を採り、誤りとされた主張はこの文書に載せていません。
- 外部ページの一部は、小さなモデルによる要約つき取得で読みました。引用は趣旨の一致までを確認したもので、一字一句の一致は保証しません。

---

## 3. すでに手本どおりの点（直さなくてよいもの）

### 3.1 API（FastAPI）
- 認証の依存を `routers/_deps.py` の 1 か所に集約しています（公式の `dependencies.py`、Polar の `auth.py` に相当）。
- テストが `app.dependency_overrides[current_user] = ...` で依存を差し替えています（公式・Polar と同じ）。
- `create_app()` と `lifespan`（後始末つき）。Polar も同じ形です。
- 入力を `Field`・`Query(max_length=...)`・`Path(ge, le)` で縛っています（テンプレートの `limit` は上限なし）。
- HTTPException を `raise ... from e` で原因につなぎます（実プロジェクトより丁寧）。
- FastAPI 0.141.1 では標準の SSE（`fastapi.sse`）が使えますが、乗り換えは見送りで正しいです（4.2 の C3）。

### 3.2 API の契約
- `client_turn_id`（本文に置く任意の UUID）は、Google AIP-155 の `request_id` と同じ位置づけで、処理中の再送に 409 `chat_busy` を返す使い方は IETF の Idempotency-Key 草案や Stripe と一致します。
- `POST /plans/saved` の内容ハッシュによる重複判定（200 `duplicate: true`）は、Zalando の「二次キーで冪等にする」に当たります。
- SSE の書式（`event:` ＋ 1 行の JSON `data:`）、画面側の読み取り（`\r\n`・複数 `data:` 行・コメント行の扱い）、未知のイベントを無視する作りは、WHATWG と Anthropic の「未知の型は穏当に無視」に合っています。
- 開始前の失敗は HTTP の状態コード、開始後の失敗は `error` イベント、という分け方も手本どおりです。
- `GET /areas/boundaries` の ETag と 304、`POST /admin/model` の 202 と状態の取得は RFC 9110 の使い方どおりです。
- 切断・再接続（`Last-Event-ID`）を持たないのは、fetch の POST で読んでいるためで、正しい判断です。

### 3.3 DB アクセスのコード
- usecases が SQL を知らず、`Repos` Protocol の背後に DB を隠す形は Cosmic Python のリポジトリの考え方と同じです。
- PgRepos の公開メソッド 44 個は、すべて `self._sm.begin()` を（直接か `_one`・`_all`・`_update_existing` 経由で）通ります。
- `expire_on_commit=False`、`pool_pre_ping=True`、`ON CONFLICT DO UPDATE`（`set_preferences`）、部分一意索引、`RETURNING` から dataclass への詰め替えは手本どおりです。
- テストの `pg_repos`（外側のトランザクションに `join_transaction_mode="create_savepoint"`）は SQLAlchemy 公式の手順どおりです。`pg_repos_committing` の TRUNCATE も実プロジェクトと同じ定石です。
- 例外の握りつぶしを `ValueError`・`KeyError` に変換して MemoryRepos と揃える作りは良好です。

### 3.4 スキーマと移行
- models と移行 0001〜0004 は、型・NULL・既定値・主キー・外部キー・一意・索引で一致します（違いは列の並び順と `DEFAULT '1'` の引用符だけ）。
- 外部キー 11 本（7 表）に ON DELETE の指定がなく、CASCADE は 1 つもありません。親の行を消そうとしても子の記録があれば失敗するので、研究データが連鎖して消える経路はありません。維持してください。
- 時刻は全 14 列が timestamptz、`timestamp`（時刻帯なし）は 0 個です。PostgreSQL wiki の「Don't Do This」20 項目のうち、時刻・`NOT IN`・`BETWEEN`・`char(n)`・`money` などには該当がありません。
- 部分一意索引 `uq_saved_plans_user_hash_active` は公式の例と同じ正しい形です。
- 論理削除された会話の発話・スナップショットも書き出しに残り、`deleted` 列で見分けられます。研究データとして良い方向です。
- events・plan_snapshots・messages には、コード上 UPDATE がどこにもありません（追記中心）。

### 3.5 Python
- 層の分け方。先頭 import のグラフに循環は 0 で、`tests/test_layering.py` が禁止 import を機械的に検査しています。
- ログ。f 文字列を使わず、ruff の G・LOG 規則の違反は 0 です。`except asyncio.CancelledError: raise` を先に書く形が 12 節あります。
- 型の使い分け。外部入力に `BaseModel`、内部の束に `@dataclass`、差し替え口に `Protocol`、LangGraph の状態に `TypedDict`。方向は手本と同じです。
- 長い関数の内部は、段階（フェーズ）がはっきり見える形です。「判断の羅列」ではなく手続きの一列なので、分割しやすい性質です。

### 3.6 LLM まわり
- LLM は提案、決めるのはコード：`resolve_intent`、`question_writer.verify`、`value_answer` の evidence 逐語一致、`answer_check`。Factor 8、OpenAI のガイドの「rules ＋ LLM の層状ガードレール」と同じ考え方です。
- プランの説明文は LLM でなくコードが書きます。失敗しても会話は止まらず、None・定型文・規則の題名へ戻ります。
- 上限と打ち切り：`recursion_limit`、ツール回数と文字数の二重予算、同一ツール 2 連続失敗で `ToolFailure`、`force_answer`。
- ツール引数の Pydantic スキーマ、未知引数の除去、引数注入（`llm=`・`graph=`・`rewrite_llm=`）、`ScriptedChatModel`、プロンプトのトークン予算テスト（`tests/test_prompt_budget.py`）。
- グラフは 1 本・5 ノード（chat_turn.py:812〜816 の `add_node`）で十分小さいです。大きいのはグラフの外（`stream_chat_turn`）です。

### 3.7 テスト
- テスト関数 2,475（async 506）に対して parametrize が約 940 か所。表で一気に確かめる形は pytest 公式どおりです。
- 手作りの偽物（Fake）中心で、`unittest.mock` は約 10 か所です（Google の「実物か fake を優先」と同じ方針）。
- 安全の不変条件を格子で確かめる `test_planning_invariants.py` は、性質ベースの考え方を手で書いた形です。
- フロントのスナップショットテストは 0 件。ChatScreen を描くテストは `<ChatScreen props>` を描いて画面の結果を見る形で、内部の分割に耐えます。

### 3.8 React と TypeScript
- import の向きが一方向（lib から components への import は 0 件）。バレル（index.ts）は 0 個。
- 明示的な `any` が 0 個、`strict: true`、`tsc` のエラーは 0 件。
- 古い応答を捨てる後始末（会話の読み込み、案の一覧の取得）は react.dev の fetch の手本どおりです。
- ChatScreen の `save`（`{snapshotId, state}` を持ち、今のスナップショットのものだけを出す導出）は、effect を使わない良い例で、分割の手本にもなります。
- `usePlan`（104 行）は、状態と操作をまとめたカスタムフックの手本です。

---

## 4. 分野ごとの本編

読み方：各項目は「手本／いま／直すなら／手間／挙動・テストへの影響」の順です。手間は 小（1〜数ファイル、半日未満）／中（数ファイル〜十数ファイル）／大（設計の判断を含む）の目安です。

### 4.1 API のコード（FastAPI の書き方）

#### A-1 依存を `Annotated` の別名にまとめる
- 手本：テンプレートの `SessionDep = Annotated[Session, Depends(get_db)]`、`CurrentUser = Annotated[User, Depends(get_current_user)]`（deps.py）。Polar の `CustomerID = Annotated[UUID4, Path(...)]`。Dispatch の `DbSession`。FastAPI 公式の依存の章も「大きなコードベースで特に有効」と書きます。読んだ 4 つの実プロジェクトがすべて別名で書いていました。
- いま：ルートが毎回 `user: accounts.UserRow = Depends(current_user)`（25 行）と `conversation_id: int = Path(ge=1, le=2**63-1)`（8 行）を展開しています。
- 直すなら：
```python
# routers/_deps.py に追加
CurrentUser = Annotated[accounts.UserRow, Depends(current_user)]
ConversationId = Annotated[int, Path(ge=1, le=2**63 - 1)]
# routers/conversations.py
async def get_one(conversation_id: ConversationId, user: CurrentUser) -> ConversationDetail: ...
```
- 手間：中。`_deps.py` ＋ routers 10 ファイル（機械的）。
- 挙動・テストへの影響：「挙動もテストも変わらない」とは言えません。`tests/test_planning_review_backend.py:228-236` は `inspect.signature(fn).parameters[name].default` から `Path(ge=1, le=2**63-1)` の境界を取り出して `cr.get_one`・`sr.get_one`・`sr.delete` で検査しています。`Annotated` に変えると `default` が空になり、このテストは失敗します。書き換えが要ります。OpenAPI が同じ出力になるかは未実行です。routers の多くが `from __future__ import annotations` を使うため、別名が各ルーターのモジュール名前空間に import されている必要があります（推測）。

#### A-2 chat_busy・chat_capacity の翻訳を 1 か所へ
- 手本：Polar は型付き例外（`PolarError` の派生）と 1 つのハンドラ（`app.add_exception_handler`）で HTTP 応答に変えます。
- いま：HTTPException への翻訳が `chat.py`（244-249）と `plan.py`（43-44）の 2 か所に同じ 3 行相当で並びます。別に、SSE の `error` イベントを作る翻訳が `plan.py:73-74` と `chat.py:208` にあります。
- 直すなら：`core/errors.py` に `ApiError`（`status`・`code`・`headers`）の基底を置き、`ChatBusy`・`ChatCapacity` を継承させ、`main.py` でハンドラを 1 つ登録します。ハンドラは `X-Error-Code` と `detail` を今のまま出します。
- 手間：中。`core/errors.py` か `usecases/chat_limit.py`、`main.py`、`chat.py`、`plan.py` の 4 ファイル。
- 挙動・テストへの影響：消えるのは HTTPException 側の 2 か所だけで、SSE 内の 2 か所（plan.py:73、chat.py:208）は残ります。ハンドラ方式では置き換わりません。`tests/test_planning_review_backend.py:238-255` は `router.chat(...)` を直接呼び、`pytest.raises(HTTPException)` で `X-Error-Code == 'chat_busy'` を検査しています。ルーターが例外をそのまま上げる形にすると通らなくなり、書き換えが要ります。応答の形は同じにできます。

#### A-3 update・delete・rename を usecases へ
- 手本：Polar は endpoint が service を呼び、`None` なら例外を上げるだけ。zk の指南書も router を薄く保つよう書きます。
- いま：`routers/conversations.py` の update（88-104）と delete（116-123）、`routers/saved_plans.py` の rename（75-86）が repos を直接呼びます。ほかに `events.py`（32,38）と、`conversations.py` の `_event`、`chat.py:137` も `add_event` を直接呼びます。「層が崩れているのは 4 か所だけ」とは言えず、少なくとも conversations（update・delete）、saved_plans（rename）、events、chat と plan のストリーム組み立てです。
- 直すなら：`usecases/conversations.update_conversation(repos, user, conversation_id, payload)` を新設し、ルーターは例外を 404 に翻訳するだけにします。
- 手間：中。routers 2 ＋ usecases 2 の 4 ファイル。
- 挙動・テストへの影響：設計上は変わりません。ただし `update` の 404 判定（削除済みは restore のときだけ通す、conversations.py:90-91）と `rename` の 409（saved_plans.py:81-82）が移したあとも保たれるかを、既存テストで確かめる必要があります（確認は未実施）。

#### A-4 持ち主確認を依存にする（見送り寄り）
- 手本：Dispatch の `get_current_case` と `CurrentCase`（13 回使用）、zk の `valid_owned_post`。テンプレートは同じ 2 行を 3 回手書きしています。Polar は service が `None` を返し、ルートで `ResourceNotFound` を上げます。
- いま：`ConversationNotFound` の捕捉が 8 か所（events.py:36、route.py:32、plan.py:103、chat.py:265、conversations.py:41・74・119・131）。パスに id があるのは conversations.py の 4 か所だけです。
- 挙動・テストへの影響：FastAPI は依存を先に解くので、本文が不正なときの 422 より先に 404 が返るなど、エラーの優先順位が変わりえます。`update` は「削除済みでも restore なら通す」ため依存にできません。効果が小さく、優先順位が変わるので、今は見送ることを勧めます。

#### A-5 型の空いた応答を埋める
- 手本：Polar は `CustomerResponse` を判別付きの共用体で型づけしています。
- いま：`schemas/conversations.py:43` の `ConversationDetail.plan: dict | None`、`:77` の `ProposalOut.payload: dict`。
- 直すなら：`plan: PlanPayload | None`。
- 手間：小〜中（schemas と saved_plans の 4 ファイル前後）。
- 挙動・テストへの影響：応答の中身は同じですが、型の検証が増えます。保存済みの JSON が古い形だと検証に落ちる可能性があり、これは未確認です。先に保存データで試してください。

#### A-6 lifespan の整理
- 手本：公式の `lifespan`（`asynccontextmanager`）と、Polar の後始末のまとめ方。
- いま：`main.py:23-52` の lifespan に関数内 import が 6 行（30,31,32,38,39,40）。なお `get_repos` は main.py:16 の import に含まれておらず、二重 import はありません（調査の指摘は誤りでした）。
- 直すなら：循環がなければ 6 行を先頭へ移し、monitor の起動と後始末を小さな `async with` の関数に分けます。
- 手間：小（`main.py` 1 ファイル）。挙動は変わらない見込みです。循環 import の有無は実行して確かめてください。

#### A-7 命名の揃え（新規だけ）
- `ProposalOut` と `CancelResponse`、`ConversationPatch` のように `Out`・`Request`・`Response`・`Patch` が混在しています。実プロジェクトは入力が Create・Update、出力が Public・Read・Response の 1 系統です。一括改名は参照が多いので勧めません。新規のものだけ揃えてください。挙動は変わりません。

#### 採らないと判断したもの（A 分野）
`get_settings` の `Depends` 化（実プロジェクトはモジュール変数のまま。chat.py:236 だけ直接呼び）、ルーター単位の `dependencies=[Depends(current_user)]`（値を使わないルートは少数で、効果が小さい）、Polar 型の lifespan State、ドメイン別ディレクトリへの改装。第 5 章にまとめます。

### 4.2 API の契約（エラーの形・SSE・型生成）

#### C-1 エラーの形を 1 つに寄せる
- 手本：RFC 9457（`application/problem+json`）。「Clients consuming problem details MUST ignore any such extensions」（§3.2）。status は実際の HTTP ステータスと一致させる（§3.1.2）。Polar は `{"error": クラス名, "detail": ...}` の形で、型付き例外 ＋ 1 ハンドラです。出典は https://www.rfc-editor.org/rfc/rfc9457.html。
- いま：HTTP の本体が 4 種（文字列、`{code, message}`、`{code}`、配列）あり、SSE の `error` が 3 種、さらに `X-Error-Code` ヘッダがある所と無い所が混在します。HTTP の 4 種は次のとおりです。
  - `{"detail": "日本語の文"}`（多数）
  - `{"detail": {"code", "message"}}`（ログイン失敗）
  - `{"detail": {"code": "cancelled"}}`（/chat の 409）
  - `{"detail": [{loc, msg, type}]}`（422）
  画面は、エラー文の正規表現判定が ChatScreen.tsx:725 の 1 か所、入れ子の code 読みが LoginScreen.tsx:41 の 1 か所、`X-Error-Code` を読むのは /chat だけです（chat-stream.ts:152,262-270）。
- 直すなら：まず「加算形」から始めます。`detail` は今のままにして `code` を足す形で、problem+json はその上に載せられます。
```python
# core/errors.py（A-2 の ApiError を使う）
return JSONResponse({"detail": exc.detail or exc.code, "code": exc.code},
                    status_code=exc.status,
                    headers={"X-Error-Code": exc.code, **(exc.headers or {})})
```
  画面側は `asProblem(body)` を 1 つ作り、新旧の両形式を読んで `ApiError.problem.code` に正規化します（移行が終われば旧形式の分岐を削除）。RFC 9457 への全面移行（優先を「高」とする案）は、実プロジェクトに problem+json の例が見つからないため、段階を分けるのが妥当と判断しました。
- 手間：中（backend は例外クラス・ハンドラ・`HTTPException` 38 か所の段階的置換、画面は 1 か所）。
- 挙動・テストへの影響（重要）：
  - `detail` を文字列で残しても既存テストはそのまま通りません。`tests/test_conversations.py:401` は `res.json() == {"detail": "保存先に接続できません…"}`、`:1089` と `:1126` は `== {'detail': {'code': 'cancelled'}}` と本体の完全一致を検査しています。`code` を足すだけでもこの 3 本は壊れ、書き換えが要ります。
  - 一括ハンドラを安易に入れてはいけません。`@app.exception_handler(StarletteHTTPException)` の骨格案は、`exc.headers` を渡さないので chat.py の `X-Error-Code` が消え、画面の `chatErrorText` が code を取れず日本語の文に落ちます。また `str(exc.detail)` は dict を壊し、LoginScreen.tsx:41 の `password_required` 判定（パスワード入力欄の表示）が働かなくなります。ハンドラは `exc.headers` を保ち、dict の `detail` をそのまま渡してください。
  - ログイン失敗の 401 は画面で `AuthError` にしない特例があり（auth.ts:60 の `path !== "/auth/login"`）、新旧両対応と合わせて試験が要ります。
- 判断が分かれた点：基底モデルへの `extra="forbid"` は、Zalando や Azure の指針には合いますが、実プロジェクト（テンプレート・Polar・zk）は付けておらず、古い画面（キャッシュ済みバンドル。`preloadRecovery.ts` が要るほど現実の問題）が余計なキーを送ると 422 になる副作用があります。優先は低、やるなら `events.py:15` と `:24` の 2 モデルに倣って入力モデルへ個別に。

#### C-2 SSE のイベント型の表を実装に合わせる
- 手本：Anthropic Messages のストリーム（`event: <type>` ＋ `data: {"type": ...}`、未知のイベントは無視）、OpenAI Responses（`type` で識別）。https://platform.claude.com/docs/en/build-with-claude/streaming
- いま：`schemas/chat.py:14` の `SSEEventType` は `tool_start`・`plan`・`tool_end`・`token`・`answer_replace`・`done`・`error` だけで、`turn`・`queue`・`result` がありません。`schemas/chat.py:140` の `ErrorEvent.code` は `llm_unreachable`・`llm_timeout`・`generic` だけですが、実際には `chat.py:208` が `chat_capacity` を送ります。`queue` を送る箇所は chat.py:191-199 と plan.py:57-65 で、`result` は plan.py の `run()` が送ります。docs/04_api.md のどこにも `queue` の記述がなく、`/events`・`/knowledge/section`・`/stt`・`/areas/boundaries`・`/admin/*`・`/model` も載っていません。画面側の `ChatStreamEvent`（chat-stream.ts:170-178）にも `queue`・`result` はありません。
- 直すなら：backend の型を判別付きユニオンにまとめます（出力は今と同じ）。
```python
class TurnEvent(BaseModel):  event: Literal["turn"] = "turn";  data: TurnData
class QueueEvent(BaseModel): event: Literal["queue"] = "queue"; data: QueueData  # position: int | None
ChatStreamEvent = Annotated[TurnEvent | QueueEvent | ToolStartEvent | ... | ErrorEvent, Field(discriminator="event")]
```
  `ErrorEvent.code` に `chat_capacity` を足し、docs/04 に `queue` と `result` を書きます。`/plan` の SSE で HTTPException を `{message}` だけにしている箇所（plan.py:75-76）は、`status` と `code` を保つようにします。
- 手間：小〜中。
- 挙動・テストへの影響：型の整理だけなら出力は変わりません。`format_sse` の前に検証をかける場合は、既存のイベントがすべて型に収まるかをテストで確かめてください。OpenAPI にこの型を載せる書き方（`responses={200: {"content": {"text/event-stream": ...}}}`）が FastAPI で素直に出るかは試していません。

#### C-3 標準の `EventSourceResponse` への乗り換えは見送る
- 手本：FastAPI 公式 https://fastapi.tiangolo.com/tutorial/server-sent-events/ （0.135.0 以降。15 秒の ping と `X-Accel-Buffering: no` を自動で付ける）。この repo は 0.141.1 なので使えます。
- いま：自前の `_ChatResponse`（`StreamingResponse` の派生）が、切断時に生成枠（lease）を返す役目を持ちます。
- 理由：標準版はジェネレータのパス操作関数専用です（routing.py の構造）。関数本体の `HTTPException`（409・404・503）が応答開始後のタスクの中で起きるため、「SSE を開く前の 4xx」の設計が守れないはずです（コード構造からの推論で、動かして確かめていません）。lease の返却も標準にはありません。Polar が使うのも標準版ではなく sse_starlette です（読んだ範囲に標準版の実例は無かった、までしか言えません）。

#### C-4 型生成：`openapi-typescript`（型だけ）を消極的な選択として
- 手本：FastAPI 公式が紹介するのは Hey API で、テンプレートも Hey API です。ただし SDK 丸ごとの置き換えになり、入れ替えに当たるので採りません。`openapi-typescript` は型だけ（実行時の依存なし）で、`--check` で「生成物が最新か」を検査できます。公式サイトは「maintenance mode」と表示しています。実プロジェクトの使用例は確認できていないので、「実績のある手段」ではなく「入れ替えを避けるための消極的な選択」です。
- 先にやること：型なしの応答（/health・/model・/admin/* 4 件・/stt・/auth/logout・/route/places など 11 件前後。docs/24 の数え方では 17 件）に `response_model` を付け、operationId を整えます。
- 直すなら：`backend/openapi.json` をコミットし、pytest で `app.openapi()` との差を検査します（サーバーを起動せずに取れるかは未確認）。生成物 `frontend/src/app/lib/api-types.d.ts` は `health`・`model` の 2 つから試します。
- 手間：中。挙動は変わりません。

#### C-5 operationId と `responses=`
- 手本：公式の `generate_unique_id_function`、Polar の `responses={404: CustomerNotFound}`（共通辞書）。
- いま：`generate_unique_id_function` も `responses=` も 0 件。関数名が重複する組が 3 つあります。`model`（model.py:11 と admin.py:37）、`delete`（conversations.py:115 と saved_plans.py:66）、`get_one`（conversations.py:65 と saved_plans.py:56）。areas.py:4 の `APIRouter()` には tags がないため、公式例の `route.tags[0]` はそのままでは IndexError になります。
- 直すなら：
```python
def operation_id(route: APIRoute) -> str:
    tag = route.tags[0] if route.tags else "misc"
    return f"{tag}_{route.name}"
```
- 手間：小。実行時の動作には関係しません。
- 注意：`saved_plans.py:72-73` の `rename` は同じ関数を別名 URL 2 本に載せるため、この案でも `saved_plans_rename` が 2 回出て、重複 operationId の警告になりえます（動かして確認はしていません）。別名の整理か、パスを含めた名前が要ります。

#### C-6 小さな修正の一覧（まとめて行う前提）
| 項目 | 手本 | いま | 影響 |
|---|---|---|---|
| POST /conversations を 201 に | RFC 9110 §9.3.3 | conversations.py:46 が 200 | `tests/test_conversations.py:583` が `== 200` を検査しているので書き換え。画面は `resp.ok` なので無影響 |
| POST /auth/logout を 204 に | Azure の指針 | 200 `{ok: true}` | `tests/test_accounts.py:122` が `== 200`、docs/04 も `{ok: true}` と記載。画面は本文を使わず無影響 |
| CORS に PATCH | — | main.py:80 の許可メソッドに無い | 同一オリジン運用なので今は無害。`tests/test_api.py` 付近の preflight テストが許可メソッドを見ていれば更新（未確認） |
| 429・503 に `Retry-After` | RFC 9110 §15.5.14・§15.6.4 | 無し | 追加のみ。`lease.deadline` から作れるかは推測 |
| 別名 `/saved-plans/{id}` の削除 | — | 画面は使っていない | docs/04:441 が仕様に載せ、`tests/test_conversation_titles.py:102,105` が叩いています。削除するなら docs とテストの更新が要ります |
| `PUT /auth/interests` を置換に | RFC 9110 §9.3.4（PUT は冪等） | `usecases/accounts.py:114-131` が加算 | 単純に置換すると、会話で学習した嗜好を消す恐れがあります。設計判断が要るので第 3 段 |

#### C-7 画面側の API 層を整理する
- 手本：MDN の `AbortSignal.timeout()` と `AbortSignal.any()`（どちらも Baseline「広く利用可能」。日付は未確認）、`credentials` と中断の扱いを 1 か所に集める。
- いま：共通の `request()`（api.ts:45）は `getHealth`・`getModel` 専用で、401 も timeout も credentials も持ちません。ほかに auth（auth.ts:46）、savedPlans（47）、route（27）、conversations（59 と 102 の 2 関数）、admin（17）の 6 関数が似た包みを別々に持ち、エラー処理・タイムアウト・credentials が少しずつ違います。例：admin.ts は fetch の例外を包まず生の TypeError、conversations.ts の `call` は timeout 無し、`changeSidebarItem`（:102）は try/catch 無しで 401 のみ `AuthError`、失敗文は常に `err.network`（:106）。
- 直すなら：`api.ts` の `request()` に、メソッド・本文・signal・timeout・204 の扱いを持たせ、各ファイルの包みをそれに置き換えます。`/chat`・`/plan` は SSE なので別ですが、開始前のエラー処理は同じ `asProblem()` を使います。POST /chat は絶対に自動再送しません。自動再試行は今は手動ボタンで足りているので入れません。
- 手間：中（api.ts ＋ 5 ファイル）。
- 挙動・テストへの影響：呼び出し側（コンポーネント）は変わらない設計ですが、admin・conversations は今の挙動（例外の包み方・timeout の有無）が変わりえます。既存の vitest で確かめてください。

### 4.3 DB アクセスのコード

#### D-1 1 回の保存を 1 つのトランザクションにする（`transaction()`）
- 手本：Cosmic Python の `with uow:`（`commit()` を書かなければ抜けるときに rollback）、rctab-api の `ENGINE.begin()` を依存にする形、Polar の 1 リクエスト 1 トランザクション。https://www.cosmicpython.com/book/chapter_04_service_layer.html
- いま：`usecases/conversations.py:434-448` が `add_snapshot` → `set_preferences` → `add_event` を、`usecases/saved_plans.py:146-159` が `save_plan` → `set_preferences` → `add_event` を、それぞれ別トランザクションで流します。途中で失敗すると、履歴だけ入って嗜好が古い状態が残ります。
- 直すなら（設計案。PostgreSQL では未実行）：PgRepos の全メソッドが `self._sm.begin()` を通ることを利用し、「`begin()` が既存セッションの上に savepoint を張るだけの代用品」を渡した PgRepos を作ります。メソッドは 1 つも書き換えません。
```python
class _JoinedSession:
    def __init__(self, session): self._s = session
    @asynccontextmanager
    async def begin(self):
        async with self._s.begin_nested():   # 失敗した文だけ巻き戻る（add_snapshot のやり直しも効く）
            yield self._s

class PgRepos:
    @asynccontextmanager
    async def transaction(self):
        async with self._sm.begin() as s:
            yield PgRepos(_JoinedSession(s))
```
  usecase 側は `async with repos.transaction() as tx:` の中で呼びます。MemoryRepos には `transaction()` を足し（`yield self` でよいが、途中失敗の巻き戻しまで再現するには辞書のコピーが要る）、`Repos` Protocol にも足します。
- 手間：中（コード約 20 行 ＋ Protocol ＋ MemoryRepos ＋ usecase 2 か所 ＋ 契約テスト 1 件）。
- 挙動・テストへの影響：途中失敗で全体が戻る点は意図した変化です。同期 Session による再現（sqlite）と SQLAlchemy の非同期層の読解までは確かめました。asyncpg と本物の PostgreSQL では動かしていません。実装時は既存の契約テストと「同時 10 本の `add_snapshot`」のテストを必ず通してください。落とし穴：
  - 最初の書き込みから外側ブロックの終わりまで接続を 1 本握るので、ブロックの中で LLM 呼び出しなど長い await をしないこと。
  - 例外を `except` で握って続行すると、残りが確定します（書く側の注意）。
  - 同じ AsyncSession は並行に使えないので、中で `asyncio.gather` を使わないこと（今の対象箇所は直列です）。
  - 同一トランザクション内の `created_at` は同じ時刻になります（書き出しは `(created_at, id)` で並べるので壊れません）。
  - 「失敗でトランザクションが中止状態になる」PostgreSQL の挙動は sqlite では再現できず、実測で示せていません。
- 適用状況（2026-12-08）：`save_snapshot`・`saved_plans.save` に加え、`/plan`（`plan_action.apply_plan_action`）・`accounts.register`・`saved_plans.rename`・`conversations.update_conversation` に適用しました。見送った箇所と理由は docs/26「保存の単位」にあります（MemoryRepos での「途中で失敗したら何も残らない」テストは `tests/test_atomic_saves.py`）。この節の行番号は適用前のものです。

#### D-2 制約違反の見分け方を文字列検索から制約名へ
- 手本：Polar は `orig.__cause__.sqlstate` を見ています（server/polar/kit/db/locking.py）。
- いま：`repos_pg.py` の `_violates` が `constraint in str(exc.orig)`（メッセージの文字列検索）です。メッセージは PostgreSQL のロケールや版で変わりえます。
- 直すなら：
```python
def _violates(exc: IntegrityError, constraint: str) -> bool:
    cause = getattr(exc.orig, "__cause__", None)          # asyncpg の元の例外
    return getattr(cause, "constraint_name", None) == constraint
```
- 手間：小。
- 挙動・テストへの影響：DB なしの再現では、`exc.orig.__cause__.constraint_name == 'uq_saved_plans_user_hash_active'` になることを確かめました（SQLAlchemy 2.1.5、asyncpg 0.32.0）。未確認の点は、本物のサーバー応答で部分一意索引の名前が入ること、SQLAlchemy 2.0.x（pyproject の下限は `>=2.0`）での形、の 2 つです。また `__cause__` は Python の `raise from` の副産物で、SQLAlchemy が保証する公開 API ではありません。DB テストを 1 回通してから採用してください。

#### D-3 エンジンの作り方と終了処理
- 手本：公式は `await engine.dispose()` を推奨。Polar は `hide_parameters=not debug` などを設定に出しています。
- いま：`db.py:15-22` は `pool_pre_ping=True` のみで、`dispose()` を呼ぶ所がありません。
- 直すなら：`hide_parameters=not echo`（エラー文に利用者の発話が出ないように）と、lifespan の終了側で `dispose()`。`command_timeout=30` は DB 操作だけの値としては妥当ですが、書き出しなど重い処理を切らないか確認が要ります。
- 手間：小。`hide_parameters` と `dispose` は挙動が変わりません。`command_timeout` は変わりえます。

#### D-4 `update_conversation` の食い違い
- いま：`repos_pg.py:193-199` は対象がなくても黙って成功しますが、`repos_memory.py:136-140` は `KeyError` です。契約テスト（`tests/repo_contract.py`）に、存在しない id を `update_conversation` するケースがありません。
- なお `revoke_session` と `delete_saved` は PgRepos・MemoryRepos とも黙って成功し、契約テストが固定しています。これは食い違いではなく仕様です。
- 直すなら：どちらかに揃え、契約テストに 1 件足します。手間：小。テストの追加のみで、既存テストへの影響はありません。

#### D-5 保留・見送り
- `save_plan` を `ON CONFLICT DO NOTHING` に：戻り値が `SavedPlanRow` か `ValueError` から `SavedPlanRow | None` に変わり、Protocol・MemoryRepos・契約テスト・呼び側の 4 か所が動きます。現在の方式も同時登録を正しく扱えているので、`audit/idempotency` の判断に合わせます。
- `add_snapshot` に `with_for_update(key_share=True)`（`FOR NO KEY UPDATE`）：D-1 の後で意味があります。今の「衝突させてやり直す」方式も動いており、同時 10 本のテストがあるので優先は低いです。
- `onupdate` は不要です。`updated_at` を持つ 2 列（preferences、app_settings）は `ON CONFLICT` 経由でしか更新されず、`onupdate` は `on_conflict_do_update` では効かないためです（公式の警告に一致）。
- 小さな整理（挙動不変）：`set_setting` を `excluded` に、長い 1 行（`restore_*`、`set_user_role`、`list_admin_users`）を折る。

### 4.4 スキーマと移行

#### S-1 データ辞書を文書にする（DB の変更なし）
- いま：JSONB の中身の統合した一覧がありません。断片は `docs/04_api.md`、`21_stage2_design.md`、`field-experiment-design.md` に散らばります。`messages.meta` のキーはコードから拾うしかなく、一覧から `meta.cancelled`（chat.py が書く）が抜けています。`events.kind` の種類数は概数（エクスポートが数えるのは 17 種、`add_event` のリテラルは 26 種ほど、他に動的な値）で、一覧がありません。
- 直すなら：`docs/` に `messages.meta` と `events.data` の表を作ります。エクスポートの 17 種と `add_event` の種類を突き合わせるテストを 1 本足します。
- 手間：小。本番への影響なし。数年後に論文のデータを読み直すときに、いちばん効きます。

#### S-2 移行の運用規則（文書）
- 本番に適用する前に `make db-backup`（Makefile の見出しは 263 行目、`pg_dump` は 267）。
- 新しい移行に `SET LOCAL lock_timeout = '5s'` などを置く。値は目安で公式の推奨ではありません（PostgresAI の例は 50ms、strong_migrations の例は 10 秒）。`transaction_per_migration` を入れない限り、`SET LOCAL` は同じ `upgrade head` の後続の移行にも効きます（env.py:38-40 は未設定）。
- `downgrade` は列を DROP するので使わず、前に進める。巻き戻しはバックアップから別名の DB に復元して確かめる。
- 起動時の移行が失敗し続けると、`restart: unless-stopped`（compose.yaml:185）のため backend が再起動を繰り返します。

#### S-3 命名規則を models に入れる
- 手本：Alembic の命名ページ。公式の推奨は `ix` が `ix_%(column_0_label)s`。
- 現状：`models.py:30-31` は `class Base(DeclarativeBase): pass` で `naming_convention` がありません。
- 影響：公式の `ix_%(column_0_label)s` なら、既存の索引名と必ず一致します。FK は alembic が名前なしの構成（列・参照先・オプション）で比べるので、名前の違いは差分になりません。名前が変わるのは名前なしだった PK と FK で、DB の実名は PostgreSQL の自動名と推測しています。`alembic check` は実 DB に接続するため未実行です。`compare_type` は既定で有効なので、足す必要はありません。

#### S-4 `audit/idempotency` の 0005
- `CREATE UNIQUE INDEX` が通常の作成で、`lock_timeout` がなく、書き込みを止めます。表が小さいので影響は小さい見込みです（実測なし）。適用は実験の合間にします。`turn_scope` は 14e8cda には無く、ブランチにだけあります。

#### S-5 events の `snapshot_id` 列（監査 DB-D10、未着手）
- 列を NULL 可で追加し、FK は `NOT VALID` で足し、別の移行で VALIDATE します（`ADD FOREIGN KEY` は両方の表で SHARE ROW EXCLUSIVE を取るため）。`data` から列への移し替えはバッチで行い、元の JSON は消しません。参照先が欠けたイベントがあると VALIDATE が失敗します。その場合は壊れた行を直さず（研究データ）、制約を付けません。
- 手間：中。小さなデータ移行が要ります。本番の作業です。

#### S-6 CHECK 制約（効果は小さく、リスクあり）
- 対象：`users.role`、`messages.role`、`plan_snapshots.trigger`、`conversations.title_source`。
- `NOT VALID` は既存行を検査しませんが、新しい書き込みはすぐ検査されます。許す値に漏れがあると、実験中に INSERT が失敗して記録が書けなくなります。適用前に本番で `SELECT DISTINCT` を自分で確かめてください。`events.kind` のように増える列には付けません。実験の合間にだけ行います。
- 書き方：`op.create_check_constraint(..., postgresql_not_valid=True)` が使えます（オフライン出力で `NOT VALID` が出ることを確認）。

#### S-7 追記専用の保護（任意）
- アプリは所有者（chokai）の権限で接続します。所有者は自分の UPDATE・DELETE を REVOKE できますが、自分で GRANT し直せるので強制にはなりません。強制するならトリガ（または別の権限のユーザーで接続）です。
- トリガは行トリガなので TRUNCATE では発動せず、`make db-reset` とテストの TRUNCATE は通ります（PG16 の文書で確認）。止めたければ ON TRUNCATE トリガを付けます。`CREATE TRIGGER` は SHARE ROW EXCLUSIVE で、書き込みを一瞬止めます。
- 将来「events の誤記を直す」運用ができなくなります。`messages` には付けません（次項の物理削除があるため）。

#### S-8 `messages` の物理 DELETE（研究者の判断）
- いま：`repos_pg.py:241` の `delete(_messages)` が repo 内で唯一の DELETE です。画面の取り消し（`cancel_turn`）と、取り消しが先に届いた場合の後始末（`cancel_client_turn`、先取り取消）の 2 経路から、`usecases/conversations.py` の 3 か所で呼ばれます。「入力して取り消した」という事実がデータに残りません（消えるのは利用者が取り消した発話 1 件）。
- 論理化するなら `meta` に `cancelled_at` を書き、`list_messages` と書き出しで除外します。機能の変更に近く、条件の書き忘れの危険も増えるので、判断はあなたにお願いします。

#### 採らないと判断したもの（DB）
既存の serial を identity に付け替える（ID が重複する恐れ。書き出しが ID を使う）、varchar(n) を text に変える、UUIDv7（`uuidv7()` は PG18 で、本番は PG16）、enum 型、参照表、ON DELETE CASCADE、索引の足し替え（実測なしでは根拠が弱く、足りない索引で実害が出るものは見当たらない）。第 5 章に入れてあります。

### 4.5 Python の書き方

#### P-1 ruff の自動修正だけで済む群（段階 1）
- 手本：flask（B・E・F・I・UP・W）、httpx（E・F・I・B・PIE）、fastapi（E・W・F・I・B・C4・UP）は I・UP・B をほぼ全員が入れています。
- いま：現行の選択は違反が 0 の 8 規則だけです。I（import 順）145 件、UP 13 件、RUF021 84 件、RUF100 53 件、RUF022 1 件で、計 296 件が `--fix`（安全な修正）だけで消えます（`--unsafe-fixes` を付けても件数は同じ）。
- 注意（影響）：RUF100 を先に入れると、`# noqa: BLE001 - 理由` の日本語の理由コメントまで消えます（RUF100 53 件のうち 52 が BLE001 の noqa）。BLE001 を同時に入れれば、不要な約 34 個の noqa だけが消え、理由コメントは残ります。import の並べ替えは、import 時の副作用の順序を変えうるので、全テストを 1 回流してください（先頭 import は循環しないので危険は小さい見込み）。
- 手間：小（時間は 1 時間程度。変更は広範囲だが機械的。ファイル数は未集計）。挙動は変わりません。

#### P-2 手直しが要る群（段階 2）
- B・BLE・SIM・C4・RET・PERF・PIE・FURB を足すと、手作業が約 140 件。B008 の 32 件は、`extend-immutable-calls` に `fastapi.Depends` などを入れて消える見込みですが、実際に消えるかは設定を当てて確かめてください。
- `# noqa: BLE001` は 52 個ありますが、ruff が実際に指摘するのは、noqa を無視したとき 36 件で、noqa が有効に働いているのは 18 個です。残り約 34 個は不要です。再送出や `exc_info` つき記録の節は ruff が指摘しません。
- 挙動：B905（`zip(strict=)`）と B023（ループ変数を掴む閉包、20 件のうち 17 件が `planning/assemble.py`）は 1 件ずつ確認が要ります。BLE001 は、ログを足すだけなら変わらず、例外を絞るなら変わりえます。手間：中。FURB167（255 件）、`D`（2,392 件）、全面の `ANN`（1,732 件）、RUF001〜003（日本語の曖昧文字 6,760 件）は入れません。

#### P-3 関数内 import を先頭へ戻す
- 手本：PEP 8（import は先頭）、ruff PLC0415（例外 3 つ：循環の回避、重いモジュールの遅延、特定環境のみの依存）。langgraph の pyproject は、PLC0415 を tests にだけ適用し、本体は「見直していない遅延 import が残っているので除外」とコメントしています。同じ状態の前例です。
- いま：関数内 import が 648 文（`from app...` は 605）。多いのは plan_day.py 116、chat_turn.py 77、edit_ops.py 54。局所だけにある依存のうち、先頭へ出しても循環しないものが約 114 組、循環の内側が 150 組で、強連結成分は 44 モジュールです。
- 直すなら：循環の外側の約 114 組から先頭へ出し、`pyproject.toml` の `per-file-ignores` で PLC0415 を段階的に外します。`langchain_openai` の読み込み（約 1.7 秒、計測は調査時のもの）が理由の遅延は `llm_pool.py` 側に残します。
- 手間：中。
- 挙動・テストへの影響：「変わらない」とは言えません。`edit_ops.py` の `_run_plan_edit` は `from app.catalog.activity_store import get_planning_data` を関数の中で実行し、`tests/test_plan52_edit_ops.py:159-161` は元のモジュール側（`app.catalog.activity_store`）を `monkeypatch.setattr` で差し替えています。先頭へ戻すと `edit_ops` が import 時に元の関数への参照を固定し、この差し替えが効かなくなります。テストの `monkeypatch.setattr` は 306 回あり、同種が他にもある可能性があります（全件は未確認）。戻したあとに全テストを流して、差し替え先を直す作業が含まれます。

#### P-4 注釈の追加は境界の層から
- いま：注釈の欠けた関数は 1577 個中 615 個（`*args`・`__init__` の戻り値を除く定義。含めると 633）。ruff の ANN は 1,732 件のうち usecases に 1,624 件が集中します。basedpyright の baseline は 535 件で、`reportOptionalMemberAccess` など「None の確認漏れ」が約 140 件あります（実行時に `AttributeError` になりうる本物の穴が混じっている可能性があるが、個別には未確認）。
- 直すなら：routers・schemas・crud・core だけに `ANN` を適用し（約 100 件）、`per-file-ignores` で usecases に許可を出します。baseline は None 確認漏れから片付けます。
- 手間：中。注釈だけなら挙動は変わりません。None の確認を足す場合は、不具合の修正なので挙動が変わりえます。

#### P-5 例外の共通基底
- 手本：httpx の `_exceptions.py`（`HTTPError → RequestError → TransportError → ...`）、Polar の `PolarError`、pydantic-ai の `AgentRunError`。
- いま：`except Exception` の節が 83（`BaseException` 2 を含む）。内訳は記録して継続が 61〜62、再送出 4、`pass` のみ 2（ruff の S110 と一致）、ログ無しが 15〜16 です。ログ無しの節の一部は結果のリストに載せており、実際に捨てているものは 16 より少ないはずです（個別には読んでいません）。例外クラスは基底が `Exception`・`ValueError`・`RuntimeError` に散らばっています（個数は数え直していません）。
- 直すなら：`core/errors.py` に `ChokaiError(Exception)` を置き、既存の例外を継承させます（名前の変更は不要）。`S110` の 2 件は直します。
- 手間：小。挙動は変わりません。

#### P-6 長い関数 3 つ（概要）
詳細な分割手順は `survey2/python.md` の 5.1〜5.3 節にあります。ここでは、数え直しで見つかった見落としを反映した要点だけを書きます。

共通の条件：挙動を変えない分割です。分割の前に、イベント列や結果を丸ごと固定する特性化テスト（ゴールデンテスト）を用意します。既存のテストがそれに当たるかは未確認です。

1. `stream_chat_turn`（chat_turn.py:1509〜2362、854 行）
   - 本体：`DoneEvent(` の呼び出しが 25 回あり、うち `highlights=[]` の同形が 21 回、`return` は 26 個です。段 1（`_done()` の共通化）は安全ですが、`highlights` が違う 4 か所（`compute_highlights`、`accepted_highlights` など）は引数を残します。
   - 見落とし（重要）：「各経路は 判定 → plan → token → done → return の同じ形」は半分だけ正しいです。経路の合間に、返さずに状態を作る塊が挟まっています。意図判定（1558〜1583 行付近）は `intent_disagreement` と `preference_adopted` を先に yield し、経路に当たらなければ後続へ流れます。`explicit_plan_request` は `turn.plan_state` を書き換えるだけで return しません。`strip_filler` は `messages` と `turn.user_text` を書き換えて継続します。後段の経路は前の経路が作ったローカル変数（`accepted_spec`、`talk`、`short`、`choice`、`consent`、`resume`、`intake_payload`、`pending_values` など）を読みます。1830 行以降（intake・values）は `payload` が None ならグラフへ落ちる構造で、「返すか None」の形と違います。
   - したがって「`_route_xxx(ctx) -> Reply | None` を順に試す」だけでは表せず、`Reply.extra_events` に `intent_disagreement` を入れる案も成り立ちません（経路に当たらなくても出るイベントのため）。前置きの generator を残し、`TurnContext` に書き込み可能な派生値と、読み書きの順序の取り決めを持たせる必要があります。「段 1 と 3 だけで約 450 行減る」は、非終端の塊が残るので過大の可能性があります。
   - 守るテスト：`stream_chat_turn` を使うテストは 45 ファイル（153 行、呼び出し 75 回）。「イベント列の完全一致」の形かどうかは確認していません。
2. `_run_plan_edit`（`usecases/planning/edit_ops.py:456〜1312`、857 行）
   - 段階の分け方（正規化 → 状態準備 → 即答 → 操作ごとのループ → 組み直し → 返答文 → 記録）は実コードと合っています。
   - 見落とし：`ops` は 468 行付近で `ops = read_ops or ops` と再束縛され、`st` も `apply_conditions` の戻り値で再束縛されるので、正規化の戻り値に再束縛後の `ops` を含める必要があります。`act`（683 行）は反復ごとにループ内で定義され、外側の `st` を `nonlocal` で再束縛し `applied.state = st` も書くので、反復ごとの `applied` との組も移す必要があります。ループ内の `continue` は 30 回前後、`break` が 626 行にあり、`Spec | Valid | Failed | Note | Skip` の判別ユニオン案は `break` と、ハンドラが `included`（767・769 行）や `st` を直接書き換える点を表せません。ハンドラが作業用オブジェクトを直接書き換える形にしないと同じ挙動になりません。`_record` は引数 8 個で、各 early return が違う組を渡すので、`_record_result` への統合は違いを確認してからです。
   - 守るテスト：`run_plan_edit` を使うテストは 19 ファイル（89 行、呼び出し 67 回）。ゴールデンテストは新設の提案で、既存にはありません。
3. `apply_args`（`usecases/plan_day.py:1120〜1579`、引数 15 個・460 行）
   - 呼び出しは本番 3 か所（plan_day.py:2013・2473・3485）なので、`ApplyEnv` への署名変更は小さく済みます。テストは 24 ファイル・111 呼び出しなので、旧署名を受ける `apply_args_compat` ラッパーをテスト側に置くと書き換えが 1 か所で済みます。
   - 見落とし：本体の前半（1133〜1165 行）に `lunch_matches`・`preference_text`・`shape`・`out_dropped` を作る前置きがあり、`args` と `state` を再束縛します。`args` は日付・時刻・体力の各段階で `model_copy` により再束縛され、`d`・`choices`・`time_resolved`・`parsed_utterance` が後の段階で読まれるので、`_apply_date` と `_apply_time` を独立した段階にはできません。`_apply_time_texts` が既に `act` を引数で受けているので、その署名も変わります。

各関数の後半（stream_chat_turn の 1960〜2362 行、`_run_plan_edit` の返答文の組み立て、`apply_args` の後半）は数え直しでも読んでいません。分割の点検は前半までです。

進める順は、小さく安全なもの（`_done()`、`ApplyEnv` の署名）から、`_run_plan_edit` を最後にします（入れ子の閉包を外す作業がいちばん壊しやすいため）。

#### P-7 複雑度・長さの上限
- 手本：pydantic の `max-complexity = 14`、cal.com の 100 行警告。分割が進んだあとに、C901 と PLR0912・0913・0915 を警告で入れます。初日から入れると 300 件超が出ます。

### 4.6 LLM まわり

#### L-1 LLM の構築を 1 つの関数にそろえる
- 手本：langchain-ai/react-agent の `load_chat_model`（utils.py）に集約する形。12-factor agents の Factor 2（プロンプトも呼び出し設定も自分で持つ）。
- いま：`build_chat_model(` の呼び出し元が chat_turn.py:317・335・350、intent_router.py:57、conversation_titles.py:150 の 5 か所で、似た構築が並びます。ただし同一ではなく、`max_retries=0` を渡すのは intent と title の 2 つだけです。chat_turn の 3 つは指定がなく、langchain-openai 1.4.1 の既定は `None`（OpenAI SDK の既定の 2 回）です。`extra_body` や `streaming` の細部も異なります。`active_profile(settings)` を 2 回呼ぶ所もあります。
- 直すなら：`llm_pool.py` に `make_llm(settings, *, temperature, max_tokens, timeout, streaming=False, thinking=False, max_retries=<現行の値>, **extra)` を置き、各 `build_*_llm` を数行にします。`build_title_llm` などは conftest が差し替えているので名前を残します。
- 手間：小（`chat_turn.py`、`intent_router.py`、`conversation_titles.py`、`llm_pool.py`）。
- 挙動への影響：`max_retries` を引数にして現行の値を保てば変わりません。`max_retries=0` に固定すると、本線・書き直し・質問文の 3 つで再試行が 2 回から 0 回に変わります。`llm_extra_body`（`top_k` など）の統合引数も必要です。なお、「OpenAI クライアントは `max_retries=0`」と言えるのは、intent・title・付け替え用 client（llm_pool.py:162）だけです。

#### L-2 プロンプトの置き場所をそろえる
- 手本：react-agent・retrieval-agent-template・open_deep_research はいずれも `prompts.py` にプロンプトだけを置きます。Factor 2「Own your prompts」。
- いま：同じ用途のプロンプトが 8 か所に散っています（`prompts/system.py`、`intent_router.py:25`、`question_writer.py:48`、`value_answer.py:20`、`conversation_titles.py:130`（関数内の f 文字列）、`chat_turn.py:156〜190`、`plan_day.py:2511〜`、`small_talk.py:53`）。
- 直すなら：`usecases/prompts/` に `intent.py`・`values.py`・`question_writer.py`・`title.py`・`answer_repair.py` を作り、元のファイルは import で受けます。文字列は 1 文字も変えず、移すだけです。
- 手間：中。`tests/test_prompt_budget.py`（トークン予算テスト）がそのまま守りになります。
- テストへの影響：テストが `chat_turn.BUDGET_INSTRUCTION` などを直接参照している数は数えていません（未確認）。参照があれば、互換の再 export が要ります。

#### L-3 構造化出力の検証を Pydantic にそろえる
- 手本：retrieval-agent-template の `with_structured_output(SearchQuery)`、LangChain の structured output ガイド。
- いま：`intent_router.py:78` は `Intent.model_validate_json`（strict、`extra='forbid'`）で手本に近く、`value_answer.py` と `question_writer.py` は `json.loads` ＋ `isinstance` の連続です。
- 直すなら：形の検査（型・必須キー）は Pydantic に任せ、意味の検査（evidence が原文に在るか）だけ手書きで残します。
- 影響：まず Pydantic での検証だけを置き換えてください。`response_format`（スキーマ強制）を value_answer・question_writer に広げると出力が変わるので「挙動に影響なし」とは言えず、別の判断です。`with_structured_output` への全面移行は、`Intent` の strict な JSON スキーマと vLLM の相性が未確認なので勧めません。
- 手間：小〜中。

#### L-4 期限と例外処理の形をそろえる
- `asyncio.wait_for` の秒数が呼び出し側に直書きされ（意図判定 3 秒、価値分類 20 秒など）、`CancelledError` の扱いが `value_answer.py` には明示、`intent_router.py` と `question_writer.py` には無い、という不揃いがあります。Python 3.8 以降 `CancelledError` は `BaseException` なので `except Exception` では捕まらず、実害はないはずです（動かしての確認はなし）。小さな共通ヘルパー（`call_with_deadline`）で足ります。手間：小。挙動は変わりません。
- LangGraph の `RetryPolicy` は採りません。付け替えを `PooledChatOpenAI` が持ち、ノード全体の再実行はストリーミング中の出力を二重にしうるためです（推測）。

#### L-5 `build_graph` の入れ子関数を出す
- 手本：react-agent の `call_model(state, runtime)` と `route_model_output`（モジュール関数）、LangGraph の「Smaller nodes are easier to unit test」。
- いま：`build_graph`（chat_turn.py の約 395 行）の中にノード 5 つとルーター 4 つが入れ子です。`_model_for`（約 87 行）は 10 以上の `if` で「どのツールを渡すか」を決め、同種の条件が `intent_router.rule_intent` にも別の並びで書かれています。
- 直すなら：段階を踏みます。①`_model_for` が決める「ツール集合と `tool_choice`」を返す純関数 `choose_tool_mode(...)` に抜く。②`route_*` を出す。③`agent`・`run_tools` を `GraphDeps` 経由にする。
- 手間：大。1 回に 1 関数だけにします。守りは、`ScriptedChatModel` が `seen_tools` と `seen_tool_choice` を記録する既存のテスト（tests/test_chat_turn.py）です。段 ① の前後でその記録が一致することを確かめます。

### 4.7 テスト

#### T-1 `ScriptedChatModel` をテストファイルから出す
- 手本：pytest 公式の factory as fixture、SWE book の「実物が無理なら fake」。
- いま：偽モデルが `tests/test_chat_turn.py:27` にあり、定義元を除く 27 ファイルが import します。書き方が `from tests.test_chat_turn import ...` と `from test_chat_turn import ...` の 2 通りです。
- 直すなら：`tests/fakes/llm.py` に移し、`conftest.py` に `make_llm` の factory fixture を置きます。
- 手間：中（27 ファイルの import 書き換え）。テストの内容は変わりません。件数が同じことで移動の正しさを確かめます。

#### T-2 最遅の 1 件を測ってから切る（判断が要る）
- 手本：pytest の `--durations=20 --durations-min=1.0`（https://docs.pytest.org/en/stable/how-to/usage.html）、Google の「small tests は速く」。
- いま：監査（docs/24_tech_audit.md:42）の実測で、`test_safety_invariants_time_grid_sampled` が 198 秒、全体の約 46%（全体 7 分 8 秒）で、次は 4 秒です。再測定はしていません。多数の小さなテストは速く、遅いのは外れ値 1〜2 件です。実体は `tests/test_planning_invariants.py` の `_run_time_grid(days_step=3)` で、全日版は `slow` に回っています。
- 直すなら：格子を粗くするか、毎回回す版を代表日だけにします。ただし安全の不変条件の網羅度が下がるので、あなたの判断が要ります。内訳（`plan()` 1 回の時間と格子の件数）は未計測です。
- 手間：小〜中。

#### T-3 ファイル名を機能名に（量が多いので最後）
- いま：テストファイルのおよそ 3 割が `test_plan61_...`・`test_round4_fixes` のように開発計画やラウンドの番号で名づけられています（52 ファイルという数は数え直していません）。同じ機能のテストが 3〜4 ファイルに分かれる例があります。
- 直すなら：移動と改名だけ（テスト本体は触らない）。`--import-mode=importlib` に切り替えると同名ファイルが許されますが、`from tests.xxx import` と `pythonpath=["."]` の併用が壊れないかは未確認です。移動前に確かめてください。
- なお、関数名の重複 9 組は pytest の制約と関係ありません（制約があるのはファイル名）。

#### T-4 弱い assert と `ids=`
- 「真偽だけ」の assert が 5 件（`test_placeless.py:40`、`test_plan61_intake.py:29,34,301,450`）。具体的な値の比較に直します。
- `ids=` は 29 か所（18 ファイル）で使用済みです。非 ASCII の parametrize ID は既定でエスケープされ、失敗時に読みにくいので、日本語の入力例には `pytest.param(..., id=...)` を付けます。手間：小。

#### T-5 画面テスト：`chat-input`・`chat-send` の取得をヘルパーに
- 手本：Testing Library は `ByRole` を「top preference for just about everything」とし、`ByTestId` は role や text で取れないときだけとします（https://testing-library.com/docs/queries/about/）。
- いま：`(get|query|find)(All)?By*` の内訳は、ByRole 722（35%）、ByTestId 1,044（51%）、ByText 259、ByLabelText 34。`chat-input` と `chat-send` の 2 つで約 150 か所です。
- 直すなら：`test/helpers/` に `chatInput()`・`sendButton()` を作り、中身だけ `getByRole` に変えます。1 行で 150 か所が変わります。言語は `test/setup.ts` が ja に戻しているので扱えます。
- 手間：小〜中。`userEvent`（739 回の `fireEvent` を置き換える）は追加パッケージなので紹介のみです。`className`・`querySelector` による検査（67 行・135 行）は、レイアウトの確認が目的で jsdom に代替がないため、直さず、実ブラウザのテスト（監査 FE-F12）の対象にします。

#### T-6 外部 LLM の遮断を 1 か所に
- conftest の autouse が遮断しているのは題名と意図判定の 2 か所です。新しい LLM 呼び出しを足すと塞ぎ忘れる恐れがあります。`build_chat_model` の 1 か所で止める形（pydantic-ai の `ALLOW_MODEL_REQUESTS = False` 相当）にできます。手間：小。

### 4.8 React と TypeScript

#### F-1 tsconfig を段階的に厳しくする
| 段階 | 追加するオプション | エラー数 | 判断 |
|---|---|---|---|
| T1 | `noUnusedLocals`・`noUnusedParameters`・`noImplicitReturns`・`allowUnreachableCode: false` | 0 | 入れてよい（型だけ） |
| T1 | `verbatimModuleSyntax` | 0 | 条件つき（下記） |
| T2 | `noImplicitOverride` | 2（`LazyPlanMap.tsx` の Error Boundary） | `override` を 2 か所に付けるだけ |
| T3 | `noUncheckedIndexedAccess` | src 139、test 350 | 手本は assistant-ui だけ。ファイルごとに |
| T4 | `exactOptionalPropertyTypes` | src 53 | 見送り |
| T5 | `noPropertyAccessFromIndexSignature` | src 64〜65 | 見送り |

- 手本：実プロジェクトは多くが `strict` 止まりで、`noUncheckedIndexedAccess` と `exactOptionalPropertyTypes` を使うのは assistant-ui（`@tsconfig/strictest` を継承）だけでした。そのうえ assistant-ui 自身が `noPropertyAccessFromIndexSignature` を明示的に false にしています。T4・T5 を採らない根拠になります。
- 影響：`verbatimModuleSyntax` は、esbuild（Vite・Vitest）が tsconfig から読み取り、import の消し方を変えます（値の import は未使用でも残る）。`noUnusedLocals` が 0 件で、型のみの import がすでに `import type` なら実質同じはずですが、`vite build` の出力比較はしていません。入れる前に出力を比べてください。T3 の修正は「型の変更」ですが、直し方（`??` や早期 return）は実行時の分岐になります。「変わらない」ではなく、「型の変更で、直しの中身は実行時の分岐」と考えてください。

#### F-2 eslint
- 現行は警告 91 件・エラー 0 です（`no-floating-promises` 47・`await-thenable` 3 はテスト、`exhaustive-deps` 15、`only-export-components` 13、`no-misused-promises` 13 は src）。
- テストの `no-floating-promises` と `await-thenable`（50 件）を error に上げる（`await` か `void` を付ける）。テストのみの変更です。
- `recommended-type-checked` を採ると src で約 67 件が出ますが、このうち `no-misused-promises` 13 件は現行設定で既に警告なので、新規に増えるのは約 54 件です。`no-unnecessary-type-assertion` 11 件は `--fix` で自動修正できます。
- `exhaustive-deps` を error にして `eslint-disable` 8 件を 0 にするのは、F-3 の分割のあとに行います（18.3.1 には `useEffectEvent` が無く、「最新の関数を入れる ref」か、effect の分け直しで直します）。
- 手本：cal.com の 100 行警告（`noExcessiveLinesPerFunction`）は一部で off にされています。ESLint 組み込みの `max-lines-per-function` を 150 行程度で warn にする手があり、対象は 9 関数です。

#### F-3 ChatScreen の分割（9 段階の概要）
詳細は `survey2/frontend.md` の第 5 節（切り出し先の全体図・状態の行き先・9 段階）にあります。ここでは要点と、数え直しで分かった注意だけを書きます。

- 規模：`ChatScreen.tsx` は 1838 行、関数本体が 185〜1704 行目の 1520 行。`useState` 38、`useRef` 36、effect 18（`useEffect` 13 ＋ `useLayoutEffect` 5）、props 12。見た実プロジェクトで画面ファイルに状態 74 を置くものはありません（多くても 10、他は 2〜3）。スクロール追従は vercel・lobehub・assistant-ui の 3 つとも独立フックです。
- 効くのは、effect の数ではなく責務の散らばりです。別の状態を直すだけの effect は 3 本（232・241・1034 行）で、同期的に setState する effect は 6 本（232・241・420・873・1034・1349 行）です。スクロール関連の 9 本が 1 つの責務のまま本体に散っているのが本体です。
- 設計は、①型と純関数を `lib/` へ（段階 0）、②`UserMenu`・`MobileDrawer`・`Composer` を部品へ（段階 1）、③小さなフックと純関数（段階 2〜4）、④`useChatScroll`・`usePlanActions`・`useChatTurn`（段階 5〜7）、⑤`messagesReducer` と二重管理の解消（段階 8〜9）です。

数え直しで見つかった見落とし（段階を始める前に必ず読んでください）：
1. 「移すだけ」の段階（0〜4）でも、既存テストはそのままでは通りません。ChatScreen.tsx を文字列として読んで検査するテストが 2 つあります。
   - `test/plan19.chat.styles.test.ts:22-26`：`max-w-[680px]` がちょうど 3 回であること、`<ToolTrace key={m.revealId} entries={...}` の 1 行が含まれること（1553 行付近の `MessageRow` の領域）を検査します。段階 4（`rowVisibility`）と `MessageRow.tsx` で動きます。
   - `test/plan21.surfaces.test.ts:18-21`：`chat-header-title truncate whitespace-nowrap`（ヘッダー、1481 行）と `max-w-[30vw] truncate whitespace-nowrap`（UserMenu、1753 行）を含むことを検査します。段階 1 で UserMenu を別ファイルへ移すと失敗します。
   - 読む先のファイルを書き換える小さな修正が、各段階に要ります。「守るテスト 22 ファイル」のうち、ChatScreen を描くテストは 20 ファイル（約 330 件）で、残り 2 がこのソース文字列テストです。
2. `useChatScroll` と `useChatTurn` は相互に依存し、「ref はそのまま移すだけ」では済みません。`anchorLatestUser`（243・279・524・927・946 行）、`freeAnswerAnchorRef`、`hasSubmittedRef`（280・295・359 ほか 9 か所）、`setTailSpacerHeight`、`revealPlanRef`、`composerInset` が submit・openConversation・新規会話・appendPlanNote・handlePlanAction・描画から直接使われます。420 行目の effect は `messages`・`pending`・`streamingText`・`toolTrace` を読むので、`useChatScroll` は `useChatTurn` の状態に依存し、`useChatTurn` の submit は `useChatScroll` の `anchorLatestUser` を呼びます。呼び出し順が循環するので、片方を ref 越しに渡す設計が要ります。フックの入出力は 10 数個になります。
3. `turnTrace` の対象が広く、`toolTraceRef.current =` の代入は 12 か所（542・587・606・608・635・658・665・696・698・701・737・808 行）あります。純関数に出せるのは右辺だけで、ref への書き込みと state 更新は呼び出し側に残ります。
4. `MobileDrawer` は、後始末が `menuRef.current?.focus()`（219 行）で、`menuRef` はヘッダーのボタン（1480 行）にあり、`setDrawerOpen(false)` が 1000・1442・1463 行の別の箇所からも呼ばれます。`menuRef` と `close` を props で渡す必要があります。
5. 段階 5 と 7 は jsdom ではレイアウトを測れないので、実ブラウザでの確認（スマホ幅で送信 3 回程度）が要ります。段階 8・9 は挙動に関わるので、あなたの判断を待つのが妥当です。

- 手間：大。段階 0 から 4 は小〜中、段階 5〜7 は大です。

#### F-4 画面コードの粗（分割と独立に直せるもの）
- `ChatStreamEvent`（chat-stream.ts:169）は判別付きユニオンとして定義されているのに、どこからも使われず、`as unknown as` が 5 回（296・299・301・302・312 行）あります。型述語を数か所に置いて絞るのが、ライブラリを足さない手本どおりの直し方です。
- `hasSubmittedRef.current` を描画中に読んでいます（ChatScreen.tsx:1621）。react.dev は「Don't read or write `ref.current` during rendering」と書きます（初回に一度だけ初期化する例外あり）。
- `mountedRef`（307・334 行）は true に戻されません。`main.tsx` が StrictMode を使っていないので、今は表に出ません。開発で StrictMode を付けるとすべての更新が捨てられる形になる、というのは読みからの推論で、試していません。
- 本番コードが `data-testid` を検索に使う箇所は、ChatScreen.tsx:181・216・392・395・396・1120 と PlanPanel.tsx:749 の少なくとも 7 行です。属性自体はテストが使うので残し、検索を ref に置き換えます。
- メッセージ行の `key={i}`（ChatScreen.tsx:1550）は、質問を発話の前に差し込む箇所があり、内部状態を持つ子の位置がずれるおそれがあります（再現はしていません）。
- `PlanPanel.tsx`（617〜627 行）と `PlanOverlay`（725〜736 行）は、`useCardMapLink`・`useRouteSearch`・`routeOpen`・`routeSave`・`routeDraft` が同一の丸写しです。`usePlanWorkspace` のようなフック 1 つにまとめられます。手間：中。挙動は変わりません。
- 各項目の手間は小〜中で、分割より前に行えます。

---

## 5. 採らないと判断したもの（理由つき）

| 項目 | 分野 | 理由 |
|---|---|---|
| ドメイン別ディレクトリへの改装 | API | zk 自身が小規模は型別でよいと書く。routers 14 本で問題なし |
| Polar 型の自前 `APIRouter`、lifespan State | API | 規模が違う。`get_repos()` を使う箇所が広く、変更が大きい |
| `get_settings` を `Depends` に | API | 実プロジェクトはモジュール変数のまま。chat.py:236 だけ直接呼び |
| ルーター全体への `dependencies=[Depends(current_user)]` | API | 値を使わないルートが少数で効果が小さい |
| RFC 9457 への全面移行を先にやること | 契約 | 実プロジェクトに problem+json の例が見つからない。まず `code` を足す加算形 |
| 標準 `EventSourceResponse` への置換 | 契約 | 開始前の 4xx・lease 返却と合わない。型の整理を先に |
| `Last-Event-ID`・`retry:`・`EventSource` | 契約 | fetch の POST で読むため再接続の仕組みが使えない |
| API のバージョニング、HATEOAS、ETag/If-Match | 契約 | 画面と API が同じデプロイ。Zalando も HATEOAS の水準 3 は非推奨 |
| 全 POST への Idempotency-Key ヘッダ | 契約 | 草案段階。再送が問題になるのは /chat と /plans/saved に限られ、既に別の鍵がある |
| cursor ページング、裸の配列の変更 | 契約 | 一覧は 50 件頭打ち。実際に重くなってから（監査 A08） |
| Hey API・Orval・`openapi-fetch`、TanStack Query | 契約・画面 | 入れ替えに当たる |
| 画面の自動再試行 | 契約 | 手動ボタンで足りている。POST /chat は自動再送しない |
| `extra="forbid"` を基底に | 契約 | 実プロジェクトは付けず、古い画面で 422 の恐れ |
| ORM への乗り換え、`Depends(get_db)` 化 | DB | 対象外。LLM 待ちの間も接続を持つ形になりやすい |
| AsyncConnection への全面移行 | DB | テスト fixture の書き換えが大きく、得が小さい |
| 実行ごとの別 DB 作成 | DB | `_test` 名の検査で保護済み。並列化しない限り不要 |
| 既存の serial を identity に、varchar(n) を text に | DB | 付け替えの失敗で ID が重複する恐れ。得が小さい |
| UUIDv7 | DB | `uuidv7()` は PG18。本番は PG16 |
| enum 型、参照表、ON DELETE CASCADE | DB | enum は値を消せない。CASCADE は研究データが連鎖で消える |
| 索引の足し替え | DB | 実測なしでは根拠が弱く、実害のある欠落は見当たらない |
| `ruff` の D・全面 ANN・FURB167・RUF001〜003・PLR2004 | Python | 件数が多く効果が小さい。日本語の docstring・文言と相性が悪い |
| Google の「モジュール単位でだけ import」 | Python | この repo も fastapi・httpx・flask も `from x import name` を使う |
| 型検査の strict への一括移行 | Python | baseline 方式で新規の違反だけ止める現行が現実的 |
| 関数を数行に刻む（Fowler の半ダース行） | Python | 約 40 行を警告線にし、上位だけ直す |
| クラス階層で `plan_day` の経路を表す | Python | 25 個のクラスは classitis になる。関数と一覧で足りる |
| DI フレームワーク、structlog | Python | 依存の追加。Cosmic Python 自身も手書きで足りるとしている |
| LangGraph `RetryPolicy`・`Command`・サブグラフ、`create_agent` | LLM | 付け替えの設計と衝突、または入れ替え |
| プロンプトの外部ファイル化（YAML・Jinja）、LangSmith | LLM | Python の文字列のほうが予算テストと並べて追える。追加サービス |
| pytest-xdist・Hypothesis・user-event・Playwright の導入 | テスト | 追加パッケージ。紹介のみ |
| 同形の本体の機械的な統合 | テスト | 同形は約 21 関数（下限）。DAMP の考え方で無理にまとめない |
| Context・zustand・Redux、Zod | 画面 | props の段数が 2 段で足り、自前フロントと自前バックエンドでは Zod は通常使わない |
| `@tsconfig/strictest` の丸ごと継承、`exactOptionalPropertyTypes` | 画面 | 手本は assistant-ui（ライブラリ向け）だけ |
| `features/` 型へのフォルダ再編 | 画面 | 向きは既に守られている。lint で守らせれば足りる |
| React Compiler、`useChat` などの SDK | 画面 | ビルドの変更・入れ替え。考え方（`status` の 4 値）だけ参考 |
| ストリーミング中の再描画の最適化 | 画面 | 性能の話で範囲外。計測してから、分割のあとに |

---

## 6. 進める順番の案

「実験の合間」は、参加者が使っていない時間という意味です。変更ファイル数は、調査で数えた値か、それに基づく目安（推測）です。ファイル数が「未集計」のものは、機械的な変更で広範囲に及ぶことを示します。

### 6.1 第 1 段：挙動もテストも変えずに済むもの

| 項目 | 変更ファイル数 | 影響するテスト | あなたの判断・作業 |
|---|---|---|---|
| ruff 段階 1（I・UP・RUF021・RUF022、BLE と RUF100 は同時） | 未集計（機械的）。`pyproject.toml` ＋ app 配下 | 全テストを 1 回流す | 不要。コミットを分ける。RUF100 を単独で先に入れない |
| tsconfig T1（`noUnused*`・`noImplicitReturns`）と T2（`override` 2 か所） | 設定 1 ＋ `LazyPlanMap.tsx` | 型検査（`tsc`）のみ | 不要 |
| `verbatimModuleSyntax` | 設定 1 | `vite build` の出力前後比較（未実施） | 比較してから入れる |
| eslint：`no-unnecessary-type-assertion` 11 件を `--fix` | 数ファイル（未集計） | 画面の vitest 全体 | 不要 |
| `main.py` の関数内 import 6 行を先頭へ | 1 | 全テスト（循環の有無を実行で確認） | 不要 |
| SSE の型表の整備（`turn`・`queue`・`result`・`chat_capacity`）と docs/04 追記 | 3〜4（schemas/chat.py、docs/04、必要なら chat.py・plan.py） | 型の出力が既存イベントすべてに合うこと | 不要 |
| データ辞書の文書化（S-1）と、エクスポートの種類との突き合わせテスト 1 本 | 文書 1 ＋ テスト 1 | 新規テストのみ | 不要。本番に触れない |
| 移行の運用規則の文書（S-2）、`naming_convention` の定義だけ（S-3） | 文書 1、`models.py` 1 | `alembic upgrade head`（オフライン `--sql`）で差分がないこと | 不要。`alembic check` は実 DB でのみ可 |
| 0003・0004 の書式をそろえる | 2 | `upgrade head` が通ること | 不要（リビジョン ID と内容は変えない） |
| 例外の共通基底 `ChokaiError`、`S110` の 2 件 | `core/errors.py` ＋ 数ファイル | 例外を使うテスト | 不要 |
| LLM 構築の集約 `make_llm`（`max_retries` を引数に） | 4 | conftest が `build_title_llm` などを差し替えているので名前を残す | 不要。`max_retries` を 0 に固定しない |
| 新規の弱い assert 5 件、`ids=`（T-4） | テスト数ファイル | 該当テストのみ | 不要 |

### 6.2 第 2 段：テストの手直しが要るもの

| 項目 | 変更ファイル数 | 影響するテスト | あなたの判断・作業 |
|---|---|---|---|
| 依存の別名（`CurrentUser`・`ConversationId`）（A-1） | `_deps.py` ＋ routers 10 | `tests/test_planning_review_backend.py:228-236`（`Path` の default を取り出す検査）を書き換え | 不要。OpenAPI 出力の前後比較は未実施なので、実行して比べる |
| chat_busy の集約（A-2） | 4 | `tests/test_planning_review_backend.py:238-255`（`router.chat` の直接呼び出し）を書き換え | 不要。SSE 内の 2 か所は残る |
| エラー形の加算（C-1）と画面の `asProblem` | backend は例外・ハンドラ・各ルーター、画面は `api.ts` ほか | `tests/test_conversations.py:401,1089,1126`（本体の完全一致）を書き換え | `exc.headers` と dict の `detail` を保つこと。LoginScreen の判定も同時に |
| 201 化・204 化（C-6） | `conversations.py`、`accounts.py`、docs/04、テスト | `test_conversations.py:583`、`test_accounts.py:122` を書き換え | 不要 |
| update・delete・rename を usecases へ（A-3） | 4 | 既存の会話・保存プランのテスト（`update` の 404 と 409 の判定が保たれること） | 不要 |
| 画面の fetch の整理（C-7） | 6（`api.ts` ＋ 5） | 既存の vitest（admin・conversations の挙動差を確認） | 不要 |
| 関数内 import の先頭化（P-3、循環の外側約 114 組） | 多数（未集計） | `tests/test_plan52_edit_ops.py:159-161` ほか、`monkeypatch.setattr` の差し替え先 | 全テストを流して差し替え先を直す。遅延 import が必要な `llm_pool.py` 側は残す |
| ruff 段階 2（B・BLE・SIM ほか、約 140 件） | 未集計 | B905・B023 は個別に確認 | BLE001 の絞り込みは挙動が変わりえるので個別に判断 |
| プロンプトの集約（L-2） | 6〜8 | `tests/test_prompt_budget.py`、定数を直接参照するテスト（数は未確認） | 不要 |
| `ScriptedChatModel` の移動（T-1） | 28 | 27 ファイルの import | 不要 |
| `update_conversation` の食い違い解消（D-4） | 3（repos_memory.py か repos_pg.py、`repo_contract.py`、必要なら呼び側） | 契約テストの追加 | どちらの挙動に揃えるか |
| ChatScreen 段階 0〜4（F-3） | 各段階で 2〜4（新規ファイル ＋ ChatScreen ほか） | `test/plan19.chat.styles.test.ts`・`test/plan21.surfaces.test.ts`（ソース文字列検査）と、ChatScreen を描く 20 ファイル | 不要。1 段階 1 コミット |
| `stream_chat_turn` 段 1（`_done()`）、`apply_args` の `ApplyEnv` | 1〜3 | 特性化テストの新設。`apply_args` は 111 呼び出し（互換ラッパーで 1 か所に） | 不要 |
| tsconfig T3（`noUncheckedIndexedAccess`、src 139 件） | 約 5 ファイルに集中（AreaMapSheet 42、answer-highlights 35 ほか） | 画面の vitest | 型の変更だが、直し方次第で実行時の分岐が増える |
| eslint：テストの floating promise 50 件 | テスト数ファイル | 該当のテスト | 不要 |
| 画面テストのヘルパー化（T-5） | 1 ＋ 利用側 | 画面の vitest 全体 | 不要 |
| PlanPanel／PlanOverlay の丸写しをフックに | 2 | `plan.test` ほか | 不要 |
| 画面コードの粗（F-4）のうち `ChatStreamEvent` の型述語化 | 2〜3 | `chat-stream` のテスト | 不要 |

### 6.3 第 3 段：設計の判断や本番 DB の作業が要るもの

| 項目 | 変更ファイル数 | 影響するテスト | あなたの判断・作業 |
|---|---|---|---|
| `transaction()`（D-1） | 約 5（repos_pg.py、repos_memory.py、repos.py、usecase 2）＋ 契約テスト | 契約テスト、同時 10 本の `add_snapshot` | PostgreSQL で動かして確かめる。LLM 待ちをブロックの中に入れない。挙動が変わるので適用の時期を決める |
| `PUT /auth/interests` の置換化 | 3〜4 | 嗜好のテスト | 会話で学習した嗜好との関係を設計する。実験中は避ける |
| messages の物理 DELETE を論理化（S-8） | repos_pg.py ほか読む側すべて | 取り消しのテスト | あなたの判断。データへの意味が変わる |
| `audit/idempotency` の 0005 の適用 | ブランチの移行 | DB テスト | 判断待ちのブランチ。本番適用の前にバックアップ、実験の合間 |
| events の `snapshot_id` 列（S-5） | 移行 1 ＋ 書き出し | 書き出し・DB のテスト | 本番の移行。バックアップ。参照切れがあれば VALIDATE せず保留 |
| CHECK 制約（S-6） | 移行 1 | 書き込み系のテスト | 本番で `SELECT DISTINCT` を確認してから。実験の合間のみ |
| 追記専用トリガ（S-7） | 移行 1 | `make db-reset` とテストの TRUNCATE が通ること | 任意。誤記の訂正の運用方針と相談 |
| `naming_convention` の実 DB 確認 | — | — | 実 DB で `alembic check` を実行する作業 |
| 制約名による判定（D-2）の採用 | 1 | DB テスト | 本物の PostgreSQL で 1 回通す。SQLAlchemy 2.0.x の下限をどうするか |
| エンジンの `command_timeout`（D-3） | 1 | 重い書き出し | 重い処理を切らないか確認 |
| `_run_plan_edit` の分割（P-6） | 1〜3 | 19 ファイル（89 行）、ゴールデンテストを新設 | 最後に行う。入れ子の閉包を外す作業が最も危険 |
| 44 モジュールの循環の解消（監査 BE-A04） | 多数 | 全体 | 共通の型を下位へ移す設計の判断 |
| `build_graph` の入れ子を出す（L-5）、`stream_chat_turn` の経路の整理 | 1〜2 | `ScriptedChatModel` の記録、イベント列の完全一致 | 1 回に 1 関数ずつ |
| ChatScreen 段階 5〜9（F-3） | 数ファイル ＋ 新規フック | ChatScreen を描く 20 ファイル、実ブラウザでの確認 | 実ブラウザで確認。段階 8・9 は挙動が変わりうるので判断 |
| 最遅の 1 件のテスト（T-2） | 1〜2 | `test_planning_invariants.py` | 網羅度の下げ幅の判断 |
| 他のローカルブランチ（safety・export-pseudonym・offload）の扱い | — | — | 判断待ちのまま。移行を持つのは idempotency だけ |
| `extra="forbid"`（入力モデル） | 数ファイル | 画面が送るキーを先にテストで固定 | 古い画面の影響を考えて判断 |

---

## 7. 確かめられなかったこと

- 実 DB では何も確かめていません。本番・評価用の `alembic_version`、FK・PK の実名、INVALID な索引、各表の件数と実データの値、`alembic check` の結果、文字コード、`pg_hba.conf` は未確認です。
- PostgreSQL と asyncpg 上での `transaction()` の動作は未確認です。同期の sqlite と、SQLAlchemy の非同期層のコード読解までです。「失敗でトランザクションが中止状態になる」挙動と、READ COMMITTED でのやり直しも実測していません。
- 部分一意索引の違反で `constraint_name` に索引名が入ること、SQLAlchemy 2.0.x での `orig.__cause__` の形は未確認です。
- pytest・vitest・`vite build` は実行していません。収集件数（docs/24 の記載は 8613）、198 秒の再測定、`verbatimModuleSyntax` を入れたビルド出力の差は未確認です。
- OpenAPI の出力が別名導入で同じになるか、`app.openapi()` が DB・設定なしで通るか、重複 operationId の警告が出るか、SSE の例外が開始前の 4xx にならないか、は動かして確かめていません。
- `from __future__ import annotations` のモジュールで `Annotated` の別名が動くことは、公式と実プロジェクトの形からの推測です。
- ruff の PL・ANN・RUF など段階 1 以外の群の件数は、再実行していません。`extend-immutable-calls` で B008 が実際に消えるかは未確認です。
- 関数内 import の先頭化で壊れるテストが、確認した 1 例のほかに何件あるか（`monkeypatch.setattr` 306 回のうち）は未確認です。
- `stream_chat_turn`・`_run_plan_edit`・`apply_args` の後半は読んでいません。これらを使うテストが返答文やイベント列の完全一致を見ているかも、1 件ずつは読んでいません。
- 同形のテスト本体 21 関数、assert の無い 9 件、テストファイル名の 3 割（52 ファイル）という数は、方法が妥当でも再実行していません。`importlib` モードへの切り替えが既存の import を壊さないかも未確認です。
- 例外クラスの個数（9 個）、`core` と `crud` の層の逆流の指摘は、数え直しの対象外でした。
- フロントの未確認：react-hooks 6 以降の新規則（`set-state-in-effect` など）の件数、React 18 での動作、StrictMode での `mountedRef` の実害、`key={i}` でずれる再現、ストリーミング中の再描画の実測、`no-unnecessary-condition` 92 件の全件分類は未実施です。
- 外部資料：GitHub の「私的資源は 403 でなく 404」の記述、Zalando の個別ルール番号、AIP-134・136・154・155・158 の個別の文言、Microsoft Graph、MDN の Baseline の日付、OpenAPI 3.2 の細部は確かめられませんでした（この文書では使っていません）。patterns.dev は DNS 失敗、sitepoint は 403、Google Testing Blog の 3 本は本文が取れずコメント欄のみ、Khorikov の本文と Ousterhout の本そのものは未読です。
- 実プロジェクトの設定は、要約つき取得を経由したものがあります。fastapi の ignore、polar の `target-version`、ruff 本体の select は、採用前に原文で確かめてください（flask・httpx・fastapi・pydantic・pydantic-ai・langgraph の設定は raw で原文確認済み）。

---

## 8. 出典の一覧（調査で実際に開いた URL）

### 規格・標準
- https://www.rfc-editor.org/rfc/rfc9457.html
- https://www.rfc-editor.org/rfc/rfc9110.html
- https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/
- https://html.spec.whatwg.org/multipage/server-sent-events.html
- https://spec.openapis.org/oas/v3.2.0.html

### API の設計指針
- https://google.aip.dev/121 、/122 、/131 、/132 、/133 、/134 、/135 、/136 、/154 、/155 、/158 、/164 、/193
- https://raw.githubusercontent.com/microsoft/api-guidelines/vNext/azure/Guidelines.md
- https://opensource.zalando.com/restful-api-guidelines/
- https://docs.stripe.com/api/errors 、/api/idempotent_requests 、/api/pagination
- https://docs.github.com/en/rest/using-the-rest-api/troubleshooting-the-rest-api
- https://developers.openai.com/api/docs/guides/streaming-responses
- https://platform.claude.com/docs/en/build-with-claude/streaming

### FastAPI・OpenAPI・型生成・ブラウザ API
- https://fastapi.tiangolo.com/tutorial/bigger-applications/
- https://fastapi.tiangolo.com/tutorial/dependencies/ （classes-as-dependencies、sub-dependencies、dependencies-in-path-operation-decorators、global-dependencies、dependencies-with-yield の各ページ）
- https://fastapi.tiangolo.com/tutorial/handling-errors/
- https://fastapi.tiangolo.com/tutorial/response-model/
- https://fastapi.tiangolo.com/tutorial/server-sent-events/ 、https://fastapi.tiangolo.com/reference/sse/
- https://fastapi.tiangolo.com/tutorial/background-tasks/
- https://fastapi.tiangolo.com/advanced/additional-responses/
- https://fastapi.tiangolo.com/advanced/testing-dependencies/
- https://fastapi.tiangolo.com/advanced/events/
- https://fastapi.tiangolo.com/advanced/generate-clients/
- https://fastapi.tiangolo.com/advanced/path-operation-advanced-configuration/
- https://openapi-ts.dev/introduction 、/cli 、/openapi-fetch/
- https://heyapi.dev/openapi-ts/get-started 、/openapi-ts/clients/fetch
- https://developer.mozilla.org/en-US/docs/Web/API/AbortSignal/timeout_static 、/any_static

### FastAPI の実プロジェクト（コミット固定）
- https://github.com/fastapi/full-stack-fastapi-template/tree/a79cf1cd4c4b3884b24a9361844726736ae423fb
- https://github.com/polarsource/polar/tree/bc86c6e585b4847171d5cb94de30e37db0050813/server/polar
- https://github.com/Netflix/dispatch/tree/dd2837e82a0bf5565b1b4b4b91ea30b7262d4061
- https://github.com/zhanymkanov/fastapi-best-practices/blob/5e00aa6095521f0d00e4eec2ef0afa44cd566af4/README.md
- https://github.com/Kludex/fastapi-tips/blob/a263df9b885a42a2c6446927eeb2a855c13b4871/README.md

### DB・移行
- https://wiki.postgresql.org/wiki/Don%27t_Do_This
- https://www.postgresql.org/docs/16/sql-altertable.html 、/explicit-locking.html 、/ddl-priv.html 、/functions-uuid.html 、/sql-truncate.html 、/sql-savepoint.html 、/functions-datetime.html
- https://www.postgresql.org/docs/current/ （ddl-constraints、ddl-identity-columns、sql-createindex、indexes-intro・indexes-types・indexes-multicolumn・indexes-ordering・indexes-expressional・indexes-partial・indexes-index-only-scans、datatype-datetime・character・json・numeric・enum・uuid、manage-ag-templatedbs の各ページ。版は current）
- https://squawkhq.com/docs/rules と個別ページ（adding-field-with-default、adding-not-nullable-field、adding-foreign-key-constraint、constraint-missing-not-valid、require-concurrent-index-creation、prefer-bigint-over-int、prefer-robust-stmts、require-timeout-settings、require-lock-timeout、disallowed-unique-constraint、prefer-text-field、prefer-identity、ban-drop-column、ban-drop-not-null、changing-column-type、transaction-nesting）
- https://github.com/ankane/strong_migrations
- https://docs.gitlab.com/development/migration_style_guide/ 、https://docs.gitlab.com/development/database/constraint_naming_convention/
- https://postgres.ai/blog/20210923-zero-downtime-postgres-schema-migrations-lock-timeout-and-retries
- https://alembic.sqlalchemy.org/en/latest/ （cookbook、batch、naming、autogenerate、api/runtime、ops の各ページ）
- https://docs.sqlalchemy.org/en/20/ （core/connections、dialects/postgresql、orm/session_transaction、orm/extensions/asyncio、core/pooling、core/exceptions、tutorial/data_insert の各ページ）
- https://magicstack.github.io/asyncpg/current/api/index.html
- https://brandur.org/soft-deletion
- https://www.crunchydata.com/blog/enums-vs-check-constraints-in-postgres
- https://supabase.com/docs/guides/ai-tools/ai-prompts/code-format-sql
- https://github.com/RootSoft/Database-Naming-Convention/blob/master/README.md
- https://github.com/dbfixtures/pytest-postgresql
- 実プロジェクト：polarsource/polar（kit/db の postgres.py・locking.py、middlewares.py ほか）、fastapi/full-stack-fastapi-template（core/db.py、crud.py、tests/conftest.py）、Netflix/dispatch（database/core.py、tag/service.py）、cosmicpython/code（unit_of_work.py ほか）、sqlalchemy/sqlalchemy（examples/asyncio/basic.py）、nsidnev/fastapi-realworld-example-app、alan-turing-institute/rctab-api

### Python の書き方
- https://google.github.io/styleguide/pyguide.html
- https://peps.python.org/pep-0008/
- https://docs.python.org/3/library/typing.html 、/asyncio-task.html 、https://docs.python.org/3/howto/logging.html
- https://pydantic.dev/docs/validation/latest/concepts/performance/
- https://docs.astral.sh/ruff/linter/ 、/default-rules/ 、/settings/ 、/rules/import-outside-top-level/ 、/rules/raise-vanilla-args/ 、/rules/function-call-in-default-argument/ 、/rules/function-uses-loop-variable/
- https://martinfowler.com/bliki/FunctionLength.html
- https://refactoring.com/catalog/introduceParameterObject.html 、/splitPhase.html 、/replaceConditionalWithPolymorphism.html 、/decomposeConditional.html
- https://web.stanford.edu/~ouster/cgi-bin/cs190-winter18/lecture.php?topic=modularDesign
- https://rhodesmill.org/brandon/slides/2014-07-pyohio/clean-architecture
- https://www.destroyallsoftware.com/captions/talks/boundaries.vtt
- https://www.cosmicpython.com/book/chapter_04_service_layer.html 、/chapter_13_dependency_injection.html
- 設定の原文（raw）：pydantic、encode/httpx、fastapi/fastapi、polarsource/polar（server/pyproject.toml）、pallets/flask、pydantic/pydantic-ai、astral-sh/ruff、langchain-ai/langgraph の各 `pyproject.toml` と代表ファイル

### LLM まわり
- https://docs.langchain.com/oss/python/langgraph/graph-api 、/thinking-in-langgraph 、/use-graph-api 、/test 、/streaming
- https://docs.langchain.com/oss/python/langchain/structured-output
- https://www.anthropic.com/engineering/building-effective-agents
- https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf
- https://github.com/humanlayer/12-factor-agents （README、factor-02・08・10）
- https://www.oreilly.com/radar/what-we-learned-from-a-year-of-building-with-llms-part-i/
- https://hamel.dev/blog/posts/evals/
- https://eugeneyan.com/writing/llm-patterns/
- https://github.com/langchain-ai/react-agent 、https://github.com/langchain-ai/retrieval-agent-template 、https://github.com/langchain-ai/open_deep_research
- https://pydantic.dev/docs/ai/guides/testing/

### テスト
- https://docs.pytest.org/en/stable/explanation/goodpractices.html 、/how-to/fixtures.html 、/how-to/parametrize.html 、/how-to/monkeypatch.html 、/how-to/usage.html
- https://pytest-xdist.readthedocs.io/en/stable/how-to.html
- https://pragprog.com/titles/bopytest2/python-testing-with-pytest-second-edition/ （目次と紹介文のみ）
- https://abseil.io/resources/swe-book/html/ch11.html 、/ch12.html 、/ch13.html
- https://kentcdodds.com/blog/the-testing-trophy-and-testing-classifications 、/testing-implementation-details
- https://testing-library.com/docs/queries/about/ 、/docs/user-event/intro
- https://hypothesis.readthedocs.io/en/latest/quickstart.html

### React と TypeScript
- https://react.dev/learn/ 配下：managing-state、reacting-to-input-with-state、choosing-the-state-structure、sharing-state-between-components、preserving-and-resetting-state、extracting-state-logic-into-a-reducer、passing-data-deeply-with-context、scaling-up-with-reducer-and-context、escape-hatches、referencing-values-with-refs、synchronizing-with-effects、you-might-not-need-an-effect、lifecycle-of-reactive-effects、separating-events-from-effects、removing-effect-dependencies、reusing-logic-with-custom-hooks、thinking-in-react、keeping-components-pure
- https://react.dev/reference/rules 、/reference/react/useEffectEvent 、/reference/eslint-plugin-react-hooks（set-state-in-effect、refs を含む）、https://react.dev/blog/2025/10/01/react-19-2
- https://www.typescriptlang.org/docs/handbook/2/narrowing.html 、https://www.typescriptlang.org/tsconfig/ （後半は未読）
- https://typescript-eslint.io/users/configs/ 、/getting-started/typed-linting/ 、/rules/
- https://github.com/facebook/react/tree/main/packages/eslint-plugin-react-hooks
- https://www.totaltypescript.com/discriminated-unions-are-a-devs-best-friend 、/when-should-you-use-zod 、/concepts/object-is-of-type-unknown 、/tsconfig-cheat-sheet
- Bulletproof React の docs（raw.githubusercontent.com/alan2207/bulletproof-react/master/docs/ の project-structure、components-and-styling、state-management、api-layer、error-handling、testing ほか）
- https://overreacted.io/a-complete-guide-to-useeffect/ 、/writing-resilient-components/ 、/making-setinterval-declarative-with-react-hooks/
- https://kentcdodds.com/blog/aha-programming 、/usememo-and-usecallback ほか
- https://blog.isquaredsoftware.com/2019/07/blogged-answers-thoughts-on-hooks
- https://tkdodo.eu/blog/dont-over-use-state 、/hooks-dependencies-and-stale-closures ほか
- https://www.joshwcomeau.com/react/common-beginner-mistakes/ 、/usememo-and-usecallback/ 、/why-react-re-renders/
- https://ai-sdk.dev/docs/ai-sdk-ui/chatbot 、https://www.assistant-ui.com/docs/runtimes/pick-a-runtime 、https://mui.com/x/react-chat/resources/performance/
- 実プロジェクト（コミット固定）：vercel/chatbot（a8989b5）、lobehub/lobehub（af10e5c）、mckaywrigley/chatbot-ui（81328b6）、assistant-ui/assistant-ui（6a70f5b）、alan2207/bulletproof-react（9506629）、excalidraw/excalidraw（d9c9e1c）、calcom/cal.com（ae027bb）
