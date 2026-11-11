# フェーズ8: Stage 1 最終評価報告

- 作成日: 2026-08-04
- 対象: develop ブランチ（実装コミット一式）
- 判定材料: 46問E2E評価 v7/v7b（2ラン）＋ 検索44問（02R）＋ 忠実性抜き取り5問

---

## 1. 結論

**Stage 1（Agentic RAG が動作し、正しい出力を返すことの確認）は完了と判定する。**
要件定義 9.1 の完了条件8項目のうち7項目を達成、1項目（原則4の断定禁止）に軽微な残課題2件（内容は正確・接地済みの表現違反）。

## 2. 完了条件との対照（01編 §9.1）

| # | 条件 | 判定 | 根拠 |
|---|---|---|---|
| 1 | ブラウザチャット・ストリーミング表示 | ✅ | frontend（Vite+React18、テスト90件）。SSE全系統を実機確認 |
| 2 | LLMが自らツール選択（ログ・UIで確認可） | ✅ | ToolTrace表示＋transcripts。E1=0.857/0.929（基準0.80） |
| 3 | 複数回のツール呼び出し（Agentic動作） | ✅ | E3（条件付き定義）=6/6。平均ツール1.5回/ターン、併用E5=1〜2/2 |
| 4 | 回答に出典（編・見出し） | ✅ | E4a=1.00/0.976、**ungrounded_citations=0（捏造ゼロ）** |
| 5 | ナレッジ外は「該当なし」と答え推測しない | ✅ | E4b=4/4（範囲外の岩木山・銀山温泉等を正しく対象外と明言） |
| 6 | 成立可否を断定しない | ⚠️ | E4c実違反2件（「無料で利用できます」「公共交通で行けます」。**内容は接地・正確**だが表現規則違反）。§5参照 |
| 7 | ローカルvLLMのみで動作 | ✅ | Qwen3-30B-A3B-Instruct-2507-AWQ-4bit（外部API不使用） |
| 8 | 評価セットで基準達成 | ✅ | 上記E1〜E5。検索側はrecall@5=0.95（02R） |

## 3. 最終構成（全決定の実測根拠つき）

```
LLM        Qwen3-30B-A3B-Instruct-2507-AWQ-4bit（3候補比較で全指標非劣後・3.7秒/ターン）
           vLLM 0.26 / max_len 16384 / tool parser hermes / 22.2GB
           初回のみ tool_choice=required ＋ scope_note ダミーツール（捏造ゼロの決め手）
検索       C4チャンク1,419 ＋ ruri-v3-310m密(CPU) ＋ bge-m3疎RRF ＋ 再ランク(既定off)
           Contextual Retrieval完全版はA/Bで不採用確定（§02R 6.7）
ループ     LangGraph StateGraph、二重予算（6回/11,000字※）、既出チャンク置換
プロンプト v7（7回の実測反復で確定。範囲外読み替え禁止・1論点1回・出典=編名>見出し）
API/UI     FastAPI SSE（5イベント）＋ 移植チャットUI（依存6パッケージ）
```

※03編の12,000字から変更。system＋ツール定義が実測5.7kトークンのため（§5-2）。

## 4. 改善の軌跡（プロンプト・構造の反復効果）

| | v2初回スモーク | v7最終（2ラン） |
|---|---|---|
| ツール未使用の回答 | 5問 | **0** |
| 出典捏造（ungrounded） | 3件 | **0** |
| E1 ツール選択 | 0.40（5問時点） | 0.857/0.929 |
| E4b 該当なし | — | 4/4 |
| 平均ターン時間 | — | 3.5秒 |

文言の強化だけでは「未検索回答→出典捏造」を塞げず、**構造的対策（初回tool_choice=required）が決定的**だった。これはR6の「ループ構造で塞ぐ」退避条件を部分適用した形。

## 5. 残課題（Stage 2 または運用で対処）

1. **E4c実違反2件/46問**: 「無料で利用できます」等、内容は正しいが原則4の表現規則に反する。プロンプトでは頭打ちで、**出力後の機械チェック（禁止パターン検出→書き換え要求）が確実**。Stage 2 で実装推奨
2. **16k文脈の余裕が227トークン**: プロンプト・ツール定義を増やすとHTTP 400が再発する。増やす際は予算の再計算が必須（03編の予算導出を実測ベースに改訂済み）
3. **ラン間分散**: E1で±0.07程度。今後の比較は2ラン以上で
4. **検索の残存失敗2問**（C01/F02、チャンク境界問題）: E2Eでは親セクション返却により実害が出ていないが、検索指標上は残存
5. **E1の型B基準**: grepでなくsearchを使って正答するケース4問。「grep強制」という基準側の再検討余地

## 6. 忠実性の抜き取り判定（5問、人手確認）

A04/B04/C02/F03/E01 で回答本文とツール結果の対応を確認し **5/5合格**。特筆: A04 は質問に仕込まれた誤解（「国の天然記念物と聞いた」）を正しく訂正（遊佐町指定天然記念物、出典つき）。年度注記・電話番号・料金はすべてツール結果からの転記で、記憶からの補完なし。

## 7. 起動手順（運用の最小手順）

**Docker での起動（推奨）: `make up`**

```bash
make doctor   # 前提診断（docker権限・GPU・HFキャッシュ・ポート）
make up       # vLLM / backend / frontend を一括起動 → http://localhost:5173
make down     # 停止
```

compose.yaml が下の3プロセスをそのままサービス化している（vLLM の引数・ポートは同一、
バックエンドは `VLLM_BASE_URL=http://vllm:8000/v1` / `EMBED_DEVICE=cpu`、
フロントは nginx が `/chat`・`/health` をバックエンドへ中継する）。
モデルの重みはホストの HF キャッシュ、検索インデックスは `backend/.cache/` を共有するので、
初回起動も約10秒で立ち上がる。詳細は README.md。

以下は Docker を使わない手動手順（`make dev-vllm` / `make dev-backend` / `make dev-frontend` が同じことをする）。

```bash
# 1. vLLM（GPU）
VLLM_HOST_IP=127.0.0.1 VLLM_USE_FLASHINFER_SAMPLER=0 \
llm/.venv-vllm/bin/vllm serve cpatonn/Qwen3-30B-A3B-Instruct-2507-AWQ-4bit \
  --max-model-len 16384 --gpu-memory-utilization 0.90 \
  --enable-auto-tool-choice --tool-call-parser hermes --host 127.0.0.1 --port 8000
# 停止は fuser -k 8000/tcp ＋ pkill -9 -f 'VLLM::EngineCore'

# 2. バックエンド（初回はインデックス構築で約18分、以後キャッシュで10秒）
cd backend && .venv/bin/uvicorn app.main:app --port 8100

# 3. フロント
cd frontend && npm run dev   # http://localhost:5173

# E2E評価の再実行
backend/.venv/bin/python eval/e2e_runner.py --run-name <名前>
```

## 8. 主要成果物の索引

| 種別 | 場所 |
|---|---|
| 設計文書 | docs/00〜06（決定レジスタ R1〜R11 は 03編 §6） |
| 検索実測 | docs/02R（§6.5 9モデル・§6.6 2サーバー・§6.7 Contextual Retrieval） |
| LLM選定 | docs/05_llm.md |
| 実装 | backend/（テスト107件）、frontend/（テスト90件） |
| 評価 | eval/（44+2問セット・E2Eランナー・結果は eval/e2e_results/） |
| 再現ハーネス | spike/（モデル・技術の差し替え検証に継続使用） |
