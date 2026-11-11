# フロントエンド設計 — oc2026 チャット画面の流用計画

- 作成日: 2026-08-03
- ステータス: **フェーズ6 設計確定**（実装はフェーズ7）
- 前提文書: `00_design_overview.md`（全体構成）／`01_requirements.md`（FR-1.1〜1.4, FR-4.1〜4.2, D6）／`03_tools_and_eval.md`（ツール仕様・SSE配信責務 §5）
- 流用元: `~/apps/oc2026`（**読み取り専用。一切変更しない**）

---

## 0. 結論（先に3行）

1. 流用元は **`oc2026/frontend/`（Vite 6 + React 18）**。`frontend-next/` にチャットUIは存在しない。
2. 流用する実体は **4ファイル**（`ChatScreen.tsx` / `Md.tsx` / `lib/api.ts` の SSE リーダ / `styles/*.css`）。それ以外の oc2026 資産（shadcn UI 60ファイル、プラン・推薦・地図・認証・スレッド管理）は**全削除**。
3. 最大の書き換え点は **SSE イベント体系**（oc2026: `status`/`delta`/`final` → 本システム: `token`/`tool_start`/`tool_end`/`done`/`error`）と、**ツール実行の可視化を「単一ステータス文字列」から「累積するツール実行トレース」へ格上げする**こと（FR-1.4）。

---

## 1. 調査結果

### 1.1 どちらのフロントにチャットUIがあるか → `frontend/`（Vite + React 18）一択

| | `frontend/`（Vite 6 + React 18） | `frontend-next/`（Next 15 + React 19） |
|---|---|---|
| チャットUI | **あり**（`ChatScreen.tsx` 837行、実運用済み） | **なし** |
| 中身 | チャット中心ホーム＋推薦＋プラン＋地図＋認証。総 8,300行 | オープンキャンパスの固定フロー（同意→初期化→評価→批評→完了）の最小スケルトン。`components/ui.tsx` 1ファイルのみ |
| ストリーミング | **SSE 実装済み**（`sendChatStream` + タイプライター表示） | 型付き fetch ラッパのみ（ストリーミングなし） |
| ツール実行表示 | **あり**（ただし単一ステータス行。後述 §1.4） | なし |
| 依存 | 重い（MUI + Radix 30種 + leaflet + recharts + dnd 等） | `next` / `react` / `react-dom` の3つだけ |
| テスト | vitest 23本 + Playwright 4本（うちチャット関連 5本） | vitest 3本 + Playwright 1本 |

**根拠**: `frontend-next/README.md` に「オープンキャンパスの固定フロー全画面をスマホ幅で通す最小スケルトン」とあり、`app/page.tsx` は同意〜チェックインの単線フロー。チャット画面の移植は行われていない。一方 `frontend/src/app/components/ChatScreen.tsx` は Claude デスクトップ/モバイルの意匠に寄せた完成度の高いチャット画面で、ストリーミング・IME 対策・スクロールアンカリング・思考中表示・エラーの会話内表示まで作り込まれている。**流用の価値はすべて `frontend/` 側にある。**

**Vite のまま使うか、Next へ移すか → Vite のまま**。理由:
- Stage 1 は単一チャット画面・認証なし・SSR/SEO 不要。Next の利点（RSC・ルーティング・SSR）が効かない。
- 流用対象の `ChatScreen.tsx` はクライアント状態（useRef 多数・タイマー・AbortController）の塊で、React 19 / RSC 境界（`"use client"`）へ載せ替える作業は純粋な追加コスト。
- `frontend-next/` にはチャットUIが無いので「Next 側に寄せる」利点が存在しない。
- 成果物は静的ファイル（`vite build` → `dist/`）で、FastAPI の `StaticFiles` か nginx から配信すれば足りる。

### 1.2 バックエンドとの通信方式（oc2026 の現状）

**方式: `fetch` + `ReadableStream` 手読みの SSE**（`EventSource` は使っていない）。理由は明快で、**`EventSource` は GET しか送れず、POST ボディでユーザー入力を送れないため**。本システムも同じ制約下にあるので、この方式をそのまま採る。

- 実装: `oc2026/frontend/src/app/lib/api.ts` `sendChatStream()`（187〜245行）
- エンドポイント: `POST /api/visitors/{public_id}/chat/stream`、`accept: text/event-stream`
- ボディ: `{ text, thread_id, plan_mode }`（JSON）
- 応答: `text/event-stream`。フレームは `data: {JSON}\n\n`

**フレーム分解の実装が流用の核心**（そのまま持ってくる）:

```
buffer += decoder.decode(value, { stream: !done });
const frames = buffer.split(/\r?\n\r?\n/);
buffer = frames.pop() ?? "";        // 未完成フレームは次チャンクへ持ち越す
for (const frame of frames) consume(frame);
```
`consume()` は `data:` 行だけを拾って結合し `JSON.parse` する。**TCP チャンク境界が JSON の途中や行の途中に落ちても壊れない**という、SSE クライアントで一番間違えやすい部分が正しく書かれており、テスト（`test/lib.api-stream.test.ts`）でチャンク跨ぎが固定されている。

**oc2026 のイベント形式**（`backend/src/app/routers/chat.py`）:

| type | ペイロード | 意味 |
|---|---|---|
| `status` | `{label: string}` | ツール開始時に**ラベル文字列だけ**を送る |
| `delta` | `{text: string}` | 本文の一部 |
| `final` | `{response: ChatResponse}` | ターン確定（本文全体＋推薦＋プラン案など） |
| `error` | `{message: string}` | 失敗（内部例外は伏せて定型文のみ） |

**重要な差異（実装時に必ず効いてくる）**: oc2026 の `delta` は**真のトークンストリームではない**。`_reply_chunks()` がターン完了後の確定本文を約40字/文末で切って流す「疑似ストリーム」で、`final` で全文が改めて届く。本システムは LangGraph の `astream_events` から**実トークン**を流すため（03 §5, R10）:
- 到着レートが可変になり、固定速度タイプライター（3字/16ms ≒ 187字/秒）が実トークン速度に追いつかない／追い越す局面が出る → **§4.2 で適応化する**。
- `final` に本文全文が入る前提を捨て、`done` は本文を持たない終了通知にする（本文は `token` の累積が正）。

### 1.3 チャット画面が依存しているもの

