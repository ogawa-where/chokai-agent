# フロントエンド

`frontend/` の構成、画面、状態の持ち方、チャットの SSE の受け方の説明です。API の仕様は [api.md](api.md)、全体の構成は [architecture.md](architecture.md) にあります。

## 1. 構成

- Vite 6 + React 18 + TypeScript の単一ページです。スタイルは Tailwind CSS 4 と、`src/styles/` の CSS（`theme.css`、`dark.css`、`plan.css` など）です。昼と夜（`prefers-color-scheme`）の配色があります。
- ルーターのライブラリは入れません。`useRoute`（`src/app/lib/useRoute.ts`）が `location.pathname` を正とし、`pushState`・`replaceState` と `popstate` で画面を切り替えます。リダイレクトと、登録・ログイン・ログアウト・401 の後の移動は `replace` にし、戻るで登録フォームが開き直らないようにします。
- Markdown は `react-markdown` + `remark-gfm` で描きます。許可する要素は段落・強調・箇条書き・引用だけで、リンク・見出し・表・画像・コードは要素を剥がして文字だけ残します（`Md.tsx`）。
- 地図は Leaflet 1.9 と MapLibre GL（`@maplibre/maplibre-gl-leaflet`）です。背景は OpenFreeMap のベクトル地図で、読めないときは国土地理院の淡色地図へ落とします（`lib/basemap.ts`）。地図の部品は `React.lazy` で読み込み、会話だけの利用者には読ませません。古いチャンクの参照で読み込みに失敗したときは、セッションで一度だけ再読み込みします（`lib/preloadRecovery.ts`）。
- 配信は nginx です（`frontend/Dockerfile`）。ビルドした静的ファイルを配り、API のパスを backend へ中継します。API のオリジンはビルドに埋め込まず、相対パスで呼びます。`VITE_API_BASE` を設定したときだけ別のオリジンを呼びます。
- `vite dev` は、nginx（`nginx-shared.conf` と `deploy/nginx/`）と同じパスを backend（既定 `http://localhost:8100`、`VITE_BACKEND_ORIGIN` で変更）へ中継します。パスの一覧は `test/dev-proxy.test.ts` が nginx 側と突き合わせるので、パスを足すときは両方を直します。
- `/chat` は SSE を握り潰さないよう、nginx でバッファリングと gzip を切り、読み取りの待ちを 600 秒にしています（`nginx-shared.conf`）。

```
frontend/src/app/
  App.tsx            セッションの確認と画面の切り替え
  components/        画面と部品（ChatScreen、PlanPanel、PlanMap、Sidebar など）
    chat/            チャット画面の hook と部品（送信・停止・スクロール・プランの表示）
  lib/               API クライアント、SSE、型、純粋関数、辞書（i18n.ts）
frontend/test/       vitest（jsdom）。fixtures/ にプランの応答の例
```

開発に使うコマンドは `frontend/` の中で次のとおりです。

| コマンド | 内容 |
| --- | --- |
| `npm run dev` | Vite の dev サーバ（`make dev-frontend`） |
| `npm test` | vitest（`make test-frontend`） |
| `npm run typecheck`・`npm run lint` | 型検査と ESLint（警告も不可。`make check`） |
| `npm run build` | 型検査のあと `vite build` |

## 2. 画面

`App.tsx` が、起動時に `GET /auth/me` で本人を確かめ、パスと状態で画面を選びます。通信断・5xx は未ログインとは扱わず、「もう一度試す」を出します（電波の悪い場所で `/login` へ落ちて登録し直すのを防ぎます）。使っている途中の 401 は `/login` へ戻し、「もう一度ログインしてください」を 1 回だけ出します。

| パス | 画面 | 条件 |
| --- | --- | --- |
| `/` | 未ログインはトップ（`TopScreen`）、ログイン済みはチャット（`ChatScreen`） | |
| `/register`・`/login` | 登録・ログイン | 未ログインのみ。ログイン済みなら `/` へ |
| `/onboarding` | 関心のチップ（8 種）を選ぶ。0 個でも進める | ログイン済み。登録の直後に 1 回 |
| `/my-plans`・`/my-plans/{id}` | 登録したプランの一覧と、読み取り専用の詳細（`SavedPlansScreen`） | ログイン済み |
| `/admin` | 管理画面（モデルの切り替え、利用者の一覧と権限。`AdminScreen`） | 管理者 |