| 分類 | 実体 | 本システムでの扱い |
|---|---|---|
| 状態管理 | **ライブラリなし**。`useState`/`useRef` のみ。`ChatScreen` がメッセージ列を自前で持ち、会話切替は親が `key` を変えて remount する方式 | **そのまま使える**（Stage 1 に外部ストア不要） |
| UI ライブラリ | `lucide-react`（アイコン2つ: `ArrowUp`/`ArrowDown`）、`react-markdown` + `remark-gfm`。**`components/ui/`（shadcn 60ファイル）は ChatScreen から一切参照されていない** | lucide/markdown は継続。shadcn は**全削除** |
| スタイル | Tailwind v4（`@tailwindcss/vite`）＋ `styles/theme.css` のカスタムユーティリティ（`.bubble-user` / `.bubble-assistant` / `.composer` / `.composer-input` / `.composer-button` / `.input-pill`）とデザイントークン | **流用（トークン値は据え置き可、要不要の刈り込みあり）** |
| 認証 | `publicId`（localStorage の `yatagarasu.session.v2`）を全 API パスに埋め込む。ChatScreen も `publicId` prop 必須 | **削除**（Stage 1 は認証なし） |
| 履歴 | サーバ保持。`GET .../chat/history?thread_id=` をマウント時に取得して復元。`thread_id` はサーバ発行 | **削除**（Stage 1 はクライアントが全量送信） |
| oc2026 固有ドメイン結合 | `Recommendation`（推薦カード）／`mentioned_item_ids`（本文言及企画）／`plan_draft`（プラン案 `InlinePlanCard`）／`degraded`（LLM_OFF 縮退帯）／初期嗜好パネル（`INTERESTS`/`FORMATS` 凍結語彙）／`DetailSheet`（企画詳細シート）／`Project` 型・`data.ts`・`adapt.ts`・`images.ts`・`ocMap.ts` | **全削除**。ただし「推薦をアシスタントのターンの中に埋め込む」という**構造**は、本システムの「出典（`heading_path`）をターン内に出す」設計にそのまま応用する（§4.3） |
| 型 | `lib/api-types.ts`（1,858行、`openapi-typescript` が oc2026 の OpenAPI から生成） | **削除**。本システムでも同じ手法（`npm run gen:types`）を後で導入してよいが、Stage 1 は手書き型で足りる |
| その他 | `useIsDesktop`（`matchMedia(min-width:1024px)`）、PWA（manifest/sw.js）、`sonner` トースト（App のみ） | `useIsDesktop` は**そのまま**。PWA・トーストは削除（任意で後追加） |

### 1.4 ツール実行表示の現状と、本システムで足りないもの

oc2026 の実装（`backend/routers/chat.py` の `_TOOL_STATUS` → `status` イベント → `ChatScreen` の `status` state）:

```
_TOOL_STATUS = {"search_knowledge": "情報を検索しています", "recommend": "おすすめを選んでいます", ...}
```
UI 側は `{status ?? "考えています"}…` の**1行を上書き表示するだけ**。ツールが何回呼ばれたか・何を引数にしたか・結果が何件だったかは残らず、本文が届いた瞬間に消える。

本システムの FR-1.4 は「エージェントが実行中のツールを利用者に可視化する（**何を調べているか**）」であり、さらに R9 で**同一ターン内に最大6回のツール呼び出しが起こりうる**（適応的停止＋戦略ラダー）。1行上書きでは「3回検索して2回外れ、grep に切り替えた」という**エージェントの試行錯誤そのもの**が見えない。したがって:

> **oc2026 の `status` 表示は「発想の出発点」として採り、実装は累積型トレース（`ToolTrace`）に作り直す。** これが本フェーズで唯一の**新規コンポーネント**になる。

---

## 2. 流用表（コンポーネント/ファイル単位）

移植先は `chokai-agent/frontend/`（新規作成）。パスは `oc2026/frontend/` からの相対。

### 2.1 そのまま（コピーして原則無改造）

| 元ファイル | 行数 | 移植先 | 備考 |
|---|---|---|---|
| `src/app/components/Md.tsx` | 44 | `src/app/components/Md.tsx` | 許可要素を絞った Markdown レンダラ。**本システムでも安全方針が同じ**（LLM の自由文をそのまま HTML 化しない）。`ALLOWED_ELEMENTS` は現状のまま（`a` は追加しない＝外部誘導を作らせない） |
| `src/app/lib/useIsDesktop.ts` | 23 | `src/app/lib/useIsDesktop.ts` | jsdom で `matchMedia` 不在→mobile 扱いのフォールバック込み |
| `src/styles/fonts.css` | 8 | `src/styles/fonts.css` | Google Fonts（Inter / Noto Sans JP / Cormorant Garamond / Noto Serif JP） |
| `src/styles/index.css` | 3 | 同 | 3ファイルを import するだけ |
| `src/styles/tailwind.css` | 4 | 同 | Tailwind v4 の `@import "tailwindcss" source(none)` ＋ `@source` |
| `vitest.config.ts` / `.prettierrc` / `.prettierignore` / `.nvmrc` | — | ルート | `.nvmrc` = `22`（実機に v22.23.2 あり） |
| `ChatScreen.tsx` 内の純粋関数3つ | — | `src/app/lib/chat-layout.ts`（切り出し推奨） | `calculateChatTailSpacerHeight` / `isFarFromChatBottom` / `takeTypewriterStep`。テスト済みロジック。**`takeTypewriterStep` のみ §4.2 で適応化** |

計画17でスタイルは「森と湧水」（BIZ UDPGothic＋Noto Serif JP、影なし・罫と面の段差）へ刷新し、思考中に装飾の `BeechThinking`（Canvas 2D）を追加した（21編 §21.20）。

### 2.2 改修（コピーしてから書き換え）

| 元ファイル | 行数 | 改修規模 | 内容 |
|---|---|---|---|
| `src/app/components/ChatScreen.tsx` | 837 | **大**（→ 約350行に縮む見込み） | 残す: メッセージ列・composer（IME 対策込み）・タイプライター・スクロールアンカリング＆末尾スペーサー・最下部ボタン・思考中表示・エラーの会話内表示・空状態の挨拶とスターター。<br>削る: `publicId`/`threadId`/`hasThreads`/履歴フェッチ/推薦カード/`mentionedItemIds`/`planDraft`/`InlinePlanCard`/`DetailSheet`/初期嗜好パネル(`PlanPreferencePanel` 約100行)/`degraded` 縮退帯。<br>足す: `ToolTrace` の描画、`token`/`tool_start`/`tool_end` ハンドラ、履歴の全量送信 |
| `src/app/lib/api.ts` | 361 | **中**（→ 約120行） | 残す: `ApiError`・`safeJson`・`detailMessage`・**SSE フレーム分解ループ**（§1.2）。<br>削る: 来場者/カタログ/プラン/参加/評価の全 API（16関数）と `api-types.ts` 依存。<br>書き換え: エンドポイント `POST /chat`、イベント型、非SSE時の `sendChat` フォールバックは廃止（本システムはSSE専用） |
| `src/styles/theme.css` | 473 | **中** | 残す: 色トークン一式・`.bubble-*`・`.composer*`・`.input-pill`。<br>削る: アプリ列ジオメトリ（`--app-w: 390px` / `--app-left` / `--drawer-w`）・`.app-drawer*`・`.screen-surface*`（押し出しドロワー）・`.icon-button` 等の未使用分。<br>**注意**: `--app-w: 390px` はスマホ幅固定カラム前提。本システムはデスクトップ主体なので削って通常のレスポンシブにする |
| `package.json` | — | **大** | dependencies を 47 → **5**（`react` / `react-dom` / `react-markdown` / `remark-gfm` / `lucide-react`）＋任意で `tw-animate-css`。MUI・Radix 全30種・leaflet・recharts・react-dnd・react-router・motion・sonner・embla・cmdk・vaul・qrcode・confetti 等は**全削除** |
| `vite.config.ts` | — | **小** | `figmaAssetResolver` 削除、`server.proxy` で `/chat` → `http://localhost:8000` を追加（dev の CORS 回避） |
| `index.html` | — | **小** | タイトル・description を鳥海に。PWA/manifest/apple-touch-icon 行は削除（任意で後日） |
| `src/main.tsx` | 9 | **小** | ServiceWorker 登録を削除 |

### 2.3 新規

| ファイル | 内容 |
|---|---|
| `src/app/App.tsx` | **oc2026 の App.tsx（636行）は流用しない。** 新規に約40行。`<ChatScreen />` を1つ置くだけ（認証・オンボーディング・スレッド管理・プラン・地図がすべて無いため） |
| `src/app/components/Sidebar.tsx`（計画16） | 新しい相談・登録したプラン・これまでの相談。幅 1024px 以上は常時表示、それ未満は ≡ の引き出し（21編 §21.19） |
| `src/app/components/ToolTrace.tsx` | **本フェーズの主役**。FR-1.4 の可視化。ターン内のツール呼び出しを時系列リストで表示（§4.3） |
| `src/app/lib/chat-stream.ts` | SSE イベントの TypeScript 型定義（`token`/`tool_start`/`tool_end`/`done`/`error`）。バックエンド `schemas/chat.py` のミラー |
| `src/app/lib/chat-layout.ts` | §2.1 の純粋関数3つの置き場（テスト容易性のため ChatScreen から分離） |
| ~~`src/app/components/Citations.tsx`~~（2026-10-20 に廃止） | `done` の `citations` は画面に出さない（研究者の判断：利用者にどのナレッジを使ったかは要らない。データは API・保存に残り、E4 の確認に使う）。本文中の「（出典: …）」も表示からは除く（`lib/sources.ts`） |

### 2.4 削除（コピーしない）

| 対象 | 件数/行数 | 理由 |
|---|---|---|
| `src/app/components/ui/**`（shadcn） | 60ファイル | **ChatScreen が1つも参照していない**。Radix 30パッケージもろとも不要 |
| `PlanScreen.tsx` / `PlanMap.tsx` / `InlinePlanCard.tsx` | 2,003行 | プラン機能はオープンキャンパス固有 |
| `StartScreen` / `SplashScreen` / `PreferenceScreen` / `PurposeScreen` | 817行 | 認証・オンボーディング（Stage 1 は認証なし） |
| `AppShell` / `NavDrawer` / `NavPanel` / `ChatListScreen` | 592行 | スレッド一覧・目的地ナビ（Stage 1 は会話1本・永続化なし） |
| `ProjectRow` / `DetailSheet` / `figma/ImageWithFallback` | 218行 | 企画カード・詳細シート |
| `lib/adapt.ts` / `lib/ocMap.ts` / `lib/images.ts` / `lib/vocab.ts` / `lib/storage.ts` / `data.ts` | 913行 | oc2026 ドメイン変換・会場地図・企画画像・凍結語彙・セッション保存 |
| `lib/api-types.ts` | 1,858行 | oc2026 の OpenAPI 生成物 |
| `components/LabLogo.tsx` | 23 | 秋田大 Ylab ロゴ。**鳥海用の見出し（テキストで可）に差し替え** |
| `public/images/*.webp`（企画写真 30枚超）/ `public/map` / `public/icons` / `manifest.webmanifest` / `sw.js` | — | oc2026 のアセット |
| `src/imports/*.png` | 3 | Figma Make の生成物 |
| `default_shadcn_theme.css` / `guidelines/` / `tools/` | — | shadcn 既定テーマ・Figma Make 用の指示書 |

**削減サマリ**: 流用元 8,324行（`src/app` 配下）＋ shadcn 60ファイル → **移植後の初期コードは約 600〜700行**。

### 2.5 テストの流用

| 元テスト | 扱い |
|---|---|
| `test/lib.api-stream.test.ts` | **改修流用（優先度最高）**。チャンク跨ぎ・JSON 途中分割・`error` イベントの reject を固定している。イベント名を `token`/`tool_start`/`tool_end`/`done` に置換し、**`tool_start`→`tool_end` の対応付けケースを追加** |
| `test/chatscreen.test.tsx` | **改修流用**。「挨拶／送信→応答／思考中表示／通信失敗の縮退」の describe を残し、履歴復元・縮退帯・プランカードの describe を削除。**「ツールトレースが表示され、`tool_end` で完了状態になる」を新規追加** |
| `test/md.test.tsx` | **そのまま流用**（`Md.tsx` を無改造で持ってくるため） |
| `test/theme.tokens.test.ts` / `test/contrast.aa.test.ts` | **任意流用**。トークン定義とコントラスト比（WCAG AA）を固定する。色を据え置くなら価値あり |
| `test/chat-recommendations.test.tsx` / `dropin-display.test.tsx` / `app.*.test.tsx` / `planscreen.*` / `ocmap` / `startscreen` / `splashscreen` / `chatlistscreen` / `appshell` / `dismantle` | 削除（対象コンポーネントごと消える） |
| `e2e/chat.spec.ts` | **参考にして新規作成**。oc2026 版は登録→同意→嗜好スキップの前段が必要だが、本システムは `page.goto("/")` → 即入力可能。`data-testid`（`chat-screen` / `chat-input` / `chat-send` / `chat-message-user` / `chat-message-assistant` / `chat-streaming` / `chat-thinking`）は**そのまま踏襲**し、`chat-tool-trace` を追加 |