- 未ログインで `/`・`/register`・`/login` 以外を開くと `/login` へ移します。
- 再読み込みでは、最後に開いていた会話へ戻ります（`lib/lastConversation.ts`。端末の `localStorage` に、利用者ごとの会話の id を持ちます）。
- 画面をまたぐ状態（セッション、いま開いている会話の id）は `App` が持ち、それ以外はそれぞれの画面が持ちます。サーバが正で、会話の履歴とプランは画面を開くたびにサーバから読み直します。

### 2.1 チャット画面

`ChatScreen.tsx` は組み立てだけを行い、状態と副作用は `components/chat/` の hook に分けています。

| hook | 役割 |
| --- | --- |
| `useChatSession` | 発話の列、会話の id と題、読み込みの状態 |
| `useConversationLoader`・`useConversationFlow` | 会話の復元、生成中の読み直し、新しい会話・サイドバーからの切り替え |
| `useChatTurn`（`useSubmitTurn`・`useStopTurn`・`useTurnState`） | 発話の送信、停止、1 ターンの状態 |
| `useTypewriter` | 本文のタイプライター表示 |
| `usePlanActions`・`useStartPlan`・`usePlan` | プランの操作（`POST /plan`）と、ホームの「プランを相談する」 |
| `usePlanPanel`・`usePlanView`・`usePlanReveal`・`useOverlay` | プランの表示（パネル、全画面、段階的な表示） |
| `useChatScroll`・`useChatAnchor`・`useScrollMetrics` | 送信した発話をヘッダーの下へ寄せるスクロールと、末尾の余白 |
| `useComposer` | 入力欄（文字数の上限、断られた理由、質問モード） |

- 画面は幅で切り替えます。1024px 以上で左にサイドバー（これまでの相談・登録したプラン・管理画面への入口）を常設し、未満ではドロワーにします。1080px 以上ではプランを右のパネルに出し、未満では会話の中の要約カードを押して全画面のシートで見ます。390px 幅のスマホを基準にし、タップ領域は 44px を目安にします。
- 空の会話には挨拶と入口（「プランを相談する」「質問する」）と例文を出します。「プランを相談する」はエリアを地図の境界から選ぶシート（`AreaMapSheet`、`GET /areas/boundaries`）を開き、選んだら `start_plan` を送ります。
- 入力欄は、送る・止めるのボタン、声の入力（`VoiceInputButton`、`POST /stt`）、いま使っているモデルの表示（`ModelBadge`、`GET /model`。管理者にだけ出します）を持ちます。日本語の IME の変換確定の Enter では送信しません。
- 回答の下には、天気（気象庁の予報の値）と場所（ナレッジの体験）のカードを出します（`AnswerCards`）。値はサーバが写したもので、文は足しません。答えの中の重要な箇所は `highlights`（文字位置）で強調します（`lib/answer-highlights.ts`）。出典は `done` の `citations` から出します。
- プランは、行程の時間軸（`PlanItinerary`）、地図（`PlanMap`）、条件の一覧（`ConditionList`・`ConditionForm`）、経路の検索（`RouteControls`、`POST /route`）、体験の詳細シート（`ActivitySheet`）、複数の案の比較（`ProposalComparison`）で構成します。注意・理由・変化の 1 行はサーバの文をそのまま出します。
- 直し方のチップ・外す・固定・条件の変更は `POST /plan` に送ります（LLM を通しません）。変化の 1 行はサーバが会話に保存します。

## 3. チャットの SSE の受け方

### 3.1 リクエスト

`lib/chat-stream.ts` の `sendChatStream` が `POST /chat` を送ります。`EventSource` は GET しか送れないため、`fetch` と `ReadableStream` で自前に読みます。

- 本文は `{conversation_id, message, client_turn_id}`（と、端末の情報、質問だけを求める `ask_only`）です。会話の履歴とプランの状態は送りません。サーバが会話から組み立てます。
- `conversation_id` が `null` のときは新しい会話になり、サーバが作った id を応答ヘッダー `X-Conversation-Id` で返します。
- `client_turn_id` は発話ごとに作る UUID です。二重送信（`turn_already_sent`）の判定と、停止（取り消し）の対象の指定に使います。
- Cookie のセッションで本人を確かめます（`credentials: "include"`）。401 は `AuthError` で、画面がログインへ戻します。
- SSE を開く前のエラー（上限超過 413、検証 422、混雑 `chat_busy`・`chat_capacity` など）は通常の JSON で来ます。`X-Error-Code` と本文の `code` からエラーの種類を読み、`ApiError` にします。

### 3.2 フレームの分解