---

## 3. Stage 1 の API 契約（フロント側から見た確定事項）

フェーズ4（`04_api.md`）で正式化するが、本書はフロント実装が依存する形を先に固定する。**齟齬が出た場合は 04 を正とする。**

### 3.1 リクエスト

```
POST /chat
content-type: application/json
accept: text/event-stream
```
```jsonc
{
  "messages": [                              // ★ クライアントが全量送信（Stage 1・認証なし）
    {"role": "user", "content": "丸池様ってどんなところ？"},
    {"role": "assistant", "content": "..."},
    {"role": "user", "content": "そこの水はなんで青いの？"}   // 末尾が今回の入力
  ]
}
```
- サーバは会話状態を持たない。ブラウザリロードで会話は消える（Stage 1 の割り切り。localStorage 永続化は任意の後追加＝ §5 Step 10）。
- `assistant` のメッセージには**ツールトレースを含めない**（LLM に渡すのは本文のみ。トレースは表示専用）。

### 3.2 SSE イベント（`data: {JSON}\n\n`）

| type | ペイロード | 送出タイミング |
|---|---|---|
| `token` | `{"text": "丸池"}` | LLM の本文トークンごと |
| `tool_start` | `{"id": "call_1", "name": "search_knowledge", "args": {"queries": ["丸池様の水が青い理由"], "top_k": 5}}` | ツール実行開始 |
| `tool_end` | `{"id": "call_1", "name": "search_knowledge", "ok": true, "summary": {"hits": 5, "no_hit": false, "top_score": 0.91, "docs": ["06_水環境と湧水.md"]}}` | ツール実行完了 |
| `done` | `{"stop_reason": "answered" \| "budget_exhausted" \| "no_hit", "tool_calls": 2, "citations": [{"doc": "06_水環境と湧水.md", "heading_path": ["4. 主要湧水地", "4.3 丸池様"]}]}` | ターン終了 |
| `error` | `{"message": "通信エラーが発生しました。もう一度お試しください。"}` | 失敗（**内部例外文字列は流さない**。oc2026 の安全方針を踏襲） |

**フロント実装上の要求**:
1. `id` は `tool_start`/`tool_end` の対応付けに**必須**（同一ターンで同じツールが最大6回呼ばれるため、`name` では一意にならない）。
2. `tool_end.summary` は**表示専用の要約**。チャンク本文（`chunk_text`/`section_context`、最大6,000字）は SSE に載せない（帯域と、利用者に生の検索結果を見せない方針）。
3. `done` の `citations` は `tool_end` から再構成もできるが、**LLM が実際に引用した出典に絞る**ならサーバ側で選別して載せる。Stage 1 は「全ヒットの `doc`+`heading_path`」で可（`Citations.tsx` は任意実装のため）。
4. `stop_reason` は開発時のデバッグと E3/E4 評価の突合に有用。UI では `budget_exhausted` のときだけ控えめな注記を出す余地を残す。

---

## 4. SSE イベント ⇄ UI 表示の対応設計

### 4.1 対応表

| SSE イベント | ChatScreen の state | 画面上の見え方 |
|---|---|---|
| （送信直後） | `pending=true`, `streamingText=null`, `toolTrace=[]` | 「考えています…」＋3点ドット（`ThinkingDots`、oc2026 から流用） |
| `tool_start` | `toolTrace` に `{id, name, args, status:"running"}` を **push** | 思考中表示の位置に `ToolTrace` を出す。行の例: 🔍 **ナレッジを検索しています** — 「丸池様の水が青い理由」（スピナー付き） |
| `tool_end` | 同 `id` の要素を `status:"done"`, `summary` 付きに更新 | 行がスピナー→チェックに変わり、右端に結果要約（`5件ヒット` / `該当なし`）。**行は消さずに残す**（試行錯誤の可視化） |
| `token` | `streamBufferRef += text` → タイプライターが `streamingText` へ流す | ツールトレースの**下**に本文バブルが現れ、文字が流れる。トレースは畳んで（`▾ 2回検索しました`）残す |
| `done` | `messages` に `{role:"assistant", text: streamingText, toolTrace, citations}` を確定追加。`streamingText=null`, `pending=false` | 確定バブル＋畳まれたトレース（＋任意で出典リスト） |
| `error` | `messages` にエラー本文のアシスタントバブルを追加 | **会話の中にエラーを置く**（トーストで流さない＝ oc2026 の方針をそのまま踏襲。再送は入力バーから） |
| （中断） | `AbortController.abort()` | oc2026 は unmount 時のみ abort。Stage 1 でも同様（停止ボタンは任意の後追加） |

### 4.2 タイプライターの適応化（実トークンストリームへの対応）

oc2026 の `takeTypewriterStep(buffer, fast)` は固定 3字/tick（16ms）、finalize 時のみ 24字/tick。oc2026 のバックエンドは**確定済み本文を40字ずつ流す疑似ストリーム**なので固定速度で破綻しなかったが、本システムはローカル 30B の実トークン出力（変動大・長文で数十秒）なので、**バッファが溜まるほど速く吐く適応式**に変える:

```ts
export function takeTypewriterStep(buffer: string, fast = false): [string, string] {
  const count = fast ? 24 : Math.max(3, Math.ceil(buffer.length / 8));
  return [buffer.slice(0, count), buffer.slice(count)];
}
```
- `buffer.length / 8` は「約8tick（≒130ms）で溜まりを吐き切る」目安。実測で調整する調整弁。
- `drainedRef` による「finalize→吐き切りを待ってから確定バブルへ差し替える」ハンドシェイク（`ChatScreen.tsx` 320〜326行）は**そのまま残す**。これが無いと `done` の瞬間に未表示分が飛ぶ。

### 4.3 `ToolTrace` の表示仕様

```
┌─────────────────────────────────────────────┐
│ ✓ ナレッジを検索  「丸池様の水が青い理由」      5件 │
│ ✓ ナレッジを検索  「丸池様 湧水 透明度」        該当なし │
│ ⟳ 表記で検索      「丸池様」                        │
└─────────────────────────────────────────────┘
```

- **ツール名 → 日本語ラベル**（`_TOOL_STATUS` の発想を踏襲。ただし**フロント側に置く**。oc2026 はバックエンドで文字列化していたが、表示文言は UI の関心事であり、バックエンドは `name` と `args` という事実だけを送る方が正しい）:

| `name` | ラベル | 引数の表示 |
|---|---|---|
| `search_knowledge` | ナレッジを検索しています | `args.queries` を「」で連結（2本以上は「〜 ほか2件」） |
| `grep_knowledge` | 表記を照合しています | `args.pattern` を「」で囲む |
| （未知） | 調べています | 表示なし |

- 結果要約（`tool_end.summary`）: `search` は `no_hit ? "該当なし" : "N件"`、`grep` は `total_matches` 件＋`expanded_from` があれば「別称『滝ノ小屋』→『滝の小屋』で再検索」。
- 状態: `running` はスピナー（`animate-spin` か既存の `ThinkingDots`）、`done` は `Check`（lucide）、`ok:false` は `AlertTriangle`。
- 進行中は展開、`done` 到着後は **`<details>` で畳む**（既定は閉、見出しは「どう調べたか」/ "How I looked into it"）。会話ログが検索ログで埋まらないようにする。
- 行の文は **AI の判断** として書く（2026-10-20、研究者の指示「どういうことをやってアウトプットしているのかの方が大事」。件数は出さない）：
  「ナレッジを探しています：…」→「見つかりました」／「見つからなかったので、別の言葉で探し直します」（次の検索が続くとき）／「見つかりませんでした」、
  「原文で確かめています：…」（別称の展開は「「A」は別称なので「B」で確かめました」）、場所の書かれていない質問は
  「場所が書かれていないので、候補の場所ごとに探しています」（`tool_start.presearch`）、本文が流れ始めたら「調べた内容をまとめています」、
  サーバが本文を言い直したら「ナレッジと突き合わせて言い直しました」（以前の吹き出しの下の注記の代わり）。
- 体験のイメージ画像（計画14、2026-10-21）：`public/images/activities/<ACT-id>.jpg` と `manifest.json`（AI 生成。`lib/images.ts` が 1 回読む）。
  行程のカードの右端に 64×48 のサムネイル、詳細の先頭に 4:3 の画像と「イメージ（AI 生成）」の印、要約カードの見出しの右に先頭の体験のサムネイル。
  画像の無い体験は今までどおり。
- プランを組んだターンは「プランを組みました」の行の下に、`plan.decisions`（backend が作る最大 6 行：天気・安全・条件・関心と地域・
  入れなかった体験・並べ方）を子の行で出し、見出しは「どう組んだか」/ "How I built it"（計画12、2026-10-21）。
- 過去ターンのトレースも `messages[i].toolTrace` として保持し、畳んだ状態で残す（FR-1.4 の「可視化」は事後にも辿れて価値がある）。
- スタイルは既存トークンで賄う: `bg-card` / `border-border` / `text-muted-foreground` / `rounded-2xl`。**新規 CSS は不要。**

### 4.4 出典（FR-4.1 / FR-4.2）の扱い

- **一次は本文**。LLM がシステムプロンプトの制約に従って「（出典: 06編 4.3 丸池様）」と本文に書く（03 §3 のシステムプロンプト制約①）。`Md.tsx` がそのまま描画するので**フロント側の作業はゼロ**。
- 補助として `done.citations` を畳んだリストで出す（`Citations.tsx`、任意）。**本文の出典と二重になるので、Stage 1 では既定 OFF でよい**。E4 評価（出典 100%）の目視確認が楽になる、という運用上の価値で判断する。
- FR-4.2 の再確認注記（`annual`/`realtime`）も**本文側の責務**。UI での特別扱いは不要。

---

## 5. 移植手順（フェーズ7 の実装タスクはこの節だけで作業できる）

> **鉄則: `~/apps/oc2026` は読み取り専用。`cp` のコピー元にする以外の操作をしない。**

### Step 0. 作業ディレクトリの用意

```bash
cd ~/apps/chokai-agent
mkdir -p frontend/src/app/components frontend/src/app/lib frontend/src/styles frontend/test frontend/e2e
```
`.gitignore` に追記:
```
node_modules/
frontend/dist/
frontend/node_modules/
frontend/test-results/
frontend/playwright-report/
```

### Step 1. そのままコピーするファイル（8個）

```bash
SRC=~/apps/oc2026/frontend
DST=~/apps/chokai-agent/frontend
cp $SRC/src/app/components/Md.tsx        $DST/src/app/components/
cp $SRC/src/app/lib/useIsDesktop.ts      $DST/src/app/lib/
cp $SRC/src/styles/{index,tailwind,fonts,theme}.css $DST/src/styles/
cp $SRC/test/md.test.tsx                 $DST/test/
cp $SRC/test/setup.ts                    $DST/test/
cp $SRC/{.prettierrc,.prettierignore,.nvmrc,vitest.config.ts,eslint.config.js} $DST/
```
`test/md.test.tsx` の import パスは `../src/app/components/Md` のままで通る（構成を同じにしているため）。

### Step 2. 改修前提でコピーするファイル（4個）

```bash
cp $SRC/src/app/components/ChatScreen.tsx $DST/src/app/components/
cp $SRC/src/app/lib/api.ts                $DST/src/app/lib/
cp $SRC/test/chatscreen.test.tsx          $DST/test/
cp $SRC/test/lib.api-stream.test.ts       $DST/test/
```

### Step 3. `package.json` を新規作成（コピーしない）