`lib/sse.ts` の `readSSEFrames` が、空行で区切ったフレームを順に渡します。TCP のチャンクの境界がフレームや JSON の途中に落ちても壊れないよう、未完成の部分は次のチャンクへ持ち越します。`parseFrame` が `event:` 行と `data:` 行（複数行は改行で連結）を取り出します。`event:` 行があればそれを正とし、無ければ `data` の JSON の `type` を見ます。読み取りの失敗は辞書の文（`err.stream_cut`）にし、生の例外の文は利用者に見せません。

### 3.3 イベント

| event | 内容 | 画面での扱い |
| --- | --- | --- |
| `queue` | 生成の順番待ち（`position`。待ち終わりは null） | 待ち表示 |
| `turn` | 発話の保存の id（と、保留中の問いを会話に残したときの `question_message`） | 取り消し・再照合の手がかりにする |
| `tool_start` | ツールの開始（`id`、`tool`、検索の語など） | 「考えた過程」に行を足す |
| `tool_end` | ツールの終了（件数・出典の文書の要約。本文は載らない） | 対応する行を完了にする |
| `plan` | 確定したプラン。LLM の文章より先に 1 回届く | プランの状態を更新し、パネルや要約カードを出す |
| `token` | 最終応答の本文の断片（ツール引数の生成と thinking は流れない） | タイプライターに積む |
| `answer_replace` | 流した本文をサーバが照合して直したときの全文（最大 1 回） | 表示中の本文だけを差し替える |
| `done` | 完了（`highlights`、`cards`、`thought`、`elapsed_ms`、`finish_reason`、`citations`） | 応答を確定する。本文は持たない（本文は `token` の累積が正） |
| `error` | 打ち切り（`message`、`recoverable`、`code`） | 会話の中に失敗として残し、再送を促す |

- `done` の後の `token` は捨てます。`done` が来ずにストリームが終わったときは、途中で切れたものとして `err.stream_cut` を出します（再送できます）。
- `answer_replace` は本文が文字列で空でないときだけ受け、壊れた値で本文を消しません。
- `highlights` と `cards` は形の崩れたものを捨てます（`parseHighlights`・`parseCards`）。作れないときは文だけを出します。
- `error` の文は、辞書に `chat.err.<code>` があれば英語はその文、日本語はサーバの文（上限の字数なども入る）を出します（`chatErrorText`）。
- `POST /plan` も SSE で返せます（`queue`・`result`・`error`）。`postPlan`（`lib/plan.ts`）が同じ `readSSEFrames` で読みます。

### 3.4 1 ターンの状態

発話を送ると `useSubmitTurn` が次の順に進めます。

1. `beginTurn`：画面を「考え中」に戻し、利用者の発話を並べ、進行中のターンの記録（`turnRef`：`clientTurnId`、会話の id、保存された発話の id、サーバの完了の旗）を作る。ターンごとに `AbortController` を持つ。
2. `sendChatStream`：イベントを `turnStreamHandlers.ts` のハンドラへ配る。ハンドラは、止めた後や次のターンが始まった後に届いたイベントを捨てる（`isCurrentTurn`）。
3. `token`：本文を `answerRef` に積み、タイプライターへ渡す。`answer_replace` が届いたら、まだ吐き出していない分を捨てて表示中の本文を差し替え、以後の `token` は捨てる。
4. `completeTurn`：サーバが `done` を送っても、「考えた過程」の段が畳まれて本文が出るまでは停止ボタンと同じターンを保つ。タイプライターが吐き切るのを待ってから、確定した応答の吹き出しへ差し替える（これが無いと `done` の瞬間に未表示の分が飛ぶ）。

失敗と中断の扱いは次のとおりです。

- 断られた発話（上限超過 `too_long`・413・422）は失敗の吹き出しにしません。発話を取り下げ、文を入力欄へ戻して直せるようにします。
- 通信の失敗は、会話に失敗の吹き出しとして残し、その発話から同じ文を再送できます。再送の前にサーバが生成中でないかを確かめます（生成中に取り消すと、返事だけが残って発話が消えるため）。
- 同じ発話がすでにサーバに届いていたとき（`turn_already_sent`）は、エラーも再送もせず、会話を読み直して保存済みの応答を出します。
- 停止ボタンは、ターンの段階で動きを分けます。サーバが保存し終えているなら本文を全部出して確定します。本文が出始めているなら、そこまでの返答を「保存されない」注記つきで残し、サーバへ取り消し（`cancelTurn`）を送ります。まだ何も出ていなければ発話ごと取り消し、取り消せたか分からないときは履歴を読み直して画面と入力欄を合わせます。`/plan` の処理中は `/plan` を止めます。
- 再読み込みや別タブで生成中の発話は、3 秒おきに会話を読み直して返事を表示します（タブが見えない間は読まない。約 2 分で打ち切り、返事が来なかった発話として再送を出す）。