```jsonc
{
  "name": "chokai-frontend", "private": true, "type": "module", "version": "0.1.0",
  "scripts": {
    "dev": "vite", "build": "vite build", "preview": "vite preview",
    "typecheck": "tsc --noEmit", "test": "vitest run", "test:watch": "vitest",
    "e2e": "playwright test", "lint": "eslint .",
    "fmt": "prettier --write src test e2e *.config.ts"
  },
  "dependencies": {
    "react": "18.3.1", "react-dom": "18.3.1",
    "react-markdown": "^10.1.0", "remark-gfm": "^4.0.1",
    "lucide-react": "0.487.0", "tw-animate-css": "1.3.8"
  },
  "devDependencies": {
    "@vitejs/plugin-react": "4.7.0", "@tailwindcss/vite": "4.1.12", "tailwindcss": "4.1.12",
    "typescript": "5.6.3", "vite": "6.3.5", "vitest": "^3.2.7", "jsdom": "^26.1.0",
    "@testing-library/react": "^16.3.2", "@testing-library/jest-dom": "^6.9.1",
    "@types/react": "18.3.12", "@types/react-dom": "18.3.1", "@types/node": "20.14.10",
    "@playwright/test": "^1.61.1", "prettier": "^3.9.5",
    "eslint": "^9.39.5", "@eslint/js": "^9.39.5", "typescript-eslint": "^8.64.0",
    "eslint-plugin-react-hooks": "^5.2.0", "eslint-plugin-react-refresh": "^0.4.26", "globals": "^15.15.0"
  }
}
```
バージョンは oc2026 で実際に動いている値を採用（package-lock 由来の実績値）。`tsconfig.json` / `tsconfig.node.json` は oc2026 のものをコピーして `paths` の `@/*` だけ維持。

> **注記**: nvm は `~/.bashrc` 経由のため非対話シェルでは読み込まれない。Makefile/CI から `node`/`npm` を呼ぶ場合は冒頭に `export NVM_DIR="$HOME/.nvm"; . "$NVM_DIR/nvm.sh"` を置く（`01_requirements.md` §同注記）。

### Step 4. `lib/chat-stream.ts`（新規）— SSE イベント型

`03 §3.2` の表を TypeScript に写す。

```ts
export interface ChatMessageWire { role: "user" | "assistant"; content: string; }
export interface ToolStartPayload { id: string; name: string; args: Record<string, unknown>; }
export interface ToolEndPayload { id: string; name: string; ok: boolean; summary: Record<string, unknown>; }
export interface Citation { doc: string; heading_path: string[]; }
export interface DonePayload { stop_reason: string; tool_calls: number; citations: Citation[]; }

export type ChatStreamEvent =
  | { type: "token";      text: string }
  | { type: "tool_start"; } & ToolStartPayload   // 実装では判別可能な形に整える
  | { type: "tool_end";   } & ToolEndPayload
  | { type: "done";       } & DonePayload
  | { type: "error";      message: string };

export interface ChatStreamHandlers {
  onToken?: (text: string) => void;
  onToolStart?: (p: ToolStartPayload) => void;
  onToolEnd?: (p: ToolEndPayload) => void;
  signal?: AbortSignal;
}
```

### Step 5. `lib/api.ts` の改修

1. 冒頭の `import type { components } from "./api-types"` と型エイリアス 35行（4〜45行）を**削除**。
2. `getAppConfig` 以降の全 API 関数（126〜361行）を**削除**。
3. `ApiError` / `request` / `safeJson` / `detailMessage`（63〜124行）は**残す**（`request` は使わなくなるが、将来の `GET /health` 等のために残置してよい。未使用なら削除可）。
4. `sendChatStream` を書き換え:
   - URL: `${API_BASE}/chat`
   - ボディ: `{ messages }`
   - 非 SSE 応答時の `return sendChat(...)` フォールバックを**削除**し、`throw new ApiError(...)` に変える。
   - `consume()` の分岐を `token`/`tool_start`/`tool_end`/`done`/`error` に差し替え。`done` を受けたら `donePayload` に保持し、ループ後に返す。
   - **フレーム分解ループ（234〜242行）は1文字も変えない。** ここがテスト済みの資産。
5. `API_BASE` は `import.meta.env.VITE_API_BASE ?? ""`（dev は Vite proxy 経由で空文字のまま動く）。

### Step 6. `ChatScreen.tsx` の改修（最大の作業）

**削る（行番号は oc2026 版）**:
- 14〜31行の import から `Recommendation`/`PlanGenerationResponse`/`FormatTag`/`InterestTag`/`getChatHistory`/`historyEntryToDisplay`/`levelByRank`/`recToProject`/`FORMATS`/`INTERESTS`/`Project`/`ProjectRow`/`DetailSheet`/`InlinePlanCard`/`LabLogo` を除去。
- `ChatMessage` の `recommendations`/`mentionedItemIds`/`planDraft` を除去し、`toolTrace?: ToolTraceEntry[]` / `citations?: Citation[]` を追加。
- props から `publicId`/`threadId`/`hasThreads`/`titleFor`/`catalogProjects`/`onRegisterPlan`/`onOpenPlan`/`interests`/`formats`/`preferencePanelSeen`/`onApplyPreferences`/`onDismissPreferencePanel` を**全削除**。残るのは `onSend` のみ（＋任意で `userName`）。
- 218〜248行の履歴フェッチ `useEffect` と `restoring` state を削除（`restoring` の参照箇所も整理）。
- `degraded` state と 521〜529行の縮退帯、および `topOffset` の `degraded ? 104 : 68` 分岐を単純化（`68` 固定）。
- 368〜383行の `shownById`/`detailProject`、584〜624行の推薦・言及・プランカード描画、698〜703行の `DetailSheet`、709〜716行の `visibleMentionIds`、725〜823行の `PlanPreferencePanel` を削除。

**残す（無改造）**:
- 165〜181行 `ensureTypewriter`、183〜192行 クリーンアップ、196〜201行 textarea 自動伸長。
- 252〜288行 スクロールアンカリング＋末尾スペーサー（`spacerAdjustRunsRef` の発散ガード込み。**これを消すと Maximum update depth に達する**とコメントに実測記録あり）。
- 403〜439行 composer（**`e.nativeEvent.isComposing` による日本語 IME 対策は必ず残す**）。
- 486〜515行 最下部ボタンの表示判定。
- 825〜837行 `ThinkingDots`。
- `data-testid` 群（E2E が依存）。

**書き換え**:
- `submit()`（290〜360行）: `onSend(text, handlers)` → `onSend(text, historySnapshot, handlers)`。`historySnapshot` は `messages.map(m => ({role: m.role, content: m.text}))`（**新しいユーザー発話を追加する前**の配列＋今回の user）。ハンドラを `onToken`/`onToolStart`/`onToolEnd` に差し替え、`toolTrace` を `useState` で持つ。`done` 後に `messages` へ `{role:"assistant", text, toolTrace, citations}` を確定追加。
- 挨拶（447〜462行）: `LabLogo` を外し、「鳥海国定公園の体験提案AI」等の見出しに。
- `STARTERS`（82〜87行）を鳥海の代表質問に差し替え。**44問評価セット（`eval/`）から型A/型B/型Dを1問ずつ採ると、E2E 手動確認の入口を兼ねられる**。例:
  - 「丸池様ってどんなところ？」（型A 概念）
  - 「祓川ヒュッテは予約が要りますか？」（型B 固有名詞）
  - （2026-11-01 改）プランの相談2つ「今度の週末、車で日帰りのプランを組んで」「子どもと雨でも楽しめる半日のプランを考えて」＋質問2つ「丸池様ってどんなところ？」「鳥海山の登山口はどこにありますか？」
  - 「鳥海山の登山口はどこにありますか？」
- 注意書き（683〜690行）: 「CPS AgentはAIです…」→ 「この回答はナレッジベースに基づく参考情報です。開催時期・料金・運行状況は一次情報でご確認ください。」（**FR-4.2 と原則4に整合する文言にする**）
- placeholder / aria-label: 「CPS Agentとチャット」→「鳥海国定公園について質問する」→（2026-11-01）「質問や、行きたい日の相談をどうぞ」

### Step 7. `components/ToolTrace.tsx`（新規）

§4.3 の仕様を実装。props は `{ entries: ToolTraceEntry[]; collapsed: boolean }`。`ToolTraceEntry = ToolStartPayload & { status: "running"|"done"; summary?: Record<string, unknown>; ok?: boolean }`。ラベル辞書はこのファイル内の定数。

### Step 8. `App.tsx` / `main.tsx` / `index.html`（新規・小）

```tsx
// App.tsx（骨子）
export default function App() {
  const handleSend = (text: string, history: ChatMessageWire[], handlers: ChatStreamHandlers) =>
    sendChatStream([...history, { role: "user", content: text }], handlers);
  return (
    <div className="h-full bg-background">
      <ChatScreen onSend={handleSend} />
    </div>
  );
}
```
`main.tsx` は oc2026 版から ServiceWorker 登録を除いた4行。`index.html` は `<title>鳥海国定公園 体験提案AI</title>` と `html,body{height:100%}` のインラインスタイルのみ残す。

### Step 9. `vite.config.ts`（新規・小）

```ts
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  server: { proxy: { "/chat": "http://localhost:8000", "/health": "http://localhost:8000" } },
});
```
`figmaAssetResolver` と `assetsInclude` は不要。

### Step 10. 接続確認（フェーズ7 の完了判定）

1. `npm run typecheck && npm run test` が緑（移植したユニットテストが通る）。
2. バックエンド（`uvicorn app.main:app --port 8000`）を起動し `npm run dev`。
3. ブラウザで「丸池様ってどんなところ？」を送信し、**次の4点を目視**:
   - `tool_start` でツールトレース行が出る（**FR-1.4 の受け入れ確認そのもの**）
   - `token` で本文が流れる（FR-1.2）
   - `done` で確定バブル＋畳まれたトレース
   - 本文に出典（編・見出し）が入っている（FR-4.1）
4. バックエンド停止状態で送信 → 会話内にエラーバブル（トーストではない）。
5. `npm run build` → `dist/` を FastAPI の `StaticFiles` か nginx から配信して同じ動作。

**任意の後追加（Stage 1 の必須ではない）**: localStorage への会話永続化、停止ボタン（`AbortController` は既にある）、`Citations.tsx`、PWA、ダークモードトグル（`theme.css` に `.dark` ブロックは既にあるが未配線）。

---

## 6. 決定事項レジスタ（本フェーズ分）

| ID | 決定 | 根拠 |
|---|---|---|
| F1 | 流用元は `oc2026/frontend/`（Vite 6 + React 18）。`frontend-next/` は使わない | `frontend-next/` にチャットUIが存在しない（§1.1） |
| F2 | Vite のまま維持。Next へは移行しない | Stage 1 に SSR/ルーティング/RSC の要件が無く、移植コストが純損（§1.1） |
| F3 | 通信は `fetch` + `ReadableStream` 手読みの SSE。`EventSource` は使わない | POST ボディが必要（`EventSource` は GET のみ）。oc2026 実装をそのまま流用（§1.2） |
| F4 | SSE フレーム分解ループは無改造で流用 | チャンク境界跨ぎの正しい処理＋既存テスト（§1.2, Step 5-4） |
| F5 | ツール実行表示は **1行上書き（oc2026）→ 累積トレース（本システム）** に格上げ | FR-1.4「何を調べているか」＋ R9 で最大6回反復するため（§1.4, §4.3） |
| F6 | ツール名→日本語ラベルの変換は**フロント側**で行う。バックエンドは `name`/`args` の事実だけ送る | 表示文言は UI の関心事。oc2026 はバックエンドで文字列化していたが踏襲しない（§4.3） |
| F7 | タイプライターを適応式（バッファ長に比例）に変更 | oc2026 は疑似ストリーム前提の固定速度。本システムは実トークンで到着レートが可変（§4.2） |
| F8 | 出典表示の一次は**本文**（LLM が書く）。UI の出典リストは補助・任意 | システムプロンプト制約①で担保済み。UI 二重化はノイズ（§4.4） |
| F9 | shadcn UI（60ファイル）と Radix 30パッケージは全削除 | ChatScreen が1つも参照していない（§1.3） |
| F10 | エラーは会話の中に置く（トーストで流さない） | oc2026 の方針を踏襲。再送導線が入力バーで完結する（§4.1） |

## 7. フェーズ4（`04_api.md`）へ渡す確認事項

1. `POST /chat` のリクエスト形（`{messages: [...]}`）と、履歴の上限（長い会話でリクエストが肥大する。Stage 1 は上限なしでよいか、直近N往復で切るか）。
2. `tool_start`/`tool_end` の `id` 発行（LangGraph の `astream_events` が持つ `run_id` をそのまま使えるか）。
3. `tool_end.summary` に載せるフィールドの確定（本書は `hits`/`no_hit`/`top_score`/`docs`/`total_matches`/`expanded_from` を想定）。
4. `done.citations` を「全ヒット」にするか「LLM が引用した分」に絞るか。
5. `X-Accel-Buffering: no` と `Cache-Control: no-cache` ヘッダ（oc2026 が付けている。nginx 配下でのバッファリング抑止に必須）。

## 8. 登録からチャットまでの通し確認（スマホ幅、計画2 Task 5）

### 8.1 やり方