### 3.5 タイプライターと「考えた過程」

- 本文は届いた `token` をいったん貯め、16ms ごとに少しずつ吐き出します（`useTypewriter`、`lib/chat-layout.ts` の `takeTypewriterStep`）。ローカルの LLM は到着の間隔が大きく揺れるため、貯まった量に応じて 1 回に吐く字数を増やす適応式にしています。確定に入ったら残りを一度に出せる速さで吐きます。
- 「考えた過程」（`ToolTrace`）は、ツールの実行を行として積み上げます（`lib/turnTrace.ts` の純粋関数）。同じターンで同じツールが何度も呼ばれるので、行の対応付けは `tool_start`・`tool_end` の `id`（`run_id`）で行います。先頭に「読み取り」、本文が出始めたら「まとめています」の足場の行を置き、確定時に完了にします。本文を直したターンは言い直しの行を足します。確定した後は畳んで残します。
- `plan` イベントが `tool_start` より先に届いたときは、`plan_day` の行ができるまで判断と状態を預かります。
- 待ち時間には、ブナの木と舞う葉の小さなアニメーション（`BeechThinking`、`lib/beech.ts`）を出し、状態（考え中・検索中・整理中・書き中・完了）で葉の動きを変えます。「視差効果を減らす」の設定では動かしません。

## 4. 画面の言語

- 辞書は `src/app/lib/i18n.ts` の 1 ファイル（ja・en）です。外部の i18n ライブラリは入れず、`t(key, params?)` と `LangProvider`・`useLang()` だけを持ちます。差し込みは `{name}` です。テスト（`test/i18n.test.tsx`）が、全キーに ja と en があること、差し込みの名前が両方で同じこと、en の文に日本語の字が無いことを確かめます。
- 言語の決め方：ログイン前は `navigator.language`（`ja` で始まれば ja、ほかの言語は en、無い・空は ja）です。ログイン後は `/auth/me`・ログインの応答の `lang` です。ログイン前にトップで選んだ言語は、サーバへ送るまで端末に「未送信」として残し、ログイン後にそれを使ってサーバへ送ります（`lib/langPref.ts`）。未送信が無ければサーバの値が勝ちます。
- チャットのユーザーメニューの JA | EN で `PUT /auth/lang` を送り、通ったら画面の言語を替えます。失敗したら言語は変えず「言語を切り替えられませんでした」を出します。`<html lang>` と `document.title` も今の言語にします。
- 画面の枠（ボタン・見出し・前提の語の見出し・注記）は今の言語で描きます。サーバが作った payload の文（プランのカード・チップ・理由・変化の 1 行・会話の文）は、組んだときの言語のまま描きます（言語を切り替えても書き換えません）。
- ルートのエラーはサーバの `error_code` を辞書 `route.err.<code>` で引きます。`error_code` が無い・辞書に無いときはサーバの文です。
- 関心のチップの名前は `interest_tags.json` の `label_en` です（`test/fixtures/interest_tags.json` の写しと比べます）。体験名・施設名などのデータの文は、英語の画面でも日本語のままです。

## 5. テスト

`frontend/test/` に vitest（jsdom、Testing Library）のテストがあります。
画面・見た目・横断の検査は `frontend/test/`（84 ファイル）、特定の部品や lib のすぐそばで見る単体寄りのテストは `src/` の `*.test.*`（22 ファイル）にあります。どちらも vitest が拾い、分け方に厳密な決まりはありません。

- SSE のフレーム分解とイベントの配り方（`sse.test.ts`、`chat-stream.test.ts`）、ツール実行の行の組み立て（`plan-trace.test.tsx`、`tooltrace.test.tsx`）、チャット画面の送信・停止・再送・復元（`chatscreen*.test.tsx`）、プランの表示（`plan*.test.tsx`）、辞書の整合（`i18n.test.tsx`）。
- 配色のコントラスト（`contrast.aa.test.ts`、`dark.contrast.test.ts`）、タップ領域とフォントなどの見た目の決まり（`*.styles.test.ts`）。
- dev の中継パスと nginx の突き合わせ（`dev-proxy.test.ts`）、利用者に生の例外の文を見せないこと（`no-raw-error-text.test.ts`）。

jsdom には `matchMedia` が無いので、幅の判定（`useIsDesktop`・`useIsWide`）は常にスマホ幅として扱います。