- compose の4コンテナ（vllm・postgres・backend・frontend）を起動したまま、Playwright を**同じ compose ネットワーク上のコンテナ**で動かす（ホストから公開ポートへは届かないため）。
  `docker run --rm --network chokai-agent_default -v <スクリプトのディレクトリ>:/work -w /work mcr.microsoft.com/playwright:v1.47.2-jammy node flow.mjs <light|dark>`（宛先は `http://frontend`。`/work` に `npm i playwright@1.47.2` 済み）。スクリプトは作業用でリポジトリには入れない。
- 画面は 390×844・`deviceScaleFactor: 2`・`isMobile`・`hasTouch`。`colorScheme` を light と dark の2回。各段階でスクリーンショットを撮り、目で読む。あわせて横スクロール（`scrollWidth > clientWidth`）・高さ 44px 未満のボタン・ヘッダーの題名と右側（名前・ID・ログアウト）の重なりを数値で見る。
- 流れ：`/` →（未ログインで）`/login` → 「はじめての方は登録」→ ユーザー名 → `/login-id`（「コピー」。HTTP では clipboard が無いので「長押しでコピーできます」と ID の選択）→ 次へ → `/onboarding`（「滝・湧水・海」「温泉・ひと休み」）→ はじめる → `/` → 「今度の土曜、子どもと」→ プランのカード → スマホの全画面プラン（行程を下まで）→ 再読み込み → ログアウト → `/login` → ID（小文字で入れる）→ `/`。
- 保存の確認は `docker exec chokai-postgres psql -U chokai -d chokai -c "select id, title from conversations order by id desc limit 3;"`（読むだけ）。

### 8.2 確かめたこと（2026-10-18）

- light・dark とも全段階で横スクロールなし。再読み込み後もログインし直した後も、会話（2件）とプランのカードが残る。ヘッダーは名前を省略（「通し確認 1…」）し、題名の右端 188px・右側の始まり 222px で重ならない。プランは約6秒で返った。
- 見つけて直したもの：
  - 登録の直後に ID の画面を飛ばしてチャットへ進んでいた（`/login-id` → `/login` → `/`）。`useSyncExternalStore` による path の更新が `setUser` より先に描画され、未ログインの判定が走っていた。`App.tsx` で `flushSync(() => setUser(u))` の後に画面を移すようにした（ログインも同じ）。jsdom ではこの順序の入れ替わりが再現しないため、ブラウザでの通し確認で見つけた。
  - dark で、選択した ID が明るい面の上で白字になり読めなかった。ID の欄だけ選択色を反転させた（`selection:bg-on-dark selection:text-surface-dark`）。
  - 「はじめての方は登録」「ログイン ID をお持ちの方」のタップ領域が 36px だったので 44px にした。
- 残したもの（計画1 のチャット・プラン画面。別の計画が手を入れるため、ここでは直さない）：送信ボタン 36px、直し方のチップ 34px、全画面プランの「固定」「外す」28px・前提のチップ 27px・出典リンクなど 44px 未満のもの。

## 9. マイプランの通し確認（スマホ幅、計画3 Task 3・spec §5.1）

### 9.1 やり方

- §8.1 と同じ（compose ネットワーク上の Playwright コンテナ、390×844、light と dark）。スクリプトは作業用の `myplans.mjs`（リポジトリには入れない）。
- 流れ：`/register` → `/login-id` → 次へ → `/onboarding`「あとで決める」→ `/`（ヘッダーの右：「マイプラン」・ID のボタン。ID を押してメニュー）→ 「今度の土曜、子どもと」→ 全画面プラン →「このプランを登録」→「登録しました」→ 会話に戻る →「マイプラン」→ `/my-plans` の一覧 → 開く（読み取り専用の詳細）→ 一覧へ戻る →「削除」→「削除する」→「登録したプランはまだありません」→「チャットへ戻る」→ `/`。

### 9.2 確かめたこと（2026-10-18）

- light・dark とも全段階で横スクロールなし。ヘッダーは題名の右端 188px、右の並び 225〜374px で重ならない（名前・ID・ログアウトを ID のボタンのメニューに畳んだため。メニューのログアウトは 44px）。詳細はチップ・固定・外す・元に戻すが無く、カードと地図が出る。
- 見つけて直したもの：
  - 詳細のパネルが `.plan-panel` の `min-width: 420px` のまま描かれ、390px 幅で右が切れていた。`.saved-detail .plan-panel` で幅いっぱいにした（`plan.css`）。
  - dark で「削除する」（`bg-destructive` に白字）が読みにくかったので、枠と文字だけの赤にした。
  - 削除の確認文が2つのボタンと折り返して不揃いだったので、文を1行に分けた。
- 残したもの：「チャットへ戻る」「一覧へ戻る」は既存の `back-button`（33px。全画面プランの「会話に戻る」と同じ）。

## 10. 画面の言語（計画6・spec §7。2026-10-18）

- 辞書は `src/app/lib/i18n.ts` の1ファイル（ja／en、202 キー）。外部の i18n ライブラリは入れず、`t(key, params?)` と
  `LangProvider`／`useLang()` だけを持つ。差し込みは `{name}`。テスト（`test/i18n.test.tsx`）が、全キーに ja と en があること・
  差し込みの名前が両方で同じこと・en の文に日本語の字が無いことを見る
- 言語の決め方：ログイン前は `navigator.language`（ja* なら ja、ほかの言語は en、無い・空は ja）。ログイン後は `/auth/me`・ログインの応答の `lang`。
  チャットのユーザーメニューの JA | EN で `PUT /auth/lang` を送り、通ったら画面の言語を替える（切り替えの案内文「次に組むプランから英語になります」は
  2026-10-29 に研究者の指示で撤去）。失敗したら言語は変えず「言語を切り替えられませんでした」。`<html lang>` と `document.title`
  も今の言語にする
- 画面の枠（ボタン・見出し・前提の語の見出し・注記）は今の言語。サーバが作った payload の文（プランのカード・チップ・
  理由・変化の1行・会話の文）は組んだときの言語のまま描く（言語を切り替えても書き換えない）
- ルートのエラーはサーバの `error_code` を辞書 `route.err.<code>` で引く。`error_code` が無い・辞書に無いときはサーバの文
- 関心のチップの名前は `interest_tags.json` の `label_en`（`test/fixtures/interest_tags.json` の写しと比べる）
- 体験名・施設名などのデータの文は英語の画面でも日本語のまま（21編 §21.6）
- 通しの確認（§8.1 と同じやり方。390×844）：英語の全画面（light・dark）と日本語（計画6 Task 5）、設計書 §9 の流れを ja と en で
  （計画6 Task 6。21編 §21.6）
