# 検索・RAGアーキテクチャの技術動向サーベイ（2026年10月時点）

**作成日**: 2026-10-08
**対象**: 鳥海国定公園 観光案内AIエージェント（Markdown 14編・約104万字の閉じた日本語コーパス、ローカル実行、評価セット44問）
**目的**: 現構成（C4チャンク + 密ベクトル ruri-v3-310m + 学習済みスパース bge-m3 lexical + RRF融合 + cross-encoder再ランク bge-reranker-v2-m3 + LangGraph tool-callingループ）が2026年の水準から見て妥当かを判定する材料を集める。
**調査方針**: 2025年後半〜2026年の一次情報を優先。各記述に公開年月を付す。全ての引用は WebFetch で実ページを開いて確認した（確認できなかったものは「未確認」と明記）。

---

## 1. 結論（5行）

1. **2026年の主流は依然として「密＋語彙のハイブリッド → RRF融合 → 再ランク」の2段構成**である。これは2026年6月のクロスアーキテクチャ横断ベンチマーク（HAKARI-Bench, 551タスク/43言語）が標準候補集合として採用しているのがまさに「BM25＋密ベクトルのRRF融合 top-100」であることに表れている。
2. **「語彙検索は古い」は2026年の文献に支持されない。** むしろ2026年に出た最も挑戦的な論文（Pi-Serini, 2026-05）は「密ベクトルの方が省略可能で、BM25だけで足りる」と主張している。否定されたのは *ハイブリッド* ではなく *密単独* である。
3. **理論面では単一ベクトルの限界が2026年に確定した**（ICLR 2026 採択の LIMIT、2026-08 の指数的分離定理）。これは後期相互作用（multi-vector）とスパースの価値を押し上げる論拠であり、密単独への移行を否定する方向に働く。
4. **生成検索は依然として本番非推奨**（識別子曖昧性・再現性）。**Agentic retrieval は多ホップ/深掘りで有効だがコーパス規模に脆い**（100K→200K文書で正答率 −13.6pt・コスト2倍超）、かつ**検索段でのクエリ分解は性能を下げる**（−1.6〜4.3pt。EMNLP 2026 Findings。分解は再ランク段に置けば +3.9〜7.6pt）。**長文脈丸投げは検索を置き換えない**（正答率 +7.7pt に対しトークン26倍）。
5. **したがって現構成は2026年の標準構成そのものであり「時代遅れ」ではない。** 時代遅れなのはアーキテクチャではなく**評価系**である: **recall@5=0.95 は飽和しており（Wilson 95% CI [0.849, 0.987]、幅13.9pt。完璧までの余地4.5pt < 対応つき検定の最小検出可能効果）、原理的にどんな改善も有意化できない。** その帰結として実際に誤判断が起きている — 本サーベイ中に、(a) **再ランクが既定で無効**（`rerank_enabled=False`。測定済みの +5pt を捨てている）、(b) **`ruri-v3-reranker-310m` が1問差で却下されている**（公開 JQaRA 1,667問では bge-reranker-v2-m3 に対し +19.6pt）ことを確認した。**評価セットの拡大が他のどの変更よりも先に来る。**

---

## 2. 調査結果

### A. 検索アーキテクチャの世代交代

#### A-0. まず「2026年の既定値」は何か

**HAKARI-Bench**（Yuichi Tateno、arXiv:2606.22778、**2026-06**）が2026年時点で最も直接的な答えを与える。35ベンチマーク・551検索タスク・43言語（日本語はタスク数上位10言語に入り27タスク）を統一条件に再構成し、**密33・学習済みスパース4・後期相互作用6・再ランカー11、計55モデル**を同一条件で比較したもの。MTEB retrieval v2 / MMTEB v2 / 英語BEIR(full) との順位相関は **Spearman > 0.97**。
URL: https://arxiv.org/abs/2606.22778 / 本文 https://arxiv.org/html/2606.22778v1

このベンチマークの設計自体が2026年の既定値を物語る。**再ランク対象の標準候補集合は「BM25と密ベクトルを RRF（rrf_k=100）で融合した top-100」**と定義されている。つまり2026年半ばの研究コミュニティは、ハイブリッド＋RRFを「実験条件として当然視される土台」として扱っている。

主要数値（nDCG@10 × 100、551タスクのマクロ平均）:

| 手法・モデル | スコア | 備考 |
|---|---|---|
| jina-embeddings-v5-text-small（密・最上位） | **64.93** | 密33モデル中1位 |
| jina-embeddings-v5-text-nano | 63.80 | |
| microsoft/harrier-oss-v1-0.6b | 63.68 | |
| perplexity-ai/pplx-embed-v1-0.6b | 63.64 | |
| google/embeddinggemma-300m | 62.58 | |
| **BM25** | **50.24**（マクロ）/ 47.64（マイクロ） | 語彙単独のベースライン |
| naver/splade-v3（学習済みスパース） | 34.16（全次元）〜29.31（強剪定） | 「SPLADE系は英語中心」のため多言語平均が低い |
| Qwen3-Reranker-0.6B（再ランク後） | **68.03** | 551タスク全体で唯一、最良密を上回った再ランカー |
| BAAI/bge-reranker-v2-m3（再ランク後） | **67.4**（短文多言語タスクのマクロ） | 同条件の最良密 65.9 を上回る |

**本プロジェクトに直結する所見**: 「短い多言語クエリ」という条件下で **bge-reranker-v2-m3 がマクロ 67.4 を出し、最良の密ベクトル 65.9 を上回った**。観光案内の短い日本語質問はまさにこの条件に当たるため、現構成の再ランカー選択は2026年の測定結果に裏付けられている。一方で「551タスク全体では Qwen3-Reranker-0.6B だけが最良密を超えた」とも報告されており、論文は「再ランカーが密を超えるかは *再ランカー一般の性質ではなく、適用スコープと再ランカーの種別*に依存する」と明示的に述べている。

量子化・次元削減のコスト（同論文、nDCG@10×100 の基準からの差分）:

| 設定 | 差分 |
|---|---|
| binary 量子化のみ | −6.50 |
| int8 量子化のみ | −1.95 |
| binary + rescore | **−0.93** |
| int8 + rescore | **−0.09** |

結論として「rescore を入れればこの小さなコストでほぼ完全に品質が回復する」。スパースの剪定については「文書側は 256 次元を超えると改善がほぼ無い（d=256→512 で +0.01〜0.04）一方、クエリ側の削減は敏感（+2.5〜3.6）」で、「文書側は安いつまみ」と結論している。

#### A-1. 密ベクトル単独 — 理論的に上限が確定した（2025-08 / ICLR 2026、2026-08）

**On the Theoretical Limitations of Embedding-Based Retrieval**（Orion Weller, Michael Boratko, Iftekhar Naim, Jinhyuk Lee、arXiv:2508.21038、**2025-08**、**ICLR 2026 採択**）。
URL: https://arxiv.org/abs/2508.21038 / 本文 https://arxiv.org/html/2508.21038v2

通信複雑性と符号ランクの古典的結果を検索に接続し、「クエリに対して top-k として返し得る文書部分集合の数は埋め込み次元で上限が決まる」ことを示した。必要最小次元は `d ≥ log C(n,k) / log(1 + 1/γ)`。経験的な自由埋め込み最適化（k=2）では:

- **d = 768 → critical-n ≈ 170万文書**
- d = 4096 → critical-n ≈ 2.5億文書

さらに LIMIT（Linguistically Simple, Geometrically Impossible Task）という検証データセットを作り、以下を測定（recall@k、full 設定）:

| モデル | Recall@2 | Recall@10 | Recall@100 |
|---|---|---|---|
| **BM25** | **97.8** | **100.0** | **100.0** |
| **GTE-ModernColBERT**（後期相互作用） | **83.5** | 97.6 | 99.1 |
| Gemini Embed | 33.7 | 72.4 | 87.9 |
| Snowflake Arctic L | 19.4 | 54.9 | 76.0 |
| Qwen3 Embed | 19.0 | 52.3 | 73.8 |
| Promptriever Llama3 8B | 3.0 | 6.8 | 18.9 |
| GritLM 7B | 2.4 | 4.1 | 12.9 |
| E5-Mistral 7B | 1.3 | 2.2 | 8.3 |

**条件の注意**: LIMIT は「関連文書の全組み合わせ」を敵対的に構成した合成データであり、*最悪ケース*の提示である。通常コーパスでの典型的な差を表すものではない。しかし「単一ベクトルには原理的に表現できない関連性パターンがあり、BM25と後期相互作用はそれを回避できる」という定性的主張は、構成に依存しない定理に支えられている。本プロジェクトは1419チャンクなので critical-n（170万）のはるか下であり、**次元ボトルネックが直接の制約になることはない**。ただし「密単独に完全移行しない」判断の理論的根拠にはなる。

**Retrieval Needs Multivectors: An Exponential Separation**（Mihir Agarwal, Viraj Agrawal, Sabyasachi Basu, Ankit Garg, Kirankumar Shiragur、arXiv:2608.21494、**2026-08**）。
URL: https://arxiv.org/abs/2608.21494

「全ての関連文書を全ての非関連文書より上位に順位付けするには、単一ベクトル埋め込みは指数サイズを要するが、多項式サイズのマルチベクトル埋め込みで足りる」という**明示的構成による指数的分離**を初めて与えた。ANDOR ベンチマークでの経験的検証では、単一ベクトルはゼロショットで低性能・ファインチューニングでも改善が限定的、マルチベクトルは一貫して上回りファインチューニングで大幅改善。論文は具体的な精度数値を主結果として提示していない（定性的比較が中心）。

#### A-2. ハイブリッド（密＋疎）＋再ランク ← 現構成

2026年の実測で最も良い成績を出しているのはこの構成である。

**From BM25 to Corrective RAG: Benchmarking Retrieval Strategies for Text-and-Table Documents**（Meftun Akarsu, Recep Kaan Karaman, Christopher Mierbach、arXiv:2604.01733、**2026-04**）。
URL: https://arxiv.org/abs/2604.01733

金融QAベンチマーク（**23,088クエリ / 7,318文書**、テキストと表の混在）で、疎・密・ハイブリッド融合・cross-encoder再ランク・クエリ拡張・インデックス拡張・適応的検索の**10戦略**を比較。指標は Recall@k, MRR, nDCG, Number Match。

- **最良は「ハイブリッド検索 + ニューラル再ランク」の2段パイプライン: Recall@5 = 0.816, MRR@3 = 0.605**
- **「BM25 が最先端の密検索を上回る。意味検索が普遍的に優位という通説に反する」**（金融文書は識別子・数値・厳密な用語に満ちているため）
- クエリ拡張と適応的検索は数値クエリに対して**ほとんど利益がなかった**
- Contextual Retrieval は**一貫した改善**をもたらした

**Balancing the Blend: An Experimental Analysis of Trade-offs in Hybrid Search**（Mengzhao Wang, Boyu Tan, Yunjun Gao, Hai Jin, Yingfeng Zhang, Xiangyu Ke, Xiaoliang Xu, Yifan Zhu、arXiv:2508.01405、**2025-08**、v2 **2025-11**）。
URL: https://arxiv.org/abs/2508.01405

全文検索・疎ベクトル・密ベクトル・テンソル（後期相互作用）の4パラダイムを**11個の実データセット**で評価。主要知見3点:

1. **「最弱リンク」現象** — 融合に混ぜた個々の弱い検索経路が全体精度を実質的に劣化させる
2. 最適構成はリソース制約とデータ特性に依存し「万能解はない」
3. **Tensor-based Reranking Fusion (TRF)** が主流手法と競合的で、テンソル検索の意味的能力を計算・メモリコストのわずかな割合で得られる

→ 現構成への示唆: 疎レイヤの品質が低いと**融合がむしろ害になりうる**。bge-m3 lexical weights の日本語品質を単独で測っておくべき（§4-②）。

**融合の工学は2026年に進展している**:

- **Exact Adaptive Hybrid Retrieval Without Fixed Top-L Cutoffs**（Chunran Zhang、arXiv:2608.07152、**2026-08**）: 「切り詰めた融合は完全リスト融合と一般には等価でない」という指摘が出発点。EAHR はクエリごとに実行深度を適応させ、Per-Vector Scalar Quantization と Posting Block-Max で再開可能なランキングを作る。**テストした150個のクエリ×スナップショット組み合わせの全てで完全リスト重み付きRRFの top-20 を再現**しつつ、ウォームキャッシュ下で TREC-DL 2019 で幾何平均 **23.35倍**、DL 2020 で **30.28倍**のレイテンシ改善。ただし「全リクエストで高速化を保証はしない」。
  URL: https://arxiv.org/abs/2608.07152
- **Top-K Is Not a Budget for Hybrid Retrieval**（Chunran Zhang、arXiv:2609.15143、**2026-09**）: DiBud はアクセス予算を直接入力として受け取り、認証済みの厳密RRF順位を逐次返す。アクセス予算2048で、均等アクセスに対し上位100位内の認証済み出力が **+7.86%**。95%品質保持でキャリブレーションすると、held-out クエリで平均 nDCG@20 の **95.05〜97.68%** を維持しつつ、厳密 top-20 完成に比べ **65.92〜99.53% 少ないアクセス**。
  URL: https://arxiv.org/abs/2609.15143
- **vstash: Local-First Hybrid Retrieval with Adaptive Fusion for LLM Agents**（Jayson Steffens、arXiv:2604.15484、**2026-04**）: SQLite 1ファイル（sqlite-vec + FTS5）上で、RRF に**クエリごとの適応的IDF重み付け**を加える。BEIR 753クエリで、ベクトル寄り構成とFTS寄り構成の **top-10 が74.5%のクエリで不一致**（＝両者は実際に別物を拾っている）。固定重みに対し適応RRFは5データセット全てで nDCG@10 改善、**ArguAna で最大 +21.4%**。SciFact で nDCG@10 = 0.7263。50Kチャンクで検索レイテンシ中央値 **20.9ms**。また BGE-small(33M) のファインチューニングで NFCorpus 最大 **+19.5%**、5データセット中3つで ColBERTv2(110M) に匹敵または優越。
  URL: https://arxiv.org/abs/2604.15484

**RRF の代替について**: 2026年時点でも RRF がスコア正規化不要・教師なしという理由で既定のまま。重み付き（凸）融合はラベル付きデータがある場合のみ調整すべき、という整理が一般的。vstash の「適応的IDF重み」のようにRRFの*中で*適応させる方向が2026年の進展方向。

#### A-3. 後期相互作用 / multi-vector

2026年は**理論的な追い風が強い一方、実務での置き換えは起きていない**という状態。

- **理論**: §A-1 の2本（ICLR 2026、2026-08 の指数的分離）がいずれも multi-vector 優位を示す。LIMIT で GTE-ModernColBERT が recall@2 = 83.5 と、密モデル（最高 33.7）を圧倒した。
- **コミュニティ**: **LIR: The First Workshop on Late Interaction and Multi Vector Retrieval @ ECIR 2026**（arXiv:2511.00444、**2025-11**）が開催される。提案書PDFは本文抽出ができず詳細は未確認だが、専用ワークショップが2026年に新設された事実自体が注目度の上昇を示す。
  URL: https://arxiv.org/abs/2511.00444
- **統一条件での実測**: HAKARI-Bench（2026-06）では後期相互作用6モデルが評価されたが、**総合マクロ順位で上位密モデルを上回らなかった**。論文は後期相互作用を「ColBERT系のトークン単位埋め込みの token-to-token MaxSim による候補生成手法」として扱っている。
- **小型化の進展**: **Fantastic (small) Retrievers and How to Train Them: mxbai-edge-colbert-v0**（Rikiya Takehi, Benjamin Clavié, Sean Lee, Aamir Shakir、arXiv:2510.14880、**2025-10**）。**17M / 32M パラメータ**という極小の後期相互作用モデルで、「短文ベンチマーク(BEIR)で ColBERTv2 を上回り」「長文脈タスクで前例のない効率性をもって大きく前進した」と報告。単一ベクトル密との具体的数値比較はアブストラクトからは取得できなかった。
  URL: https://arxiv.org/abs/2510.14880
- **日本語**: **JaColBERTv2.5**（Benjamin Clavié、arXiv:2407.20750、**2024-07**。査読版が『自然言語処理』32巻1号に掲載）。110Mパラメータ、4×A100で15時間未満の学習で、全日本語ベンチマーク平均 **0.752**（JaColBERTv2 の 0.720 から +4.5%、単一ベクトル単言語モデル最良の GLuCoSE 0.470 に対し +60%、**BGE-M3 の 0.714 に対し +5.32%**）。
  URL: https://arxiv.org/abs/2407.20750 / https://www.jstage.jst.go.jp/article/jnlp/32/1/32_176/_pdf
  **JaColBERT v3 は見つからなかった。** 2026年に日本語専用の新しい後期相互作用モデルが出た証拠は確認できなかった。多言語の後継としては「Wholembed v3」（2026-03、テキスト・コード・音声・画像統合の多言語後期相互作用モデル）がブログ情報として存在するが、一次情報（論文・モデルカード）を確認できなかったため**未確認**とする。
- 2026年の派生研究: ColBERT-Att（arXiv:2603.25248、2026-03）、EigenLI: Spectral Approximations to Late Interaction（arXiv:2609.07561、2026-09）、SmallReason-ColBERT（arXiv:2609.29652、2026-09）、MoganColBERT-TR（トルコ語、arXiv:2608.26344、2026-08）。いずれもアブストラクト以上の確認はしていない。

#### A-4. 学習済みスパース単独

**2026年時点で「スパース単独」は推奨されない。**

HAKARI-Bench（2026-06）の学習済みスパース4モデル（splade-v3, Splade_PP_en_v2, granite-embedding-30m-sparse, opensearch-neural-sparse-multilingual-v1）の成績は、BM25（マクロ50.24）より低く、上位密モデル（64.93）を大きく下回った。論文は理由を「**SPLADE系は英語中心**であり、多言語タスクを含む551タスク平均では低く出る」と明言している。つまり多言語・日本語環境では学習済みスパースを単独の第一段にするのは不利。

英語に限れば進展はある。Echo-Mistral-SPLADE（Mistral-7B + Echo embeddings を骨格とする学習済みスパース、元論文 arXiv:2408.11119、**2024-08**）が BEIR で既存SPLADE系を上回ると報告されているが、7Bを文書側推論に使うのは本プロジェクトの制約に合わない。推論フリー方向では Li-LSR（Effective Inference-Free Retrieval for Learned Sparse Representations、arXiv:2505.01452、**2025-05**、SIGIR 2025）が Splade-v3-Doc に対し MS MARCO で mRR@10 +1点、BEIR で nDCG@10 +1.8点と報告（いずれも検索スニペット経由の情報で、本文未確認）。

**日本語の学習済みスパース**: **hotchpotch/japanese-splade-v2**（**2024-12**公開、0.1B、**MITライセンス**）が現時点で確認できる最良の日本語専用スパース。JMTEB検索サブセット（スパースベクトル用に改変したコードで評価、学習データに JMTEB は含めず）:

| モデル | jagovfaqs | jaqket | mrtydi | nlp_journal (t-abs) | Avg <512 | Avg ALL |
|---|---|---|---|---|---|---|
| **japanese-splade-v2** | 0.7313 | 0.6986 | **0.5106** | **0.9831** | **0.7309** | **0.7722** |
| japanese-splade-base-v1 | 0.6499 | 0.6992 | 0.4365 | 0.8967 | 0.6906 | 0.7465 |
| GLuCoSE-base-ja-v2 | 0.6979 | 0.6729 | 0.4186 | 0.9511 | 0.6851 | 0.7336 |
| multilingual-e5-large | 0.7030 | 0.5878 | 0.4363 | 0.9470 | 0.6685 | 0.7098 |
| ruri-large | **0.7668** | 0.6174 | 0.3803 | 0.9658 | 0.6826 | 0.7302 |

URL: https://huggingface.co/hotchpotch/japanese-splade-v2 / https://secon.dev/entry/2024/12/19/100000-japanese-splade-v2-release/

**2024年12月のモデルなので「最新」ではない**。しかし2025〜2026年に日本語専用スパースの後継が出た証拠は見つからなかった。現構成が使っている bge-m3 の lexical weights は多言語汎用であり、日本語専用に学習された japanese-splade-v2 との比較は未実施である可能性が高い（§4-②）。

#### A-5. 生成検索 / Generative Retrieval

**2026年時点で本番投入は推奨されない。** 2026年の論文が示す状況は「理論上の強みは確認されたが、致命的な失敗モードが残り、かつ再現性に問題がある」。

**Generative Retrieval Overcomes Limitations of Dense Retrieval but Struggles with Identifier Ambiguity**（Adrian Bracher, Svitlana Vakulenko、ウィーン経済大学、arXiv:2604.05764v2、**2026-04**）。
URL: https://arxiv.org/html/2604.05764v2

LIMIT（50k文書 / 1,000クエリ）、LIMIT-H（hard negative 46件追加、50,046文書）、LIMIT-HS（負例を複製して曖昧性をスケール）で、生成検索（**SEAL, MINDER**、Natural Questions で事前学習しゼロショット評価）と密検索（E5-Mistral 7B, GritLM 7B, Promptriever Llama3, Qwen3 Embed, Gemini Embed, GTE-ModernColBERT, Snowflake Arctic L）、BM25 を比較:

| モデル | LIMIT R@2 | LIMIT-H R@2 | 変化 |
|---|---|---|---|
| MINDER (Oracle) | 0.988 | 0.655 | **−33.7%** |
| SEAL (BEAM) | 0.917 | 0.589 | **−35.8%** |
| BM25 | 0.857 | 0.249 | −70.9% |
| 密モデル群 | < 0.03 | — | 根本的失敗 |

生成検索は密検索の「ベクトルボトルネック」を克服する（LIMIT でほぼ完璧）が、**識別子曖昧性**（意味的に近い妨害文書と関連文書を区別する一意な識別子を生成できない）で崩れる。誤り分析では LIMIT-H/HS で「関連文書を優先する一意な識別子がゼロ」で、順位付けがランダム同等に退化した。

**ReDSI: Addressing the Reproducibility and Evaluation Consistency of Differentiable Search Indexing for Document Retrieval**（Vivien Nicolas, Hicham Randrianarivo, Pascale Sébillot, Caio Corro、arXiv:2609.08860、**2026-09**）。
URL: https://arxiv.org/abs/2609.08860

「DSI は再現が難しい。**3種の文書識別子（atomic / naive / semantic）すべてをカバーする公開実装が存在しない**、報告結果のばらつきが大きい、遍在する NQ320K データセットは Natural Questions から多様かつ不十分に規定された前処理で作られている」と文書化。初のオープンソース実装と NQ320K 構築パイプラインを提供し、既存 DSI ベースラインと競合または上回る結果を達成したとする（具体数値は本文未確認）。

→ **本プロジェクトへの適用可否: 否。** 1419チャンクの閉じたコーパスであっても、(a) 文書追加時に docID デコーダが未学習の識別子を出せない、(b) 観光コーパスには「獅子ヶ鼻湿原」「出壺」など意味的に近い固有名詞が多数あり識別子曖昧性が直撃する、(c) 学習コストが現構成の全層を足したより大きい。

#### A-6. Agentic retrieval

**2026年の知見は「深掘り・多ホップでは効くが、コストが一桁上がり、閉じた小コーパスの単発質問では見返りが薄い」。**

**Is Agentic RAG worth it? An experimental comparison of RAG approaches**（Pietro Ferrazzi, Milica Cvjeticanin, Alessio Piraccini, Davide Giannuzzi、arXiv:2601.07711、**2026-01**）。
URL: https://arxiv.org/abs/2601.07711
Naive RAG / Enhanced RAG / Agentic RAG の3パラダイムを比較し「どの条件でどれが望ましいか」を経験的に評価する論文。BEIR、AIME、ユーザ意図処理データセットを使用し、RAGAS と LLM-as-judge で評価、コストとレイテンシも測定している。**ただし結果表はPDFの圧縮ストリーム内にあり抽出できなかったため、具体的な数値は本サーベイでは未確認とする。** アブストラクトのレベルでは「利益は文脈依存」という方向性のみ確認できた。

**Rethinking Agentic Search with Pi-Serini: Is Lexical Retrieval Sufficient?**（Tz-Huan Hsu, Jheng-Hong Yang, Jimmy Lin、Waterloo大 / Stencilzeit、arXiv:2605.10848、**2026-05**）。
URL: https://arxiv.org/html/2605.10848v1

BrowseComp-Plus（**830クエリ / 100,195文書**）で、検索・ブラウズ・文書読解ツールを持つ検索エージェント Pi-Serini を BM25 だけで動かした:

| 指標 | Pi-Serini (gpt-5.5 + BM25) | 密検索ベースライン (Qwen3-embed-8b 等) |
|---|---|---|
| 正答率 | **83.1%** | 下回る |
| surfaced recall（証拠） | **94.7%** | 79.2% |
| surfaced recall（gold） | **94.4%** | 81.3% |
| コスト | $291.6 | $400.4+ |

さらに**システム設計側の効果が検索方式の違いより大きい**ことを示した: BM25 パラメータをデフォルトから調整すると **正答率 +18.0% / recall +11.1%**、検索深度を k=5 から k=1000 にすると **recall +25.3%**。結論は「**BM25 ベースの検索エージェントは密検索エージェントに匹敵または優越しつつ、評価コストを 3.3〜10倍削減できる**。決定的な要因は検索手法ではなくパラメータ調整と検索深度である」。

**Beyond Semantic Similarity: Rethinking Retrieval for Agentic Search via Direct Corpus Interaction**（Li, Zhang, Wei, Lu, Nie ほか16名、Texas A&M / Waterloo / UCSD / Stanford ほか、arXiv:2605.05242、**2026-05**）。
URL: https://ar5iv.labs.arxiv.org/html/2605.05242

エージェントが埋め込み検索器ではなく **grep / ファイル読み / bash** で生コーパスを直接探索する DCI（Direct Corpus Interaction）。オフラインインデックス不要。

| ベンチマーク | DCI-Agent-CC | 最良検索ベースライン |
|---|---|---|
| BrowseComp-Plus | **80.0%**（$1,016） | 69.0%（Qwen3-Embedding-8B、$1,440） |
| 多ホップQA 6種平均 | **83.0%** | 52.3%（ASearcher-Local-14B） |
| IR順位付け（BRIGHT 4 + BEIR 2、nDCG@10） | **68.5** | 47.0（ReasonRank-32B） |

ただしスケール脆弱性が明確: コーパスを 100K→200K 文書に拡張すると**正答率 −13.6pt、1問あたりツール呼び出し 38.5→86.9、コストが2倍超、レイテンシも2倍超**。400K文書では正答率 37.5%、平均122.4呼び出し、20例がツール予算上限で打ち切り。

→ **本プロジェクトへの示唆は興味深い。** 1419チャンク（104万字）という規模は DCI の得意領域（grep が効く小規模生コーパス）にぴったり当てはまる。閉じた Markdown 14編に対して `grep` ツールを LLM に与えるのは、現在の2ツール構成への**低コストな追加候補**になる（§4-④）。

**When Should Queries Be Decomposed? A Stage-Aware Study of Query Decomposition for Multi-Condition Retrieval**（Bochao Yin, Xuan Lu, Zhengyu Qi, Xiaoyu Shen、arXiv:2606.08577、**2026-06**、**Findings of EMNLP 2026**）。
URL: https://arxiv.org/abs/2606.08577 / 本文 https://arxiv.org/html/2606.08577

これは LangGraph の tool-calling ループを持つ本プロジェクトに**直接の設計指針**を与える。MultiConIR と SSRB で、クエリ分解を検索段で行うか再ランク段で行うかを分けて測定:

- **検索段での分解は性能を下げる**: 複雑クエリ（Q4-Q10）で **nDCG@10 が 1.6〜4.3 ポイント低下**。原因は「意味的希釈」（semantic dilution）— 複雑クエリは複数条件が合わさって強い識別信号を作っているのに、分解するとその連言構造が失われ、各サブクエリが「1条件だけ満たす文書」を大量に拾ってしまう。
  - 検索器: BGE-large-en-v1.5（−4.3pt）、Qwen3-Embedding-0.6B / 4B / 8B（−1.6〜−2.2pt 帯）
- **再ランク段での分解は性能を上げる**: 標準再ランクに対し **nDCG@10 が 3.9〜7.6 ポイント改善**。細粒度の制約検証ができるようになるため。
  - 再ランカー: **bge-reranker-v2-m3（+3.9pt）**、Qwen3-Reranker-0.6B（+7.6pt）、Qwen3-Reranker-4B（+6.8pt）、Qwen3-Reranker-8B（+5.9pt、素のベースラインに対しては +11.6pt）
- 提案手法 Stage-Aware Decomposition は「初期検索ではクエリを分解せず、再ランク時に分解する」。SSRB での汎化検証は Qwen3-Embedding-4B + Qwen3-Reranker-8B で実施。

→ **現構成でエージェントがクエリを言い換え・分割して複数回検索するなら、それは検索段での分解であり、この論文の測定では逆効果の領域**。再ランカー（まさに bge-reranker-v2-m3 で +3.9pt が測られている）側に条件分解を持ち込む方が筋が良い。

#### A-7. 長文脈への丸投げ

**2026年時点で、長文脈は検索を置き換えない。** 真面目な論文で「長文脈が検索を不要にする」と主張するものは見つからなかった。

**Context Rot: Why LLMs Degrade as Context Grows**（Kelly Hong, Anton Troynikov, Jeff Huber、Chroma Research、**2025-07-14**）。
URL: https://www.trychroma.com/research/context-rot

**18モデル**（Claude Opus 4 / Sonnet 4 / Sonnet 3.7 / Sonnet 3.5 / Haiku 3.5、o3、GPT-4.1 / mini / nano、GPT-4o、GPT-4 Turbo、GPT-3.5 Turbo、Gemini 2.5 Pro / Flash、Gemini 2.0 Flash、Qwen3-235B-A22B / 32B / 8B）で、意味マッチを要する拡張版 Needle in a Haystack、LongMemEval（平均113kトークン）、単語反復（25〜10,000語）、妨害文書の影響、haystack構造を測定。主要知見:

1. needle-question の類似度が低いペアでは、文脈長に対する性能低下が加速する
2. **LongMemEval で、焦点を絞ったプロンプト（約300トークン）と全文プロンプト（113kトークン）の間に、全モデルファミリにわたる実質的な性能差**がある
3. 単語反復は長さとともに一貫して劣化
4. 妨害文書の効果は一様でなく、特定のものが幻覚応答に頻出する
5. 直感に反して、**シャッフルした haystack の方が論理的に構造化されたものより一貫して性能が良い**（18モデル全てで）

**The Token Tax of Epistemic Accuracy: Comparing RAG and Long-Context Architectures for Document-Grounded Generative AI Applications**（Austin Hamilton, Ryan Singh, Michael Wise, Ibrahim Yousif, Arthur Carvalho, Zhe Shan, Mohammad Mayyas, Lora A. Cavuoto, Fadel M. Megahed、arXiv:2606.20898、**2026-06**）。
URL: https://arxiv.org/abs/2606.20898

**3機械・2小規模言語モデル・972件の回答**を評価:

| 方式 | 正答率 | トークンコスト |
|---|---|---|
| 長文脈プロンプティング | **73.1%** | semantic RAG の **26倍/クエリ** |
| semantic RAG | 65.4% | 基準 |

論文は「**+7.7ポイント**の改善を26倍のコストに対して秤にかけよ」とし、普遍的な勝者を宣言せず組織の制約に応じた選択を促している。

**Can Language Models Actually Retrieve In-Context? Drowning in Documents at Million Token Scale**（Siddharth Gollapudi, Nilesh Gupta, Prasann Singhal, Sewon Min、arXiv:2607.01538、**2026-07**）。
URL: https://arxiv.org/abs/2607.01538
「言語モデルは根本的にスケールでの真の in-context 検索に苦戦する」とし、文脈窓を広げるだけでは情報探索の問題は解けず、**明示的な検索機構と構造化インデックスが実用上不可欠**と結論。

→ **本プロジェクトの場合**: 104万字は Qwen3 のトークナイザでおよそ70〜100万トークン規模になる（日本語は1文字≒0.7〜1トークン）。24GB VRAM のローカル実行でこれを毎クエリ投入するのは物理的に不可能であり、長文脈丸投げは**そもそも選択肢ではない**。ただし「1419チャンクのうち、ある程度の章（例えば該当する1編＝7〜8万字）を丸ごと渡す」という中間戦略は Context Rot の測定範囲内（113kトークンで既に劣化）なので、慎重に扱うべき。

#### A-8. GraphRAG / entity-centric / 構造化検索

**GraphRAG-Bench: Challenging Domain-Specific Reasoning for Evaluating Graph Retrieval-Augmented Generation**（Yilin Xiao, Junnan Dong, Chuang Zhou, Su Dong, Qian-wen Zhang, Di Yin, Xing Sun, Xiao Huang、arXiv:2506.02404、**2025-06**）。
URL: https://arxiv.org/abs/2506.02404
20冊のコア教科書・16分野から作った「大学レベルの、多ホップ推論を要する領域特化質問」のベンチマーク。**9個の現代的GraphRAG手法**をパイプライン全体にわたって評価。**具体的な数値結果はアブストラクトページから抽出できず未確認**。

ベンダー/技術ブログ由来の数値（**一次情報未確認、参考扱い**）として「単一ホップの事実照合では素のRAGが優位（F1 64.8 vs 最良グラフ手法 63.0）、多ホップ推論（MultiHop-RAG）ではグラフ誘導検索が優位（70.3 vs 67.0）」「GraphRAG のインデックス構築は 500ページで45分・$50〜200（GPT-4価格）に対し、同コーパスのベクトル埋め込みは$5未満」という報告がある。方向性としては「**タスク依存で、単一ホップの事実照合には不要、多ホップには有効、インデックスコストが一桁高い**」が2026年の整理と見える。

**本プロジェクトとの関係**: 本リポジトリには既に `docs/09_gazetteer_survey.md`（gazetteer / entity-linking の先行研究サーベイ、出典96本）がある。観光コーパスの固有名詞問題に対しては、GraphRAG のような全体グラフ構築より **gazetteer による固有名詞の正規化・異表記吸収**のほうがコスト対効果が高い。これは §D の「密ベクトルの固有名詞弱点」への直接の対策でもある。

---

### B. 埋め込みモデルの最前線（2026年）

#### B-1. ベンチマークの世代交代: MTEB → MMTEB / RTEB、JMTEB → JMTEB v2.0

**MTEB は単一のリーダーボードではなくなり、ファミリになった。**

- **MMTEB**（Enevoldsen et al.、**ICLR 2025 / 2025-05**）: 500以上のデータセット、250以上の言語。MTEB を吸収した多言語スーパーセット。**JMTEB の検索・再ランクサブセットは MMTEB に取り込まれている**。
- モデルカードで現在見かけるタスクスイート名は「MTEB English v2」「MMTEB Multilingual v2」。「MTEB v2」という独立した製品は**見つからなかった**。
- **RTEB（Retrieval Embedding Benchmark）**: **2025-10-01** に HuggingFace ブログで発表（Frank Liu (MongoDB), Kenneth Enevoldsen, Roman Solomatin, Isaac Chung, Tom Aarsen）。
  URL: https://huggingface.co/blog/rteb / https://github.com/embedding-benchmark/rteb
  動機は明示的に「**generalization gap**」＝公開テストデータへの過学習（teaching to the test）。構成は**公開データセット＋MTEB メンテナが保持する非公開データセット**で、4段階の公開度スキーム（Tier 0 完全公開 〜 Tier 3 完全非公開）。1データセットあたり1,000文書以上・50クエリ以上。指標は nDCG@10。**日本語を含む20言語**、法務・医療・金融・コード・一般ドメイン。診断上の要点は「**公開スコアと非公開スコアの乖離が大きいモデルは過学習している**」。なお非公開カラムは一時的に削除されている（embeddings-benchmark/mteb issue #3934）。

**汚染・過学習批判（明示的に記録する価値がある）**:

- **Nils Reimers（2024-12）**: 「MTEB の訓練スプリットで学習してリーダーボード提出のために MTEB で評価することは意図されていなかった……これらの訓練スプリットを公開したのは大きな間違いだった」（MTEB issue #5492 で引用）。
- **MTEB issue #5492（2026-09-19 起票、未解決）**: MTEB データセットでの学習が許容されるか非推奨かについて**明確なコンセンサスがない**と報告。2026年9月時点で MTEB プロジェクト内部でも汚染問題は形式的に未解決。
- **A Systematic Multi-Domain Evaluation of Document Retrievers**（Velev & Spitz、arXiv:2609.29455、**2026-09-24**）: 33検索器 × 7 IRデータセットを統一計算条件で既製のまま評価。NV-Embed-v2 が7データセット中4つで最良だが「実質的なクエリレイテンシ」を伴う。**SPLADE-v3（疎）が最上位手法に匹敵し、はるかに低レイテンシで MS MARCO では首位**。GritLM が指示追従データセットで最良。
  URL: https://arxiv.org/abs/2609.29455

**JMTEB v2.0 — 日本語の権威あるベンチマークが更新された（重要）**

**Li, Ohagi, Ri, Fukuchi, Shibata (SB Intuitions), Kawahara (早稲田大)、"JMTEB and JMTEB-lite"、LREC 2026、pp. 7423–7434、2026-05**。
URL: https://aclanthology.org/2026.lrec-1.588/

- **JMTEB v2.0 = 28データセット × 5タスクファミリ**（Retrieval 11, Classification 7, Reranking 5, Clustering 3, STS 2）。2025年9月時点の構成。指標は nDCG@10（Retrieval・Reranking）、macro-F1、v-measure、Spearman。
- **バージョン差に注意（本サーベイで最も重要な訂正点）**: 旧 JMTEB（2024-05時点）は**6タスク/16データセット**で PairClassification 列を含んでいた。**ruri-v3 のモデルカードが掲げる有名な「77.24」は旧16データセット版の値であり、JMTEB v2.0 ではない。同じモデルの JMTEB v2.0 スコアは 75.85 である。** 両者を混在させてはならない。
- **JMTEB-lite**: hard-negative プーリングで重い6コーパスを縮小（Mr.TyDi-ja 7,000,027 → 93,382文書、残存率1.33%、MIRACL 6,953,614 → 105,064）。**41モデルで平均5.1倍の高速化**（sarashina-embedding-v2-1b の全評価が A100 80GB 1枚で約10時間 → 約1.5時間）。忠実度は全データセットで **Spearman ρ・Pearson r > 0.99**、Kendall τ > 0.94。
- JMTEB 自身の Limitations: 「複数の Retrieval データセット（Wikipedia 由来の JAQKET, MIRACL, Mr.TyDi-ja 等）が多くの事前学習コーパスに含まれている可能性が高いため、開発者には漏洩の可能性を申告するよう求めている」。

#### B-2. 日本語の現状: ruri-v3-310m はまだ最上位か → **はい。置き換わるものは出ていない。**

**JMTEB v2.0 Table 1（公開40モデル、2025-09-30 評価、LREC 2026 論文）** から抜粋。Avg は28データセット全体の平均:

| モデル | 種別 | パラメータ(M) | **Avg** | Retrieval | STS | 分類 | 再ランク | クラスタリング | ライセンス |
|---|---|---|---|---|---|---|---|---|---|
| sbintuitions/sarashina-embedding-v2-1b | LLM | 1224 | **76.38** | 76.48 | **84.22** | 77.14 | **86.28** | **52.56** | **非商用** |
| **cl-nagoya/ruri-v3-310m（現構成）** | BERT | 314 | **75.85** | 76.03 | 81.59 | **77.65** | 85.84 | 50.52 | **Apache 2.0** |
| cl-nagoya/ruri-v3-130m | BERT | 132 | 75.52 | **76.45** | 81.05 | 75.65 | 85.71 | 51.13 | Apache 2.0 |
| sarashina-embedding-v1-1b | LLM | 1224 | 74.87 | 74.53 | 81.71 | 77.20 | 84.36 | 50.30 | 非商用 |
| pfnet/plamo-embedding-1b | LLM | 1051 | 74.85 | 75.14 | 83.15 | 77.29 | 85.05 | 52.50 | Apache 2.0 |
| cl-nagoya/ruri-v3-70m | BERT | 70 | 73.95 | 74.23 | 80.96 | 74.45 | 84.21 | 49.95 | Apache 2.0 |
| OpenAI text-embedding-3-large | API | — | 73.86 | 71.95 | 82.52 | 77.27 | 83.06 | 51.82 | API |
| cl-nagoya/ruri-large-v2 | BERT | 337 | 73.63 | 71.87 | 83.18 | 76.10 | 83.89 | 50.88 | Apache 2.0 |
| cl-nagoya/ruri-v3-30m | BERT | 37 | 72.95 | 72.84 | 81.78 | 73.35 | 82.93 | 49.90 | Apache 2.0 |
| **BAAI/bge-m3（現構成の疎の出所）** | BERT | 568 | 72.46 | 73.70 | 79.74 | 74.10 | 84.10 | 45.56 | MIT |
| pkshatech/GLuCoSE-base-ja-v2 | BERT | 133 | 71.11 | 68.45 | 82.95 | 73.52 | 82.63 | 48.19 | Apache 2.0 |
| intfloat/multilingual-e5-large | BERT | 560 | 70.67 | 67.65 | 80.86 | 72.30 | 83.01 | 50.58 | MIT |
| google/embeddinggemma-300m | BERT | 303 | 70.59 | 66.18 | 82.74 | 76.14 | 80.93 | 49.48 | Gemma Terms |
| sentence-transformers/LaBSE | BERT | 470 | 52.79 | 13.18 | 76.56 | 71.85 | 67.01 | 39.82 | Apache 2.0 |

論文から直接引用に値する3点:

1. **Qwen3-Embedding が JMTEB v2.0 Table 1 に全く含まれていない。** どのサイズについても査読済みの JMTEB v2 スコアが存在しない — 実質的な空白。
2. §3.3.4: 「ruri-v3-70m（ModernBERT ベース）は平均 73.95 を達成し、4倍以上小さいにもかかわらず ruri-large-v2（73.63）をわずかに上回る」
3. 「**モデル規模のスケーリングによる収穫逓減が今や顕著**……最高性能の1.2Bモデルは、はるかに効率的な314Mモデルに対して平均スコアでわずかな改善しか提供しない」

**cl-nagoya に ruri-v3 より新しいものはあるか → ない。** HuggingFace API で `cl-nagoya` org を作成日降順で取得すると、最新モデルは **ruri-v3-310m（2025-04-09 作成）**。それ以降なし。`ruri-v3-reranker-310m` は 2025-04-06。**2026-10-08 時点で ruri-v4 は存在しない。**（https://huggingface.co/api/models?author=cl-nagoya&sort=createdAt）

同様に:
- `sbintuitions` は **sarashina-embedding-v2-1b（2025-07-30）**以降、埋め込みモデルをリリースしていない（以降は TTS/OCR/vision/speech。`nest-ja-*` は音声SSLであり埋め込みではない）。なお SB Intuitions のブログに「Sarashina3 embedding: 日本語に強い最新のテキスト埋め込みモデル」（2026-07-02）があるが、**本サーベイでは一次モデルカードを確認できておらず、ライセンス（Sarashina 系は非商用）の確認も取れていないため未確認とする。**
- `retrieva-jp` は amber-base/large（2025-03-07）以降なし。
- **Rakuten / CyberAgent / LINE・LY / Stockmark からの2025年後半〜2026年の日本語埋め込みモデルのリリースは見つからなかった。**
- 『自然言語処理』33巻2号（**2026-06-15**）に「Ruri：日本語に特化した汎用テキスト埋め込みモデル」（塚越駿・笹野遼平）が掲載。つまり ruri 系は2026年に**正式に査読公表された**（陳腐化したのではない）。

**2026年に日本語側で新しいもの**:

- **hotchpotch/bekko-embedding-v1-a8m / a25m**（**2026-07-28/29、MIT**）: 超小型多言語（活性パラメータ 7.67M / 24.93M、総 106M/123M、mmBERT MoE 風 13層×384隠れ、384次元、8192文脈、MRL 256/128/64）。MMTEB-ML-v2 Retrieval で a25m **57.5** 対 multilingual-e5-large 53.7 / BGE-M3 54.6 / gte-multilingual-base 57.2。
  **著者自身の明示的な指針: 「日本語のみの用途なら ruri-v3 シリーズは小さく Bekko より高性能です」**。対象は Raspberry Pi / ブラウザ / CPU。
  URL: https://secon.dev/entry/2026/07/29/080000-bekko-embedding/
- **HAKARI-Bench**（§A-0）も2026年の日本語コミュニティ由来の成果。

**NLP2026（言語処理学会 第32回年次大会、2026-03-09〜13、宇都宮）**: 全プログラム索引を確認したところ、**新しい日本語埋め込みモデルの発表はなかった**。関連発表:

| 番号 | 著者・所属 | タイトル |
|---|---|---|
| P2-17 | 沖本祐典・中野佑哉・官上大輔（LINEヤフー） | 長文脈LLMによるゼロショット文書ランキングにおけるランキング手法とモデル規模が有効性・効率性に与える影響 |
| P2-18 | 勝野晃弘ほか（NTT） | 非関連度スコアを用いたpointwiseリランキング手法の検証 |
| P1-4 | 小島幹・岩﨑雄介・山本昌輝（DTEN） | Matryoshka表現学習を考慮した埋め込みモデル蒸留 |
| **P1-6** | **藤巻晴葵ほか（筑波大）** | **NumColBERT: マルチベクトル検索パイプラインを維持した数値条件対応検索モデルの提案** |
| P2-8 | 佐々木峻ほか（Acroquest） | 日本語RAG検索における省略由来の曖昧クエリ検知 |
| P1-10 | 高見昂季ほか（神戸大） | ナレッジグラフRAGにおける語彙的マッチングを用いた検索精度の改善 |
| P1-13 | 樽谷洋希ほか（京大） | Japanese Patent Retrieval（ハイブリッド文脈＋ドメイン適応辞書） |
| P2-20 | 清恵人ほか（都市大） | Graph RAGにおけるGNN検索器の埋め込み次元スケーリングの検討 |
| B3-13 | 新井雅稀ほか（早稲田大・NTT） | RAG の検索設計がLLM の安全性に与える影響の体系的評価と分析 |

URL: https://www.anlp.jp/proceedings/annual_meeting/2026/

**P1-6「NumColBERT」は本プロジェクトに直結する**（観光コーパスの標高・所要時間・料金といった数値条件への対応を、マルチベクトル検索パイプラインを維持したまま行う提案）。§D-1 の Opitz & Michail（2026-09）が指摘した「埋め込みは物理量を弱くしかモデル化しない」問題への日本語コミュニティからの応答にあたる。

#### B-3. 多言語モデル vs 日本語専用 — 差は依然として実在する

- **EmbeddingGemma-300m**（hotchpotch 測定、旧16データセット JMTEB、**2025-09-18**）: **avg 58.10 / Retrieval 42.18** 対 ruri-v3-310m avg 77.24 / Retrieval 81.89、multilingual-e5-small avg 69.52。著者「最近の MTEB 高評価マルチリンガル embedding モデルは、日本語性能が低い」。
  URL: https://secon.dev/entry/2025/09/18/100000-embedding-gemma300m/
  **ただし重大な注意**: LREC の JMTEB v2 論文は EmbeddingGemma を **70.59 avg / 66.18 Retrieval** と評価しており、hotchpotch の 58.10/42.18 を大きく上回る。ベンチマークのバージョンが違うことに加え、LREC 著者は「各モデルが最適性能を達成するよう、プレフィックス/指示の設定を綿密に文書化した」と述べている。乖離の最有力原因は**プレフィックス処理**（EmbeddingGemma は `task: search result | query:` / `title: … | text:` を要求する）。これは「**プレフィックス処理が JMTEB で10点以上の価値を持ちうる**」という最良の具体例である。
- **Qwen3-Embedding-0.6B**（hotchpotch 測定、旧 JMTEB、**2025-06-11**）: Retrieval **72.81** 対 ruri-v3-310m **81.89**。分類 66.09、再ランク 93.10、クラスタリング 48.84、PairClassification 62.42（STS はエラーで除外。検索・再ランクは指示プレフィックス使用）。著者「日本語の結果は振るわない」、ruri-v3 は「圧倒的に高性能」。4B/8B は未測定。
  URL: https://secon.dev/entry/2025/06/11/100000-qwen3-embedding-jmteb/
- **閉じたドメインでの実務ベンチマーク（2026-02-12、§D-2 で詳述）**: 日本語のみの P@1 は Gemini 0.592 / ruri-v3 0.554 / bge-m3 0.552 / OpenAI-3-large 0.546。**ruri-v3 は英語クエリ（0.538）や韓国語クエリ（0.560）でも崩れなかった**。著者の説明は「コーパスが日本語なら、クエリ言語の理解力よりも『日本語ドキュメントの意味を正しくエンコードする力』が支配的」。**これは本プロジェクトの閉じた日本語コーパスに直接当てはまる。**
- **nano-BEIR-ja での反証**（Ahogrammer、**2026-04-10**）: nDCG@10 で **jina-embeddings-v5-text-small 0.6152 が最高**、ruri-v3-310m 0.5788、ruri-v3-130m 0.5663、Qwen3-Embedding-0.6B 0.5580、ruri-v3-70m 0.5583、ruri-v3-30m 0.5399。結論「Jina系とpplx-embedが強く……日本語モデルとしてよく使われているruri-v3やsarashina-embedding-v2-1bは、今回の条件では最上位には到達しませんでした」。
  URL: https://hironsan.hatenablog.com/entry/benchmark-nano-beir-ja
  **ただし jina-embeddings-v5 は CC BY-NC 4.0（非商用）であり、本プロジェクトの商用利用可制約を満たさない。**

#### B-4. 2025H2〜2026年の新しい埋め込みモデル（オープンウェイト・商用可・24GB で実行可能か）

| モデル | 公開 | パラメータ | 次元 / 文脈 | ライセンス | 商用可 | 備考 |
|---|---|---|---|---|---|---|
| Qwen3-Embedding 0.6B/4B/8B | 2025-06-05 | 0.6/4/8B | 1024/2560/4096、32K | **Apache 2.0** | 可 | リリース時 MTEB-multilingual 1位（8B = 70.58 Mean(Task)）。**JMTEB v2 の数値が存在しない** |
| EmbeddingGemma-300m | 2025-09 | 308M | 768（MRL 512/256/128）、**2048文脈のみ** | Gemma Terms | 可（Gemma条件） | プレフィックス必須 |
| **Nemotron-3-Embed 1B / 8B** | **2026-07-16** | 1.14B / 8.0B | 2048 / 4096、32K | **OpenMDW-1.1**（カードに commercial use 可の記載） | 可 | **34言語（日本語含む）。オープン勢で RTEB 最良: 8B が RTEB 78.5 / MMTEB-Retrieval 75.5 で RTEB 総合1位を主張（2026-07-16）。1B は RTEB 72.38 / MMTEB-R 71.04**。`query:`/`passage:` プレフィックス、MRL は切り出し＋再正規化 |
| jina-embeddings-v5-text-small / -nano | 2026-02-19 | 677M / 239M | 1024 / 768、32K / 8K | **CC BY-NC 4.0** | **不可（非商用）** | small: MMTEB 67.0 / MTEB-en 71.7、nano: 65.5 / 71.0。small は4つのタスクLoRAアダプタ、MRL 32–1024 |
| bekko-embedding-v1-a8m / a25m | 2026-07-28/29 | 活性 7.67M / 24.93M | 384、8192、MRL 256/128/64 | **MIT** | 可 | 超小型。著者自身が「日本語専用なら ruri-v3 の方が小さく高性能」と明言 |
| KaLM-Embedding-Gemma3-12B-2511 (Tencent) | 2025-11-27 | 11.76B | 3840（MRL〜64）、32K | 独自 `tencent-kalm-embedding-community` | **要確認** | 2025-11時点で MMTEB 1位、平均 72.32（Retrieval 75.66）。24GB では厳しい |
| Nomic Embed Text v2 (MoE) | 2025-02-12 | 約475M | 約100言語 | Apache 2.0 | 可 | 初の MoE 埋め込み |
| **ruri-v3-310m（現構成）** | 2025-04-09 | 315M | 768、8192 | **Apache 2.0** | 可 | JMTEB v2.0 で40モデル中2位（75.85）。MRL は非対応 |
| PLaMo-Embedding-1B (PFN) | 2025-04 | 1.05B | 2048 | **Apache 2.0** | 可 | JMTEB v2 avg 74.85 |
| sarashina-embedding-v2-1b | 2025-07-30 | 1.22B | 1792、8192 | **Sarashina NonCommercial** | **不可** | JMTEB v2 首位（76.38）だがライセンスで除外 |
| AMBER-large (Retrieva) | 2025-03-07 | 315M | 768、**512文脈** | Apache 2.0 | 可 | 旧 JMTEB TaskType平均 72.52 — ruri-large 以下 |

API専用（ローカル不可、参考）: **Gemini Embedding 2**（preview 2026-03-10、GA 2026-04-22。Gemini系初のネイティブマルチモーダル埋め込み、3072次元 MRL(3072/1536/768)、テキスト8192トークン、100以上の言語。**発表に公開ベンチマーク数値なし**）、**Cohere embed-v5.0-pro / -fast**（128K文脈、256–2048次元、マルチモーダル。ドキュメントページに公開日・ベンチマーク数値なし）。

**見つからなかった / 未確認**: Voyage-4 の一次ページでのベンチマーク詳細、Seed1.x-Embedding、inf-retriever、stella の2026年更新、Snowflake Arctic Embed の 2.0 以降、granite-embedding-r2 の数値。

**24GB RTX 3090 Ti での実務的な読み**: Qwen3-Embedding-4B（fp16 約8GB）と Nemotron-3-Embed-1B は、Qwen3-30B-A3B-AWQ（約17〜18GB）と同居させるには慎重な管理が必要。**8B級の埋め込み（fp16 で16GB）は実質的に同居不可**。ruri-v3-310m は315Mで約0.6GB、このリストで VRAM 的に事実上無料なのはこれだけ。

#### B-5. 指示追従型リトリーバ / タスク指示つき埋め込み

**結論: プレフィックス（モデルが学習時に使ったもの）は必須。手書きのタスク指示による追加の利得は、閉じた単一ドメインでは実証されていない。**

- **各モデルが要求する形式**: ruri-v3 は日本語プレフィックス `""`（素の意味）/ `"トピック: "`（分類・クラスタリング）/ **`"検索クエリ: "`（クエリ）/ `"検索文書: "`（文書）**。EmbeddingGemma は `task: search result | query: {content}` と `title: {title|'none'} | text: {content}`。Qwen3-Embedding は `{Instruction} {Query}<|endoftext|>`、Qwen3-Reranker は yes/no チャットテンプレートに明示的な `<Instruct>:` スロット（arXiv:2506.05176 v3、2025-06）。Nemotron-3-Embed は `query:` / `passage:`。
- **最強の肯定的シグナル（間接的）**: 上記 EmbeddingGemma の JMTEB 乖離（アドホック 58.10 対「綿密に文書化された」プレフィックス設定で 70.59）。モデル自身が学習したプレフィックスを正しく与えることには大きな価値がある。逆に、プレフィックスを落としたり食い違わせたりすると**沈黙のまま大幅に劣化する**。
- **Qwen3-Embedding の ablation（2025-06）は学習レシピの話であり、推論時指示の話ではない**（合成データのみ 58.49 MMTEB → 合成なし 61.21 → モデルマージなし 62.56 → 最終 64.33、0.6B）。**「推論時に指示を付けた場合と付けない場合」の公開 ablation は見つからなかった。**
- **FollowIR の結果は指示追従能力の弱さを露呈させる**: Qwen3-Reranker-0.6B **5.41**、4B **14.84**、8B **8.05** — サイズに対して非単調で、絶対値もほぼゼロに近い。指示追従は、指示を売りにしているモデルにおいても**未解決**。
- **Beyond Content Relevance: Evaluating Instruction Following in Retrieval Models**（Zhou et al.、arXiv:2410.23841、2024-10 / 改訂 2025-03）: InfoSearch（Audience, Keyword, Format, Language, Length, Source の6属性）と SICR / WISE 指標を導入。結論「指示対応検索データセットでのファインチューニングとモデル規模の拡大は性能を向上させるが、**ほとんどのモデルは依然として指示遵守に達していない**」。手法ファミリの順序は listwise 再ランカー > pointwise 再ランカー > 密 bi-encoder。
- **2026年の証拠**: Velev & Spitz（2026-09）は33の既製検索器のうち **GritLM が指示追従データセットで最良**と報告 — 指示の*文面*より指示対応の*アーキテクチャ*が依然として重要。
- **One prompt is not enough**（arXiv:2605.22544、**2026-05**、§D-4）: 6モデル × 11データセットで「敵対的なプロンプト選択の下ではどのモデルでも1位に押し上げられる」。

→ **本プロジェクトへの指針**: ruri-v3 の `検索クエリ: ` / `検索文書: ` が**インデックス時とクエリ時の両方で実際に適用されているかを検証する**こと。これは最も安価で、最も見落としやすい点。手書きのタスク指示に期待してはならない。

#### B-6. Matryoshka 表現学習の実用状況

**2026年には既定装備になり、差別化要因ではなくなった。** MRL 搭載を確認したモデル: EmbeddingGemma（768→512/256/128）、Qwen3-Embedding（32–4096 ユーザ指定）、jina-embeddings-v5-text（small 32–1024、nano 32–768）、bekko-embedding-v1（384→256/128/64）、KaLM-Embedding-Gemma3-12B（3840→2048/…/64）、Nemotron-3-Embed（先頭から切り出し＋L2 再正規化）、Cohere embed-v4/v5（256〜2048）、Gemini Embedding 2（3072/1536/768）、OpenAI text-embedding-3（`dimensions` パラメータ）。**ruri-v3 は MRL を謳っていない** — 本プロジェクトに関係する点。

定量的な効率数値は HAKARI-Bench（2026-06）の量子化結果（§A-0）が最も有用。MRL の次元カバレッジは 768d(3モデル) / 512d(8) / 256d(11) / 128d(9) / 64d(7) / 32d(5) で、128次元以下を実際にサポートするモデルの裾はまだ薄い。

研究フロンティア（MRL は採用されただけでなく「修理」されつつある）:

- **SMEC**（Zhang, Chen, Liu, Zheng、arXiv:2510.12474、**2025-10-14**）: MRL の核心的欠陥を **MRL学習時の勾配分散**と**次元剪定時の情報劣化**と同定し、Sequential MRL + Adaptive Dimension Selection + Selectable Cross-batch Memory を提案。**BEIR の256次元 LLM2Vec 埋め込みで Matryoshka-Adaptor に +1.1、Search-Adaptor に +2.7**。
- NLP2026 P1-4（DTEN）「Matryoshka表現学習を考慮した埋め込みモデル蒸留」。

→ **1419チャンクでは MRL / 量子化は何も買わない**（768次元 fp32 でインデックスは約1MB）。本節は背景情報であり、本プロジェクトのアクションアイテムではない。

#### B-7. 再ランカーの最新 — **ここに最大の改善余地がある**

##### 日本語再ランカー: ruri-v3-reranker-310m が明確に優位、かつ Apache 2.0

hotchpotch の japanese-reranker-v2 モデルカードの比較表（JQaRA nDCG@10、JaCWIR MAP@10、MIRACL、JSQuAD。高いほど良い）。v2系の基盤は `cl-nagoya/ruri-v3-pt-130m` ← `sbintuitions/modernbert-ja-130m`、MIT。
URL: https://huggingface.co/hotchpotch/japanese-reranker-base-v2

| モデル | avg | **JQaRA** | JaCWIR | MIRACL | JSQuAD |
|---|---|---|---|---|---|
| **cl-nagoya/ruri-v3-reranker-310m** | **0.9171** | **0.8688** | 0.9506 | **0.8670** | 0.9820 |
| japanese-reranker-base-v2（2025-06-23） | 0.8930 | 0.7845 | **0.9603** | 0.8425 | **0.9845** |
| japanese-reranker-small-v2（2025-06-18） | 0.8856 | 0.7633 | 0.9586 | 0.8385 | 0.9821 |
| japanese-reranker-xsmall-v2（2025-05-07） | 0.8699 | 0.7403 | 0.9409 | 0.8206 | 0.9776 |
| japanese-reranker-cross-encoder-large-v1 | 0.8661 | 0.7099 | 0.9364 | 0.8406 | 0.9773 |
| japanese-bge-reranker-v2-m3-v1 | 0.8584 | 0.6918 | 0.9372 | 0.8423 | 0.9624 |
| **BAAI/bge-reranker-v2-m3（現構成）** | 0.8512 | **0.6730** | 0.9343 | 0.8374 | 0.9599 |
| japanese-reranker-tiny-v2（2025-05-07） | 0.8138 | 0.6455 | 0.9287 | 0.7201 | 0.9608 |

**本プロジェクトにとっての見出し: bge-reranker-v2-m3 → ruri-v3-reranker-310m への交換は JQaRA nDCG@10 で +0.1958（0.6730 → 0.8688、相対 +29%）、しかもパラメータは半減（568M → 315M）。**
ruri 側のカード（**2025-04-06 作成、Apache 2.0**、基盤 `cl-nagoya/ruri-v3-pt-310m` / ModernBERT-Ja、315M 総 / 236M 非埋め込み）も自前のハーネスで同じ比較を報告: JQaRA 86.9 対 67.3、JaCWIR MAP@10 95.4 対 93.4、MIRACL Recall@30 97.3 対 94.9。
URL: https://huggingface.co/cl-nagoya/ruri-v3-reranker-310m

スループット: japanese-reranker-base-v2 は RTX 5090 で15万ペアを **32.5秒**。v2系は CPU / Apple silicon での実用性を明示的に狙っている。

**独立した追認（ELYZA、2026-03-03）**: **JQaRA（1,667問 × 候補100件）** と自社の多ホップFAQセットで、最上位モデルが **nDCG@10 = 0.869**（= ruri-v3-reranker-310m）、**Qwen3-Reranker-8B は 0.700**。jina-reranker-v3 および LLM再ランカー（GPT-4.1 / GPT-5.1 / Claude 4.5）も比較。レイテンシは小型 cross-encoder が T4 で約1秒、LLM-API 再ランクが1.2〜3秒。結論は「高トラフィックには cross-encoder、低・不確実な量にのみ LLM API」。Cohere は未評価。
URL: https://zenn.dev/elyza/articles/2642fd1b964fd2

**2025-10 の新顔（日英バイリンガル、MIT）: hotchpotch/open-provence-reranker-v1** — 再ランクと**無関係な文の剪定を1パスで同時に行う**。基盤 `sbintuitions/modernbert-ja-130m`、サイズ xsmall 30M / base 130M / large 310M。**MLDR 日本語で「has answer」が 77.71%（剪定なし）→ 83.13%（base、閾値0.05）に上昇し、正例パッセージを 80.98% 圧縮**。large は 87.89% 圧縮で has-answer 79.52%。日本語 mean F2（閾値0.10）は xsmall 0.727 / base 0.768 / large 0.783、推論 0.32 / 1.06 / 1.69 秒。**LLM の文脈予算が厳しい場合に直接有用。**
URL: https://huggingface.co/hotchpotch/open-provence-reranker-v1

##### 多言語・英語の再ランカー

**Qwen3-Reranker**（2025-06-05、Apache 2.0、0.6B/4B/8B、32K文脈）:

| モデル | パラメータ | MTEB-R | CMTEB-R | MMTEB-R | MLDR | MTEB-Code | FollowIR |
|---|---|---|---|---|---|---|---|
| Qwen3-Reranker-0.6B | 0.6B | 65.80 | 71.31 | 66.36 | 67.28 | 73.42 | 5.41 |
| Qwen3-Reranker-4B | 4B | **69.76** | 75.94 | 72.74 | 69.97 | 81.20 | **14.84** |
| Qwen3-Reranker-8B | 8B | 69.02 | **77.45** | **72.94** | **70.19** | **81.22** | 8.05 |

**jina-reranker-v3**（2025-10-01/03、0.6B、131,072文脈、"last but not late interaction" の listwise）:

| モデル | サイズ | BEIR | **MIRACL** | MKQA | CoIR |
|---|---|---|---|---|---|
| jina-reranker-v3 | 0.6B | **61.94** | 66.83 | 67.92 | 70.64 |
| jina-reranker-v2 | 0.3B | 57.06 | 63.65 | 67.90 | 56.14 |
| jina-reranker-m0 | 2.4B | 58.95 | 66.75 | 68.19 | 63.55 |
| **bge-reranker-v2-m3** | 0.6B | 56.51 | **69.32** | 67.88 | 36.28 |
| mxbai-rerank-base-v2 | 0.5B | 58.40 | 55.32 | 64.24 | 65.71 |
| mxbai-rerank-large-v2 | 1.5B | 61.44 | 57.94 | 67.06 | 70.87 |
| Qwen3-Reranker-0.6B | 0.6B | 56.28 | 57.70 | 65.34 | 65.18 |
| Qwen3-Reranker-4B | 4.0B | 61.16 | 67.52 | 67.52 | 73.91 |

**印字する価値のある逆転**: **MIRACL（日本語を含む18言語）では、2024年製の bge-reranker-v2-m3 が Jina 自身の表の中で最高スコア（69.32）**であり、jina-reranker-v3（66.83）や Qwen3-Reranker-4B（67.52）を上回る。bge-reranker-v2-m3 が崩れるのは CoIR（コード、36.28）だけ。**多言語の非コード検索において bge-reranker-v2-m3 は陳腐化していない。** jina-reranker-v3 のライセンスは開いたページに記載がなく**未確認**（jina-embeddings-v5 が CC BY-NC なので、Jina のウェイトはライセンス確認が必要と想定すべき）。

**Querit-Reranker**（Zhong et al.、arXiv:2606.19037、**2026-06-17 / 改訂 2026-09-05**）: コンパクト多言語再ランカーのラベル不要な分布適応。Qwen3-Embedding-0.6B を第一段とすると、A0.4B（0.4B 活性 MoE）が平均 nDCG@10 を **BEIR 54.11 → 59.28**、**MIRACL 59.87 → 67.70** に引き上げる。4B版は MTEB Multilingual v2 Reranking で評価全モデル中 SOTA と主張。**日本語の内訳は示されていない。**

**Cohere（API専用）**: 現行は rerank-v4.0-pro / rerank-v4.0-fast / rerank-v3.5（4096文脈）等。**ドキュメントページに公開日もベンチマーク数値もない。** Rerank 4 pro/fast を 2025-12-11 とする二次情報があるが未確認。

##### LLM-as-reranker — 2026年の数値（本プロジェクトでは非現実的）

**NLP2026 P2-17**、沖本祐典・中野佑哉・官上大輔（LINEヤフー）。**条件: TREC-DL2019 passage ranking（英語、日本語ではない）、クエリあたり BM25 top-100、NVIDIA A100 40/80GB、greedy デコード、出力8192トークン上限、3回平均。sliding window は w=20, s=10。** Table 1（nDCG@10 / クエリあたり秒）:

| モデル | listwise sliding window | listwise full ranking | multi-passage pointwise |
|---|---|---|---|
| Mistral-7B-Instruct-v0.3 | 61.30 / 262.83 | 34.07 / 217.34 | **39.44 / 76.01** |
| Qwen2.5-7B-Instruct | 62.08 / 60.79 | 46.36 / 66.68 | **56.89 / 55.68** |
| Qwen2.5-14B-Instruct | 67.18 / 89.22 | 44.36 / 110.41 | **64.15 / 86.95** |
| Qwen2.5-32B-Instruct | 71.38 / 108.45 | 49.66 / 171.66 | **65.64 / 167.04** |
| Ministral-8B-Instruct-2512-BF16 | 66.20 / 88.43 | **60.78 / 78.14** | 52.76 / 78.12 |
| **Qwen3-8B** | 67.20 / **91.22** | 51.24 / 341.77 | 56.53 / 67.73 |
| gpt-4o-mini | 70.00 / 19.62 | 67.38 / 11.00 | 67.75 / 12.96 |
| gpt-4o | **75.00** / 22.92 | 72.88 / 8.57 | 70.37 / 10.54 |
| gemini-2.5-flash | 73.40 / 8.87 | 70.14 / 3.08 | 66.47 / 3.63 |
| gpt-5.1-2025-11-13 | 73.64 / 18.74 | 70.72 / 6.77 | 72.24 / 7.01 |
| gemini-3-flash-preview | 74.97 / 28.77 | 74.89 / 5.49 | 71.67 / 6.28 |

**結論**: 小規模オープンウェイトモデルでは **multi-passage pointwise が listwise full ranking を有効性・効率性の両方で上回る**（full ranking は ID の反復ループや形式逸脱で劣化する）。大規模商用モデルでは listwise full ranking が pointwise より効率的で、競争力も保つ。listwise full ranking は常に高速だが listwise sliding-window より精度が低い。これは Liu らの以前の full-ranking 効率性の主張と矛盾し、著者は出力長上限の違いに帰している。

→ **24GB ローカルへの実務的含意**: ローカルの Qwen3-8B listwise 再ランカーは nDCG@10 = 67.20 を **クエリあたり91秒**で達成する。315M の cross-encoder に比べてレイテンシが3桁悪く、しかも日本語データでは日本語専用 cross-encoder に負ける。**LLM-as-reranker は本プロジェクトの制約では採用不可。**

---

### C. チャンク戦略の最新

> **先に注意喚起（創作の罠）**: 2026年のSEOブログ群（premai.io, futureagi.com, firecrawl.dev 等）が「Vectara 2026年2月のベンチマーク、学術論文50本、固定512字 69% vs semantic 54%、semanticの断片は平均43トークン、min_chunk_size=150 で解決」という数値を流布している。**実際の Vectara 記事（https://www.vectara.com/blog/is-semantic-chunking-worth-the-computational-cost ）を開いて確認したところ、公開は 2024-11-19 であり、BEIR + RAGBench で各データセット100クエリ、`dunzhang/stella_en_1.5B_v5` を使い、F1@5 をグラフでのみ報告しており、上記の数値はいずれも存在しない。引用してはならない。** 同様に「Anthropic の contextualization はインデックスが約120倍遅い」という数値も一次情報が見つからず、**引用禁止**。

#### C-1. Late chunking — 「モデル依存で、破滅的に失敗しうる」

原典: Günther, Mohr, Williams, Wang, Xiao, "Late Chunking: Contextual Chunk Embeddings Using Long-Context Embedding Models", arXiv:2409.04701（v1 **2024-09**、v3 2025-07）。Jina 自身の刊行物リストでは **SIGIR 2025** 論文として扱われている。つまり査読は通ったが、**2024年の仕事であり「2026年の最新」ではない**。

**独立した直接比較として見つかった唯一のもの**: Merola & Singh, "Reconstructing Context: Evaluating Advanced Chunking Strategies for Retrieval-Augmented Generation", arXiv:2504.19754、**2025-04**、2nd Workshop on Knowledge-Enhanced IR @ **ECIR 2025**（Springer LNCS）。NFCorpus:

| モデル | チャンク方式 | nDCG@5 | nDCG@10 |
|---|---|---|---|
| Stella-V5 | early fixed-512 | **0.443** | **0.414** |
| Stella-V5 | late fixed-512 | 0.445 | 0.410 |
| Jina-V3 | early fixed-512 | 0.374 | 0.346 |
| Jina-V3 | late fixed-512 | **0.380** | **0.354** |
| Jina-V2 | early fixed-512 | 0.261 | 0.237 |
| Jina-V2 | late fixed-512 | **0.280** | **0.255** |
| **BGE-M3** | early fixed-512 | **0.246** | **0.225** |
| **BGE-M3** | **late fixed-512** | **0.070** | **0.067** |

MS MARCO（Stella-V5、fixed-512）では **early nDCG@5 0.630 対 late 0.503** で **12.7ポイントの悪化**。

**ローカル日本語環境にとって決定的な2点**:

1. **late chunking はモデル依存であり、破滅的に失敗しうる。BGE-M3 では検索を壊した（nDCG@5 0.246 → 0.070、相対約71%低下）。** BGE-M3 は日本語・多言語ローカル検索スタックの大半の基盤である。late chunking は、それ向けに明示的に学習・検証された埋め込み（Jina v2/v3、一部データの Stella）でのみ安全。
2. 効く場合でも利得は小さい（**+0.006〜+0.019 nDCG@5**、相対1.6〜7%）、かつ **contextual retrieval に負ける**（§C-2）。

著者の結論は「late chunking は埋め込みモデルの自然な能力を活用してより計算効率の良い解を提供する」一方 contextual retrieval は「意味的整合性をより効果的に保つがより多くの計算資源を要する」で、どちらも「決定的な解ではない」。

2026年の拡張（テキスト結果の追試ではない）:
- **Visual Late Chunking / ColChunk**（Yan et al.、arXiv:2604.10167、**2026-04**）: 原理を視覚文書検索に転用。パッチ埋め込みの階層クラスタリング＋2D位置事前分布で、24の視覚文書検索データセット平均で**ストレージ90%超削減かつ nDCG@5 平均+9ポイント**（単一ベクトルベースライン比）。原理の一般化は確認できるが、テキストについては何も言っていない。
- **Graph-Aware Late Chunking (GraLC-RAG)**（Mortezaagha & Rahgozar、arXiv:2603.22633、**2026-03**）: PubMed Central 2,359論文、2,033のセクション横断質問。やや否定的な所見として、**素の内容類似度検索が MRR 最高（0.517）だが「常に単一セクションからしか取ってこない」**一方、構造認識版は最大**15.6倍**のセクション数から取得する。順位指標と証拠網羅性が逆方向を向く。
- **2025〜2026年に、元の late chunking の BEIR 表を独立に追試または反証したものは見つからなかった。**

**late interaction と late chunking の違い**: 両者は直交概念で、2026年の文献はコスト階層の違いとして扱う（late chunking ≈ 文書あたり O(T/C) ベクトル、ColBERT 型 late interaction ≈ O(T)）。最良の一次情報は **Multi-Prefix Embedding (MPE)**（Yu, Ma, Zhuang, Xu, Gao, Zhang, Lin、arXiv:2606.23642、**2026-06**）。Qwen3-Embedding-0.6B 骨格、MLDR-en の8,192トークン入力、nDCG@10:

| 手法 | MLDR-en nDCG@10 |
|---|---|
| 単一ベクトル | 0.548 |
| MaxP（独立チャンク） | 0.758 |
| **MPE Fixed-64** | **0.783** |
| MPE-Rand[32,1024] | 0.760 |
| BGE-M3 multi-vector（ColBERT型） | 0.558 |

MPE は自らを両者の中間に位置づける（「文書あたり K=T/C ベクトルを保存……単一ベクトル O(N) とトークン単位 late interaction O(TN) の間、K≪T」）。**注意: MPE の主表に late chunking の行はない**（関連研究・限界の節にのみ登場）。したがって「MPE が late chunking を上回る」は**確立していない**。確立しているのは「1回の文脈つき forward pass でチャンクごとに抽出する方式が、単一ベクトルの pooling（+23.5pt）および ColBERT 型 multi-vector の BGE-M3（+22.5pt）をこのスケールで上回る」ことだけ。

→ **本プロジェクトへの判定**: late chunking は導入すべきでない。現構成の疎レイヤは bge-m3 由来であり、BGE-M3 は late chunking が破滅的に失敗する既知のモデルである。recall@5=0.95 の閉じたコーパスで期待利得はノイズ内（§E-5）、下振れリスクは大きい。

#### C-2. Contextual Retrieval（Anthropic, 2024-09）の現在

原典: https://www.anthropic.com/engineering/contextual-retrieval 、**2024-09**。数値と条件: contextual embeddings で **top-20チャンクの検索失敗率を35%削減**（5.7% → 3.7%）、contextual embeddings + contextual BM25 で **49%**、さらに再ランクを加えて **67%**。コストモデルは800トークンチャンク・8kトークン文書・50トークン指示・チャンクあたり約100トークンの生成文脈で、**文書100万トークンあたり $1.02** の一回限りコスト（プロンプトキャッシュ前提。737チャンクの例では入力トークンの61.83%がキャッシュから90%割引で供給され、約$9.20 → 約$2.85、69%削減）。

**学術版はあるか → 専用のものは見つからなかった。** Anthropic の 35%/49%/67% をプロトコルを揃えて追試した論文は存在しない。最も近い一次証拠:

- **Merola & Singh（ECIR 2025 workshop、2025-04、§C-1 と同一論文）**: 彼らの "ContextualRankFusion"（LLM文脈化チャンク + 密/BM25 ランク融合（重み 1 : 0.25）+ 再ランク）。NFCorpus の20%サブセット、Jina-V3、nDCG@5: **非文脈化 fixed + 従来検索 0.303 → 文脈化 fixed + 従来検索 0.312 → 文脈化 fixed + ランク融合 + 再ランク 0.317**。直接対決（Table 5、同サブセット、Jina-V3、固定窓）: **late chunking 0.309 対 contextual 0.317 nDCG@5**（@10 は 0.294 対 0.308）。contextual が勝つが **+0.008 nDCG@5** にすぎず、Anthropic の提示が示唆するより遥かに小さい。しかも**利得の大半はランク融合と再ランカーであって、プレフィックス自体ではない**。著者の明記: 「ワークフローに最終的な再ランクステップを加えることが、この潜在能力を活用するために決定的である」。
- 同論文のコスト証拠: NFCorpus 全体の埋め込みは固定長または semantic セグメンタで**約30分**、生成的セグメンタ（Simple-Qwen）はその**2倍**、Topic-Qwen は**4倍**。また LLM をインデックスのループに入れることの再現性問題を明示: 生成的コンポーネントは「チャンクについて常に同一の文言を生成するわけではなく、信頼性が下がる」。
- 2026年には contextual retrieval は**再検証されるのではなくベースラインとして引用される**立場になった。例: "Cross-Document Topic-Aligned Chunking for RAG"（CDTA、arXiv:2601.05265、**2026-01** 公表 / abs ページの投稿日は2025-11）。HotpotQA で **CDTA faithfulness 0.93 対 contextual retrieval 0.83 対 semantic chunking 0.78**（+12%、p<0.05）、UAE法務コーパスで CDTA faithfulness 0.94 / 引用正確性 0.93、k=3 で CDTA 0.91 に対し semantic 系は 0.68 に低下。**留保: 単著プレプリント、faithfulness は LLM 判定、比較対象は著者による contextual retrieval の再実装。**

**この問いに対する2026年で最も実行可能な結果は「LLM呼び出しゼロ」の代替案**である（§C-7）。見出しパンくず自体が contextual retrieval の実現形であり、生成要約の代わりに文書自身の構造を使う、という主張。

#### C-3. Semantic chunking — 2026年のコンセンサス

**2024-10 の知見は維持され、より固まった。コンセンサスは「semantic chunking は固定長を確実に上回らず、上回る場合も計算コストに見合わない」。**

- **Qu, Tu, Bao, "Is Semantic Chunking Worth the Computational Cost?"** — **Findings of NAACL 2025（2025-04）**として査読済（arXiv:2410.13070、2024-10）。文書検索・証拠検索・検索ベース回答生成の3タスク族。原文「semantic chunking に伴う計算コストは、一貫した性能向上によって正当化されない」。
  URL: https://aclanthology.org/2025.findings-naacl.114/
- **最強の2026年系統的研究**: Śmigielski ほか（ヴロツワフ工科大）, "Chunking Methods on Retrieval-Augmented Generation — Effectiveness Evaluation Against Computational Cost and Limitations", arXiv:2606.00881、**2026-05-30 投稿**。9つのチャンカー（Fixed-size, Recursive Semantic, Sequential HAC, TextTiling, Max-min, GraphSeg, LumberChunker, DenseX ほか）× 9データセット（GutenQA, LiteraryQA, NovelQA, Qasper, TriviaQA, SQuAD, PoQuAD, Natural Questions）、検索に **bge-m3**、再ランクに **bge-reranker-v2-m3**、生成・評価に GPT-OSS-20B。**本プロジェクトとほぼ同じ検索・再ランク構成での評価である点に価値がある。** 知見: semantic chunking は固定長を**一貫して上回らなかった**。「単純な手法が依然として非常に競争力がある」一方、高度な手法の利得は「わずか」。LumberChunker と semantic 系は「実質的に高い計算オーバーヘッド」を持ち正当化されない。そして最も引用に値する一文として、**普遍的に最適なチャンクサイズは存在しない**: 「**チャンクの品質と構造的整合性が、チャンクの量よりも重要である**」。
  URL: https://arxiv.org/abs/2606.00881
- **異論・ニュアンス**: Shaukat, Adnan, Kuhn, "A Systematic Investigation of Document Chunking Strategies and Embedding Sensitivity", arXiv:2603.06976、**2026-03**。**36の分割手法** × 5埋め込みモデル × 6ドメイン。最良は **Paragraph Group Chunking: 平均 nDCG@5 ≈ 0.459、P@1 ≈ 24%、Hit@5 ≈ 59%**。対する**素の固定長文字チャンクは nDCG@5 < 0.244、P@1 ≈ 2〜3%**。非常に大きな差だが、これが告発しているのは**文中で切る素の文字分割**であり、**構造で切った後の固定長パッキングではない**。「より大きな埋め込みモデルは絶対スコアを上げるが、最適でない分割に対する感度は残る」— チャンク戦略とモデル規模は**相補的で、代替ではない**。
- **Chroma Technical Report, "Evaluating Chunking Strategies for Retrieval", 2024-07** は、検索された**トークン**に対する recall / precision / PrecisionΩ / IoU という評価方法論の標準として依然有効。戦略間で「recall で最大9%」の開きを報告。**方法論の先例として引用し、現在の結果としては引用しない。** （流布している個別チャンカーの数値は検索スニペットレベルでしか確認できず、印字前に検証が必要。）

**本プロジェクトへの統合**: 2026年のコンセンサスは「固定長 vs semantic」という軸が**そもそも間違った軸**だということ。効くのは**構造的分割（見出し・段落を尊重する）＋サイズ制御**であり、埋め込み類似度ベースの "semantic" 分割はコストだけ増やして確実な利益を生まない。**現構成（`###` で分割 → 約800字にパッキング）は、この区別の勝っている側にすでに立っている。**

#### C-4. Parent-document / small-to-big、auto-merging、RAPTOR

**階層チャンク + auto-merge は妥当性が確認されたが、証拠が密なベンチマークでしか測定できない。**

**HiChunk**（Lu, Chen, Qiao, Sun、arXiv:2509.11552、**2025-09**、v2 2025-10）: ファインチューニングした Qwen3-4B が多階層の文書木を作り、**Auto-Merge** 検索が兄弟リーフを統合する。彼らは **HiCBench**（手作業の多階層チャンク注釈＋証拠密なQA）も公開した。理由は、既存のRAGベンチマークが**証拠の疎さ（evidence sparsity）**に苦しみ、そのためチャンカーを識別できないから。数値（Qwen3-32B リーダー、4,096トークンの検索予算。FC200 = 固定200トークン）:

| HiCBench タスク | 指標 | FC200 | HC200+AM |
|---|---|---|---|
| T1 単一チャンク証拠密 | Evidence Recall | 74.06 | **81.03** |
| T1 | Fact-Cov | 63.20 | **68.12** |
| T1 | ROUGE | 35.70 | **37.29** |
| T2 複数チャンク証拠密 | Evidence Recall | 72.95 | **80.65** |
| T2 | Fact-Cov | 60.87 | **66.36** |

**決定的に重要なのは: GutenQA と OHRBench では「証拠の疎さにより手法間の差はほとんど見られなかった」**という報告。インデックスコスト（OHRBench、平均26,808語/文書）は文書あたり **semantic 3.09秒、HiChunk 14.58秒、LumberChunker 37.39秒**。
→ **要点: 階層＋auto-merge は、質問が密な複数スパンの証拠を要求するときにのみ約7ポイントの evidence recall を買う。証拠の疎いQAセット（手書き44問セットはまさにこれに近い）では測定不能である。**

**RAPTOR 型の要約木 — いま攻撃されているのは「要約」の部分**:
**NavTree**（Jayraj, Goyal, Goyal, "Tree Navigation Without LLM Summaries: A Matched-Cost Study of Hierarchical Retrieval for Long-Document QA", arXiv:2610.06902、**2026-09-30 投稿**＝本サーベイ中で最も新しい）。チャンク上の決定的な平衡セグメント木で、**インデックス時の LLM 呼び出しはゼロ**、ルートから語彙＋密のハイブリッド frontier walk を行い、リーフチャンクのみを返す。データセット: NarrativeQA, QASPER, QuALITY, HotpotQA, 2WikiMultiHopQA, MuSiQue。ベースラインに BM25、フラット密、および**公開された抽象型 RAPTOR をリーダーを揃えて再現したもの**。知見（可能な限り原文）: 「長文書QAにおける要約木の主な利益は、生成された要約の内容ではなく**ナビゲーション**から来ている可能性がある」。NavTree は「評価したグリッド内で最強のコスト一致階層検索器であり、最強のフラットベースラインと同等」。長文書多ホップQAでは「クラス対クラスで BM25 を有意に上回る唯一の階層手法」。そして**リーダーを揃えた抽象型RAPTOR再現は、強いクラスタ要約を与えても、すべての複数チャンク予算で NavTree に負ける — しかも NavTree のインデックスコストはゼロ**。
→ **RAPTOR 自体（Sarthi et al.、ICLR 2024）は、2026-09時点でその中心機構（LLMクラスタ要約）がコスト一致の正当化を失った2024年の仕事**である。

**文書優先 / 2段階検索には明示的な否定的結果がある**: §C-7 の title-chain 論文 §5.4 が、まさに「文書ベクトル = 構成チャンクの平均 → 文書を検索 → ヒット内で再検索」を試し、**設計上の行き止まり**と報告している: 「文書レベルの平均ベクトルはチャンクレベルの詳細を捨てる。文書で事前フィルタすると、正しいチャンクを含む文書を取り逃がす」。（著者自身が、測定比較ではなく機構分析であると明記している。）

#### C-5. 「チャンクしない」方向

**2026年の答えは「チャンクをやめろ」ではなく「チャンクを独立に符号化するのをやめろ」。**

1. **文脈つき単一パス、文書あたり複数ベクトル（生きている方向）**: MPE（arXiv:2606.23642、**2026-06**、数値は §C-1）。文書を EOS トークンで区切ったチャンクに分け、**全体を1回の causal forward pass で符号化**し、各プレフィックス境界で埋め込みを抽出、チャンク単位 MaxSim でマッチし、**文書レベルの関連ラベルのみで学習**、かつ出典帰属のためチャンク同一性を保持する。2026-06時点で最も信頼できる「両者の良いところ取り」の立場。
2. **チャンク証拠集約**: "Lost in a Single Vector: Improving Long-Document Retrieval with Chunk Evidence Aggregation"（arXiv:2606.18781、2026-06）。**ページ未読のため具体値は引用しない。**
3. **チャンクフリー埋め込み（2025年以前が起源）**: BGE Landmark Embedding（arXiv:2402.11573、**2024-02**）。アイデアの起源としてのみ引用。競争力を確立した2026年の後続は見つからなかった。

**2026年の埋め込みモデルの最大系列長（確認済）**:
- **jina-embeddings-v5-text**（arXiv:2602.15547、**2026-02**、v2 2026-04-28）: **small = 32Kトークン**（596M base + 4×20.2M LoRA ≈ 677M）、**nano = 8Kトークン**（≈239M）。Qwen3-0.6B-Base 骨格、MRL 1024→32次元。**論文は late chunking を論じておらず、チャンクに関する推奨も与えていない。**
- **Qwen3-Embedding（0.6B / 4B / 8B）: 32,768トークン文脈**。

→ **2026年、オープンなテキスト埋め込みの実用的上限は32Kトークンがコモディティ水準。本プロジェクトのコーパス（約104万字 / 14編 ≈ 1編あたり約7.4万字）では、32Kトークンは日本語で概ね2〜2.5万字相当であり、文書まるごとの埋め込みは依然として届かない。文書レベル検索は階層なしでは不可能で、セクション単位が自然な単位である。** 現構成の `###` 単位はこの結論と整合する。

#### C-6. 2026年の推奨チャンクサイズの議論

- **普遍的な最適値は存在しない — これが公表されたコンセンサスになった。** arXiv:2606.00881（2026-05）が明言（「チャンクの品質と構造的整合性がチャンクの量より重要」）、arXiv:2603.06976（2026-03）は最適値がドメイン**と**埋め込みモデルによって動くことを示す。
- **Bhat, Rudat, Spiekermann, Flores-Herr, "Rethinking Chunk Size For Long-Document Retrieval: A Multi-Dataset Analysis", arXiv:2505.21700、2025-05**: **64〜128トークン**対 **512〜1024トークン**を Stella と Snowflake で検証。小さいチャンクは「簡潔で事実ベースの回答」を要するデータセットで勝ち、大きいチャンクは「より広い文脈理解」が必要な場合に勝つ。モデル固有性: **Stella は大きいチャンクで有利（長距離検索）、Snowflake は小さいチャンクで優れる（エンティティベースのマッチ）**。単一のサイズを処方することを拒否している。
- **HiChunk（2025-09）** はベースライン単位に **200トークン**固定、検索予算4,096トークン。**MPE（2026-06）** は MLDR-en で **fixed-64トークン**のプレフィックス間隔が最良（0.783）— 従来の常識より*小さい*。文脈幅ではなく単一 forward pass が文脈を保つため。
- **固定サイズではなく適応選択**: de Moura Júnior, Lelong, Blangero, "Adaptive Chunking: Optimizing Chunking-Method Selection for RAG", arXiv:2603.25333、**2026-03**。5つの内在指標 — **References Completeness (RC), Intrachunk Cohesion (ICC), Document Contextual Coherence (DCC), Block Integrity (BI), Size Compliance (SC)** — で文書ごとにチャンカーを選択。法務・技術・社会科学の各ドメインで**回答正確性 62〜64% → 72%**、正答できた質問数 **49 → 65（+30%超）**。**この5つの内在指標は、ラベル無しで閉じたコーパスのチャンク品質QAとしてそのまま再利用できる。**

**日本語固有のチャンクサイズ（文字 vs トークン、CJKトークン化）: 学術文献では見つからなかった。** anlp.jp（NLP2026 プログラム）、arXiv、ACL Anthology を探索。NLP2026 にはトークン化の論文（B6-8、C8-3）はあるが、**日本語のチャンクサイズを検索精度に対して測定したものは1つもない**。日本語圏で流布している「3000字 + overlap 900 が最良」「1024トークン ≒ 680漢字」等はすべて商業ブログ由来で再現可能なプロトコルがない。**これは真の空白として報告する** — かつ、本プロジェクト自身のコーパスで安価に実施でき公表可能な実験でもある。
隣接する**確認済**の日本語データ点: **JQaRA は Wikipedia を1パッセージ最大400文字でチャンクしている**。つまり400字が日本語RAG検索の主要ベンチマークにおける事実上の単位であり、**現構成の約800字パッキングはベンチマーク粒度の約2倍**にあたる。

#### C-7. Markdown / 見出しの構造認識チャンク（2026年） — 現構成に最も直接関係する節

**これが本プロジェクトの設計にとって最も的を射た論文である。**

**Yang Yang, "Structure-Aware Semantic Chunking with Title-Chain Prefixes: A 1600-Query Evaluation and the Measurement Trap in Text-Transform Ablations", arXiv:2608.00824、2026-08-01。**
URL: https://arxiv.org/abs/2608.00824

パイプライン — **本質的に現構成の設計を形式化したもの**:

1. **`##` レベルの見出しで分割**。セクション境界は決して越えない。
2. **semantic merge**: セクション*内*で隣接段落を埋め込み、cosine ≥ **0.85** で統合（経験値、グリッドサーチなし）— 過剰断片化を修正する。
3. **title-chain prefix**: 各チャンクに `[doc > h1 > h2]` を前置。原文で「**contextual retrieval の LLM呼び出しゼロの実現形**: 文書自身の構造が LLM生成要約を置き換える」と位置づけられている。
4. `text-embedding-v4`（1024次元、**モデル横断の一般性は明示的に未検証**）で埋め込み、FAISS IndexFlatIP、LLM再ランクで top-20 → top-5。

本番 Markdown ナレッジベース上の結果、1,600の層化クエリ（完全一致 n=480、言い換え n=480、含意意図 n=320、ディストラクタ n=320。約50%が回答可能）:

- **MRR@5 0.374 → 0.463（+23.8%）** 全体。**回答可能サブセット（n=563）で 0.828 → 0.925（+11.7%）**。
- 注釈は二重LLM注釈者（DeepSeek-Pro 保守的 + DeepSeek-Flash 寛容）、0〜3点、ヒット = 2点以上、**Cohen's κ 0.45**（16,000スコアペアに対する非重み付き）。
- 打ち負かしたベースラインは「blind-split」（閾値／固定文字分割）で、そのコーパスでは**272個のゴミチャンク**（セクション境界をまたいで内容が接着したもの）と **31%の重複**を生んでいた。

**注釈に依存しない ablation（信頼できる部分）** — 4,027個のユニークチャンクをプレフィックス**なし**で再埋め込みし、同じクエリで評価:

| 指標 | 値 |
|---|---|
| top-1 が変化 | **86.9%**（1390/1600） |
| top-5 の平均重複 | 2.11/5（**42.2%**） |
| top-5 が完全に別物 | 22.9%（367/1600） |
| top-5 が完全に同一 | **8%**（128/1600） |
| 言い換えクエリの変化率 | **63.1%**（4層中で最高） |

対応つき中間集計（880ペアクエリ）: **プレフィックス有 MRR 0.572 対 無 0.530（−0.042）**。プレフィックス重み減衰 λ·prefix_vec + (1−λ)·body_vec では **λ=1.0 が最良（0.5135）**、λ=0.5（0.3262）、λ=0.0（0.3544）— **プレフィックスを軽くするとどこでも悪化する**。

**「測定の罠」 — 方法論上もっとも重要な知見で、§E にも属する。** 彼らの最もきれいな意図的 ablation（同一チャンクプール、プレフィックス有/無、同一の注釈プロンプト）は**測定装置そのものを壊した**: 二重注釈者の **Cohen's κ が 0.45（プレフィックス有）から 0.04（プレフィックス無）に崩壊**した — 同じプロンプト、同じ注釈者、同じクエリで。クエリ単位の検査で確認された根本原因は、注釈者が関連性について合意するために title-chain の文脈を*必要とする*こと。剥がすと「2人の注釈者はチャンクがクエリに答えているかを一貫して判定できない」ため、「両腕の間の MRR 差は検索品質ではなく注釈の不安定性のアーティファクトになる」。処方: **テキスト変換の ablation（プレフィックス有無、チャンク方式の変更）は、絶対判定を不変なもの — 人間の正解ラベルまたは固定の解答キー — に固定しなければならない**。さもなければ「テキスト変換に関するあらゆる ablation は疑わしい」。

**誠実性に関する留保**: これは**単著・非査読のプレプリントで、自身の初期ドラフトの数値を明示的に撤回している**（§3.3: 報告されていた同一プール ablation の MRR 0.4485 → 0.3367 は「実際の実行成果物から再現できなかった……裏付けのないものとして扱う」）。5つの後続のうち3つを「未評価 — 実行成果物なし」と自ら表示している。**検索層の表と κ 崩壊の知見（いずれも注釈非依存または自己申告）は引用でき、MRR@5 の見出し数値は単一コーパス・単一埋め込みとして扱い、そう明記すべきである。**

その他の2026年の構造認識研究:
- **MultiDocFusion**（Shin, Park, Park, Seo, Lim、arXiv:2604.12352、**2026-04**、abs ページは **EMNLP 2025** 掲載と記載）: 視覚領域検出 → OCR → **LLM による文書セクション階層の解析** → DFS による階層チャンク化。「産業ベンチマーク横断で」**検索精度 +8〜15%**、**ANLS QA +2〜3%**。長い産業PDF向けで、Markdown 生まれのコーパス向けではない。
- Structure-Aware Chunking for Tabular Data in RAG（arXiv:2605.00318、2026-05）、W-RAC（arXiv:2604.04936、2026-04）、D-RAC（arXiv:2609.24220、2026-09）。**いずれも検索レベルのみで未読。数値は引用しない。**
- **日本語の構造証拠（確認済だがデータセットは弱い）**: 池松潤「RAG 時代の言語資源設計原理ー構造化テキストによる『参照可能性』の実証」、**言語処理学会第32回年次大会（NLP2026）、2026-03、Q5-8**。日本語言語資源の評価軸を分類精度から**参照可能性**へ移すべきと主張。321項目の辞書で、構造クエリは**構造化メタデータのみの表現で Recall@10 59.0%、本文のみで 5.3% — 11.1倍の差、p<0.001**。**留保: PDF に「査読なし」のバナー、コーパスは321項目と特異、比較はメタデータのみ対散文のみ（パンくず前置あり対なしではない）。** 「機械参照には構造が散文に勝つ」という方向性の日本語データ点として使い、測定されたチャンク結果としては使わない。
  URL: https://www.anlp.jp/proceedings/annual_meeting/2026/pdf_dir/Q5-8.pdf

---

### D. 「語彙検索は古いのか」への直接的な回答

**結論: 2026年の文献に「ハイブリッド検索の有効性を否定した」研究は見つからなかった。** 探したのは arXiv（2025-08〜2026-09）、ICLR/EMNLP 2026、SIGIR系、および企業研究ブログ。最も既存のハイブリッド既定値に挑戦した2026年の論文は Pi-Serini（2026-05）だが、その主張は「**密ベクトルの方が省略可能で BM25 だけで足りる**」という逆方向である。

#### D-1. 「語彙検索は依然として必要」とする2025〜2026年の証拠

| 出典 | 公開 | 条件 | 結果 |
|---|---|---|---|
| **LIMIT** / On the Theoretical Limitations of Embedding-Based Retrieval（arXiv:2508.21038、ICLR 2026） | 2025-08 | LIMIT（合成・敵対的、50k文書） | **BM25 recall@2 = 97.8** 対 密モデル 1.3〜33.7。GTE-ModernColBERT 83.5 |
| **From BM25 to Corrective RAG**（arXiv:2604.01733） | 2026-04 | 金融QA、23,088クエリ / 7,318文書（テキスト+表） | 「**BM25 が最先端の密検索を上回る**」。最良は ハイブリッド+再ランク（Recall@5 0.816 / MRR@3 0.605） |
| **Pi-Serini**（arXiv:2605.10848） | 2026-05 | BrowseComp-Plus、830クエリ/100,195文書 | BM25エージェントが正答率 **83.1%**、surfaced recall **94.7%** 対 密 79.2%。コスト 3.3〜10倍削減 |
| **Embedding Models Measure in Peculiar Ways**（Juri Opitz, Andrianos Michail、arXiv:2609.20821） | **2026-09** | 質量・距離・時間・体積の物理量の埋め込み表現 | 「**物理量は埋め込み空間で弱くしかモデル化されていない**」「埋め込み表現は表層的な文字列類似度に強く影響される」「類似度の再キャリブレーションでは整列は実質的に改善しない」 |
| **Benchmarking Patent Embeddings**（Amirhossein Yousefiramandi, Ciaran Cooney、arXiv:2605.24297） | 2026-05 | 22モデル（22M〜12B）、WIPO特許 + DAPFAM | 「**全モデルが in-domain と out-of-domain 性能の間に 55〜65% のギャップを持ち、これは BM25-密ハイブリッド融合では緩和できない**」 |
| **Balancing the Blend**（arXiv:2508.01405） | 2025-08 / v2 2025-11 | 4パラダイム × 11実データセット | 「最弱リンク」現象。融合は強い経路を揃えてこそ効く |
| **HAKARI-Bench**（arXiv:2606.22778） | 2026-06 | 551タスク / 43言語 / 55モデル | 再ランク実験の**標準候補集合が BM25+密のRRF融合 top-100**。ハイブリッドが前提条件として据えられている |

**Opitz & Michail（2026-09）は本プロジェクトにとって特に重い。** 観光案内コーパスは「標高2,236m」「所要3時間20分」「入館料420円」「国道345号」「毎時30分発」のような物理量・数値・識別子に満ちている。この論文は2026年9月時点の埋め込みモデルがこれらを意味的にではなく**文字列類似度として**扱っていると報告しており、「3時間20分」と「3時間」「20分」の区別、「国道345号」と「国道7号」の区別が密ベクトルだけでは危ういことを示す。語彙マッチ経路を残す強い理由になる。

#### D-2. 「語彙検索の役割は変質しつつある」とする2026年の証拠

**Latent Terms: Dense Retrievers Contain Trivially Extractable BM25-ready Zipfian Vocabularies**（Benjamin Clavié, Sean Lee, Aamir Shakir, Makoto P. Kato、arXiv:2605.29384、**2026-05**）。
URL: https://arxiv.org/abs/2605.29384

これが2026年で最も示唆的な一本。凍結した密検索器に Sparse Autoencoder をかけると、**検索にそのまま使える疎な語彙特徴が取り出せる**ことを示した。「密検索のために学習されたモデルは、自明に検索可能な疎特徴に分解できる表現を学習している」。取り出した語彙は Zipf分布に従い、**古典的な BM25 スコアリングにそのまま使える**（検索特化の目的関数も疎な教師信号も不要）。

- 元モデルの単一ベクトルスコアリングに**匹敵または優越**
- 単一ベクトル検索の限界を露呈させるために設計された **LIMIT では元モデルを実質的に上回る**
- SPLADE 系の変種と比べても良好

**解釈**: 語彙情報が密モデルに*無い*のではなく、**単一ベクトルの内積がそれを捨てている**。つまり2026年に時代遅れになりつつあるのは「語彙マッチ」ではなく「単一ベクトル内積という表現の絞り方」である。この見方は §A-1 の2本の理論結果（ICLR 2026、2026-08 指数的分離）と整合する。

**日本語での実測における「ハイブリッドは銀の弾丸ではない」**: 【2026年版】日本語RAGのEmbeddingモデル、結局どれが最強なのか（二宮貫 / 株式会社FP16、**2026-02-12**）。
URL: https://zenn.dev/fp16/articles/aa48dcae23974e

動物園AIガイドのドメインで**2000問**（日本語500・英語500・韓国語500・中国語500、RAG文書は全て日本語）を使い6構成を比較。これは**本プロジェクトとほぼ同じ構成（ruri-v3-310m + bge-m3 sparse のハイブリッド）を実測した唯一の日本語事例**として価値が高い。

| 構成 | P@1 | P@3 | P@5 | P@10 | MRR |
|---|---|---|---|---|---|
| F: Gemini embedding-001（密・API） | **0.588** | **0.831** | **0.911** | **0.948** | **0.724** |
| **C: ruri-v3-310m + bge-m3 sparse（＝現構成に相当）** | 0.568 | 0.759 | 0.853 | 0.945 | 0.688 |
| D: bge-m3 dense + bge-m3 sparse | 0.566 | 0.742 | 0.863 | 0.944 | 0.687 |
| **A: ruri-v3-310m 密単独** | 0.555 | **0.797** | **0.889** | 0.930 | **0.694** |
| E: OpenAI text-embedding-3-large | 0.554 | 0.807 | 0.883 | 0.947 | 0.696 |
| B: bge-m3 密単独 | 0.541 | 0.773 | 0.878 | 0.930 | 0.678 |

密→ハイブリッドの対応ペア（A→C、B→D）の分析:

- **P@1: ハイブリッドが微増（+1〜2%）**
- **P@3: 密単独の方が高い（ハイブリッドで低下）** — ruri 単独 0.797 → ハイブリッド 0.759
- **P@10: ハイブリッドが明確に優位（+1.5%）** — 0.930 → 0.945

記事の示唆は「**ハイブリッド検索は銀の弾丸ではない。1位精度は微増だが中間順位が変動し P@3 は低下する。リランキング前の広い候補取得に適している**」。

→ **これは現構成の設計を支持する。** 本プロジェクトはハイブリッドの出力をそのまま使うのではなく cross-encoder 再ランクに渡しているので、「P@10（recall重視）でハイブリッドが優位、中間順位の乱れは再ランカーが直す」という分業がまさに成立している。逆に言えば、**再ランカーを外したらハイブリッドは P@3 で損をする**。

#### D-3. 固有名詞・数値・レア語の弱点は2026年に解決したか

**解決していない。**

- 原典 **Simple Entity-Centric Questions Challenge Dense Retrievers**（Sciavolino, Zhong, Lee, Chen、EMNLP 2021、arXiv:2109.08535）: EntityQuestions で、NQ または複数QAデータセットの組み合わせで学習した DPR が **平均 49.7% 対 BM25 72.0%** と大きく下回る。「密検索器は質問パターンを学習時に明示的に見ていない限り、一般的なエンティティにしか汎化できない」。
- **2026年に EntityQuestions が解決したと主張する論文は見つからなかった。** 検索で見つかったのは Entity Retrieval for Answering Entity-Centric Questions（ACL 2025 KnowledgeNLP ワークショップ）など、依然として問題として扱う研究のみ。緩和手法（DPR-PAQ のような堅牢な passage encoder での質問エンコーダのファインチューニング、Zero-NeR）が BM25 にほぼ匹敵するところまでは行くが、超えたという報告は確認できなかった。
- 数値・物理量については §D-1 の Opitz & Michail（**2026-09**）が**現役の最新モデル24種（本文の数値は未確認。アブストラクトは「弱くしかモデル化されない」「表層的文字列類似度に強く影響される」と明記）で未解決**と報告している。

#### D-4. out-of-domain / ゼロショット性能の改善状況

- **Benchmarking Patent Embeddings**（arXiv:2605.24297、**2026-05**）: 22M〜12Bの22モデルで、**全モデルが in/out-of-domain 間に 55〜65% の性能ギャップを持ち、BM25-密ハイブリッド融合でも緩和できない**。単一ランドスケープでのファインチューニングはクロスランドスケープ検索性能を劣化させる。
- ハイブリッドの利得は密モデルが強くなるほど逓減する、という方向性は複数のブログ・解説で言及されているが、**具体的な per-model デルタ（例: Octen-8B +0.0152 / Llama-Embed-Nemotron-8B +0.0021）は一次情報で確認できなかったため、本サーベイでは採用しない。**
- **MTEB の汚染・過学習問題**: 「MTEB の訓練スプリットで学習したモデルは当該データセットで大きく勝ち、似た形の held-out コーパスでは負ける」という批判があり、これに対応して RTEB（Retrieval Embedding Benchmark、非公開テストセットを含む）が MTEB リーダーボードに追加された。なお非公開カラムは一時的に削除されている（embeddings-benchmark/mteb issue #3934）。
- **プロンプト感度の問題**（評価の信頼性）: **One prompt is not enough: Instruction Sensitivity Undermines Embedding Model Evaluation**（Yevhen Kostiuk, Kenneth Enevoldsen、arXiv:2605.22544、**2026-05**）。6モデル × 11データセットで、「報告されるスコアは妥当なプロンプト群にわたるスコア分布を誤って代表している」「**敵対的なプロンプト選択の下ではどのモデルでも1位に押し上げられる**」。→ リーダーボードの順位差が小さい場合、それは実質的な差ではない可能性がある。

#### D-5. この問いに対する最終回答

| 問い | 2026年の答え |
|---|---|
| 「ハイブリッド検索は古いか」 | **No.** 2026年の統一条件ベンチマークが標準の第一段として採用している構成であり、否定した研究は見つからなかった |
| 「BM25的な語彙検索は古いか」 | **No。むしろ2026年に再評価されている**（Pi-Serini はBM25単独でSOTA級、LIMIT ではBM25が全密モデルを圧倒、金融文書でBM25が密を上回る） |
| 「もっと新しい方式があるか」 | **ある（後期相互作用、agentic、生成検索）が、いずれもハイブリッド+再ランクを置き換えるには至っていない。** 後期相互作用は理論的追い風があるが統一条件の実測で上位密を抜いていない。agentic は多ホップで効くがコスト一桁増。生成検索は本番不可 |
| 「密単独に移行すべきか」 | **No。** 2026年の理論（ICLR 2026、指数的分離）と実測（LIMIT、金融QA、物理量）が揃って反対する |

---

### E. 評価方法の最新

#### E-1. recall@k / nDCG を超える指標 — 2026年に実際に使われているもの

**検索側**: recall@k と context recall が依然として主要なゲート。**context precision / context relevance** がプロンプト汚染を制御する。nDCG@k は RAG にとって**誤った集約**として扱われるようになってきた。この批判の一次情報は **Dallaire, "Practical RAG Evaluation: A Rarity-Aware Set-Based Metric and Cost-Latency-Quality Trade-offs", arXiv:2511.09545、2025-11**。主張は「nDCG/MAP/MRR は**ランク付きブラウジング向けに最適化された位置割引**を用い、集合としての消費向けではない」「希少だが決定的な証拠がプロンプトに届いたかを無視する**出現頻度盲目な集約**」。代わりに **RA-nWG@K**（希少性考慮・クエリ単位正規化の集合スコア）と、検索能力と順序付けを分離する運用上の上限 **PROC / %PROC** を提案。**固有名詞の扱い**と**会話ノイズ**に関する診断も含み、地名に満ちた観光コーパスに直接関係する。
URL: https://arxiv.org/abs/2511.09545

**生成側**: **faithfulness / groundedness**（全主張が検索文脈から含意されるか）が普遍的な幻覚ガード。**answer correctness / factual correctness**（参照との照合）、**answer relevancy**、**citation precision / citation coverage**、**hallucination rate**。2026年のフレームワークはこれらの6〜12個を搭載する。より豊かな分類（**ChunkAttribution**、**ChunkUtilization** — 取得したチャンクは実際に使われたか — や **Completeness**）は本番ツールのドキュメント由来であり、査読研究ではないものとして帰属すべき。

**TRACe**（Utilization, Relevance, Adherence, Completeness）は **RAGBench**（arXiv:2407.11005、**2024-07**、5産業ドメイン10万例）由来で、説明可能かつ実行可能な指標集合に対する主要な学術的試み。2024年起源として引用し、「説明可能なRAG指標」の参照点としては今も有効。

**指標そのものの価値に関する硬い証拠**: **RAGAS の faithfulness プロンプトを幻覚検出器として使うと、バランス精度が 65.4〜73.0% しか出ない**（バックのLLMに依存。claim単位、4データセット平均）。つまり業界標準の faithfulness 指標は、分類器としては敵対的ケースでコイン投げより少し良い程度。併せて **Brabant, "Evaluating RAG Metrics in Applied Contexts: An Experiment, Its Findings and Its Limitations", arXiv:2607.07302、2026-07** は RAGAS 系指標を実際のRAG出力に対する人間判定と比較し「自動指標スコアと実際の人間評価の間に意味のある乖離」を報告。実務上の処方は「**自分のドメインで人間判定に照らして指標選択を検証してから信頼せよ**」「自動＋人間のハイブリッド評価を使え」「単一の指標でRAG品質は捉えられない」。（PDFからの抽出で指標ごとの相関係数がきれいに取れなかったため、本サーベイでは数値を引用しない。）

#### E-2. RAGAS の現状と後継

**現状**: Ragas は健在で、当初の4指標から大きく拡張された。公式ドキュメント（2026-10 閲覧）で確認した現在の指標カタログ:

- *RAG*: Context Precision, Context Recall, Context Entities Recall, **Noise Sensitivity**, Response Relevancy, Faithfulness, Multimodal Faithfulness, Multimodal Relevance
- *Nvidia 指標*: Answer Accuracy, Context Relevance, Response Groundedness
- *エージェント / ツール利用*: **Topic Adherence, Tool Call Accuracy, Tool Call F1, Agent Goal Accuracy**
- *自然言語比較*: Factual Correctness, Semantic Similarity, Non-LLM String Similarity, BLEU, CHRF, ROUGE, String Presence, Exact Match
- *SQL*: Execution-based Datacompy Score, SQL Query Equivalence
- *汎用*: **Aspect Critic, Simple Criteria Scoring, Rubrics-Based Scoring, Instance-Specific Rubrics Scoring**
- *その他*: Summarization

現ドキュメントで非推奨とされた指標はない。**現在のバージョン番号・リリース日は特定できなかった（ドキュメントに記載なし）。**
URL: https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/

**批判**: (a) 定量的には上記の faithfulness = バランス精度 65.4〜73.0%。(b) 定性的・工学的には「UI・ダッシュボード・実験追跡・本番監視を持たない指標ライブラリであり、LLM判定呼び出しは実行間のばらつきを生む」— これは2026年のベンダー記述で広く見られる枠組みであり、**研究ではなく実務者コンセンサス**として帰属すべき。(c)「RAGAS faithfulness が金融QAで83.5%の null を返した」のような主張はベンダーブログにのみ現れ、**未確認。引用しない。**

**後継の地図（確認できた実質）**:

| フレームワーク | 公開 | 確認した内容 |
|---|---|---|
| **ARES** | 2024-06（NAACL 2024） | context relevance / answer faithfulness / answer relevance の3スコアを **prediction-powered inference** で。校正に**約150件の人間注釈**が必要。2026年の小標本実務の方法論的祖先 |
| **RAGChecker** | 2024-12（NeurIPS 2024 D&B） | claim単位の**モジュール認識**診断で検索器と生成器の誤りを分離。自身のメタ評価で「他の評価フレームワークより有意に良い人間判定との相関」を報告（PDF未読。アブストラクトの主張として扱う） |
| **RAGBench + TRACe** | 2024-07（arXiv:2407.11005） | 10万例、5産業ドメイン。Utilization/Relevance/Adherence/Completeness |
| **CRAG** | 2024（KDD Cup 2024） | 4,409 QAペア＋模擬Web/KG API。5ドメイン、8質問カテゴリ、エンティティ人気度と時間的動性（年→秒）の層。*オープンドメイン*の動性の参照点として今も有効だが、**閉じた静的コーパスには適用外** |

#### E-3. LLM-as-judge の信頼性 — 2026年の定量的実態

**2026年の中心的研究**: Norman, Rivera, Hughes（UC Berkeley）, **"Reliability without Validity: A Systematic, Large-Scale Evaluation of LLM-as-a-Judge Models Across Agreement, Consistency, and Bias", arXiv:2606.19544、2026-06**。**21の判定モデル / 9プロバイダ / 3能力階層。MT-Bench（2,391ペア）、JudgeBench（350）、RewardBench（2,981）。118実行で約541,000判定。**

| 知見 | 数値 |
|---|---|
| 生の完全一致率が偶然補正後の識別力を過大評価する度合い | MT-Bench で **+33.8〜41.2ポイント**（平均 **38.6pt**） |
| 人間ラベルに対する Cohen's κ | MT-Bench **0.376〜0.511**、JudgeBench 0.271〜0.875、RewardBench 0.616〜0.898 |
| 位置バイアス \|P(A勝利)−0.5\| | **0.002（Gemini 2.5 Pro）〜 0.192（Qwen 3 8B）**。小型・コスト最適化モデルが最悪。Gemini 2.5 Pro と 2.5 Flash で約70倍の差（0.002 対 0.125） |
| **冗長性バイアス** | **21判定モデル全てで Pearson 相関 < 0.011** — 2023年頃に報告された20〜40%より一桁小さい |
| 再テスト一貫性 | 0.888〜0.992（MT-Bench）、0.840〜0.978（JudgeBench） |
| 位置反転率 | 0.035〜0.189（MT-Bench）、0.020〜0.380（JudgeBench） |
| ベンチマーク横断の順位変動 | 個々の判定モデルが**最大15位**動く。3ベンチマーク全てで top-3 に留まるのは **Gemini 3.1 Pro と Claude Opus 4.6 のみ** |

名前のついた2つの病理: **一貫性–バイアスのパラドックス**（Qwen 3 8B と Gemini 2.5 Flash はいずれも再テスト一貫性 >0.95 *かつ* 位置バイアス >0.10 — 再現可能に間違っている）と **κ デフレーション**（生の一致率は識別力の証拠にならない）。

**Minimum Viable Validation Protocol (MVVP)** — 2026年の文献で最も引用可能な具体的処方:

1. **既定で偶然補正** — 見出し指標は Cohen's κ または Krippendorff's α。生の完全一致率は使わない。
2. **対応つき位置評価** — AB と BA の両順序で実行し \|P(A勝利)−0.5\| を報告。
3. **temperature 0・キャッシュ無効で3回以上の独立反復。**
4. **嗜好と正確性にまたがる2つ以上のベンチマーク。**
5. **パラドックス監査** — 再テスト一貫性 >0.95 なら、信頼性を主張する前に位置バイアス <0.10 を検証。

原文の枠づけ: 妥当性のない高い再現性は「強みではなく失敗モード」。

**緩和策① パネル / 陪審 — 宣伝よりはるかに弱い**: Kohli（Apple）, **"Nine Judges, Two Effective Votes: Correlated Errors Undermine LLM Evaluation Panels", arXiv:2605.29800、2026-05**。7系統9つのフロンティアLLM。ChaosNLI MNLI（1,599項目）、SNLI（1,514）、AlphaNLI（1,532）各項目に人間注釈100件、加えて RewardBench（1,000ペア）。

- **9判定者 → 実効独立票 2.18**（95% CI [2.07, 2.31]）、**独立性比 24.2%**。RewardBench では n_eff = 1.99。
- **Condorcet ギャップ: 独立投票が予測する値に対し 8〜22ポイント不足**（並べ替え検定 p < 10⁻⁴）。
- パネル対最良単独判定者: **MNLI パネル 72.0% 対 Qwen3-32B 71.8%、SNLI パネル 77.7% 対 最良 84.2%（−6.5pt）、AlphaNLI パネル 88.7% 対 最良 91.2%（−2.5pt）** — **パネルは最良メンバーより悪くなりうる**。
- **5判定者で達成可能な独立性の90%を取れる**。6〜9番目は実効票を +0.22 しか足さない。
- 平均ペアワイズ誤り相関 **φ = 0.391**、**chain-of-thought はこれを悪化させる（φ = 0.456）**。
- **系統の多様化では不十分**: 1系統1判定者（7判定者）で n_eff = 1.93 — 9判定者パネルより*悪い*。
- Dawid–Skene と精度重み付き投票は、オラクル正解ラベルを与えても Condorcet ギャップの**最大11%**しか埋めない。

原文「9つの意見に金を払って約2つ分の情報的等価物を受け取るのは、実質的な非効率である」。PoLL（Verga et al.、**2024-04**）はパネル案の起源であり、その前提である判定者の独立性は**定量的に反証された**2024年の仕事として引用すべき。

**緩和策② 判定者間の合意を人間との整合と取り違えるな**: Mukherjee, Hamna, Bali, Sitaram, **"The Geometry of LLM-as-Judge: Why Inter-LLM Consensus Is Not Human Alignment", arXiv:2606.03043、2026-06**（改訂 2026-09）。42判定者、インド系ベンチマーク、4ドメイン、8言語。**LLM判定者は主観的ルーブリックで人間一致の 58〜66% しか達成しないのに、互いには人間と同程度に合意する。** 判定者は「人間が重みづけない軸に集中」し、「アンサンブルは人間の軸ではなく判定者の共有軸に収束する」。**検証可能な答えを持つタスクでは差が実質的に縮まる。**
→ **設計上の含意: ルーブリックを検証可能にせよ（固定解答キー、抽出可能な事実）。そうすれば判定者は信頼できる。主観的なままではアンサンブルでも救えない。**

**自己優先バイアス、RAG設定で測定したもの**: Selvam & Ghosh, **"Eval-Pair Matrix: Answer-Paired Meta-Evaluation of LLM Judges for Grounded RAG", arXiv:2607.10626、2026-07**。**3×3 の生成器×判定者行列（GPT, Grok, Gemini）**、300コアレコード、897生成出力、2,683判定、主分析は275完全検証レコード。判定者を*同一の*候補回答でペアにし、**対応つきブートストラップCI**。結果: **対応つき同一モデル（自己優先）の recall 効果はほぼゼロ: −0.5ポイント、95% CI [−2.7, +1.7]**。対角と非対角の F1 は同程度。残る効果は1つだけで、誘導された主張を回避した回答に対して一致判定者のフラグ率が **−4.3ポイント**。
→ **結論: 固定文脈を持つ grounded RAG では自己優先バイアスはほぼ無視できる。閉じたコーパスで生成器モデルを自身の判定者として使うことは擁護できる。**

**日本語固有の判定信頼性 — 重大な警告**: JHARS（§E-4）より、**GPT-4o を日本語RAG応答の幻覚検出器（zero/few-shot）として使うと、extrinsic hallucination の F1 は 3つの生成モデルにわたって 10.08〜17.07% しか出なかった**。**再現率は高いが精度が非常に低い**（誤検出が多い）。few-shot は単調に改善せず、**30-shot が最悪**の設定で、長入力による劣化に帰されている。ただし機能した下位ケースが1つある: **「ファクトチェックを要する」深刻な extrinsic hallucination 7件は全て正しく検出された**。
→ **設計上の含意: 日本語でのLLM判定は、スコア指標ではなく、人間検証へ振り分ける高再現率のフラグ付け／トリアージ道具として使う。**

#### E-4. 日本語固有のRAG評価

**検索ベンチマーク**:

- **JMTEB / JMTEB-lite**（LREC 2026、**2026-05**。§B-1 に詳述）。28データセット / 5タスク。JMTEB-lite は検索関連タスクのコーパスサイズを大幅に削減し「忠実度を高く保ちながら評価を著しく加速する」。**これは本プロジェクトにとって2026年で最も重要な日本語評価成果物である** — ローカルGPUでの埋め込みモデル選定の反復が現実的になる。
- **JQaRA**: テスト1,667問 / dev 1,737 / 未使用498。各問に **100件の候補パッセージ**（dev/未使用は50件）を Wikipedia から**最大400文字**でチャンクして用意。JAQKET の質問から構築、候補は5つの埋め込みモデル＋RRFで取得、規則ベースの完全一致ラベル付けの後、多段検証（ローカル7B/13B、ChatGPT-3.5、GPT-4、人間レビュー）。**主要指標は nDCG@10**、参考に MRR@10。データ参照は2023-04時点で、README には **2025〜2026年の更新もライブリーダーボードもない**。
  URL: https://github.com/hotchpotch/JQaRA
- **JaCWIR**: Web文書検索ベンチマーク。「非Wikipedia日本語」検索の標準チェックとして使われる。
- **JFWIR（Japanese FineWeb Information Retrieval）**（**2025-06**、ODC-By v1.0）: 日本語Webテキストから**約6,400万の文書–クエリペア**、文書ごとに7種のクエリ型、埋め込み類似度＋再ランカースコアによる hard negative。これは**学習**資源で評価セットではない。これで学習した際の報告された利得: **JQaRA 0.7621 → 0.7633、MIRACL(ja) 0.8332 → 0.8385、JSQuAD 0.9801 → 0.9821、JaCWIR 0.9339 → 0.9586**。
  URL: https://secon.dev/entry/2025/06/19/100000-jfwir-japanese-fineweb-ir/
  **このパターンに注目: 日本語検索ベンチマークは飽和に近い（0.76〜0.98）。したがってチャンク戦略を識別できない** — HiChunk が英語で同定した「証拠の疎さ」問題とまったく同じ。

**日本語の幻覚 / faithfulness ベンチマーク（鍵となるもの）**:

**JHARS** — 亀井遼平, 坂田将樹, 邊土名朝飛, 栗原健太郎, 乾健太郎（東北大 / AI Shift / サイバーエージェント / 理研 / MBZUAI）「JHARS: RAG 設定における日本語 Hallucination 評価ベンチマークの構築と分析」、**言語処理学会第31回年次大会（NLP2025）、2025-03、Q2-17**。データは https://github.com/cl-tohoku/JHARS （CC BY 4.0）。
URL: https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/Q2-17.pdf

- `wikipedia-human-retrieval-ja` 上に構築。**450応答**（150問 × 3モデル）、判断フローチャートによる**文単位**注釈（Type 0 不適切 / Type 1 intrinsic / Type 2 extrinsic）、**文あたり3注釈者**、事前に10項目の校正ラウンド＋Q&Aセッション。
- **注釈者間一致: 3/3一致 90.37%（2,130文）、2/3 9.25%（218）、不一致 0.38%（9）。** これは「良い日本語の関連性・faithfulness 注釈の一致水準」の使える参照点。
- 幻覚を人為的に誘発することを意図的に避け、GPT-4o が十分性を検証した参照パッセージのみを使用。したがってコーパスは**正しい検索下での自然な**幻覚分布を反映する。
- 文単位の率: **GPT-4o 97.9% clean / 0.0% intrinsic / 1.9% extrinsic。GPT-4o-mini 97.0% / 0.1% / 2.4%。Llama-3.1-Swallow-8B-Instruct-v0.1 98.3% / 0.0% / 1.2%。**
- **応答単位の幻覚率: GPT-4o-mini 10.7%（16/150）、GPT-4o 7.3%（11/150）、Llama-3.1-Swallow-8B 3.3%（5/150）** — Swallow が最低だが、出力が短いことに帰されている（著者が交絡として明記）。
- **全応答の約1.6%が「ファクトチェックを要する」深刻な extrinsic hallucination を含んだ。** 構成上検索の正しさが保証されているため、これらは**検索ではなく生成に帰属する**。

**その他の確認済日本語資源**: **Allganize RAG Leaderboard（日本語）** — 5産業ドメイン（金融/情報通信/製造/公共/流通・小売）。公開データセット付きの主要な日本語エンドツーエンドRAGリーダーボード。（存在とドメイン網羅は確認したが**リーダーボードページ自体は未読のため、システム別の数値は引用しない**。）

**NLP2026 の日本語RAG論文（プログラムページから確認した題名）**: §B-2 の表に加えて以下。

- **P2-8** 日本語RAG検索における省略由来の曖昧クエリ検知（佐々木峻, 山本大輝 / Acroquest Technology）— **本文を読んだ。** **JDocQA の106問**で、格要素を省略してクエリを曖昧にすると **Recall@1 が 53.8% → 34.0% に低下**。Ishizuki ら の BCCWJ 研究を引用し、日本語の名詞句省略率は**主格 46.2%、対格 22.7%、与格 27.6%** — つまり自然文では主語の約半分が省略されており、**クエリの曖昧さは日本語RAGの構造的性質であって例外事例ではない**。検出シグナルは **top-k 検索スコアの分散**と、**結果埋め込みの平均類似度と分散を組み合わせた「Clarity」指標**で、いずれも曖昧／非曖昧クエリの間に系統的な分離を示し、**いずれも単独のLLM曖昧性判定を上回る**。未解決問題として「曖昧」と「回答不能／ドメイン外」の区別を明示的に挙げている。
  URL: https://www.anlp.jp/proceedings/annual_meeting/2026/pdf_dir/P2-8.pdf
  **観光案内エージェントに非常に実行可能**: ラベル不要・検索スコアベースの安価な曖昧性検出器で、明確化質問へ振り分けられる。
- NLP2026 には併設ワークショップ **JLR2026「日本語言語資源の構築と利用性の向上」** もある。

**見つからなかったもの**: 2025〜2026年に JQaRA/JaCWIR を置き換える新しい汎用日本語RAG検索ベンチマーク。JHARS を超える日本語の faithfulness / 引用ベンチマーク。日本語のチャンクサイズを文字 vs トークンで測定した研究（§C-6）。

#### E-5. 2026年標準の閉じたドメインRAG評価手順 — および44問の誤差棒

**ここが本サーベイで最も具体的に有用な節である。数値が計算できるため。**

##### (a) 44問・recall@5 = 0.95 に対する率直な判定

44問で42問正解 → **recall@5 = 0.955、Wilson 95% CI [0.849, 0.987]、すなわち ±6.9ポイント**（本サーベイで独自に再計算し一致を確認した）。全体の梯子（Wilson、z=1.96）:

| k/44 | 点推定 | Wilson 95% CI | 半幅 |
|---|---|---|---|
| 44/44 | 1.000 | [0.920, 1.000] | ±4.0pt |
| 43/44 | 0.977 | [0.882, 0.996] | ±5.7pt |
| **42/44** | **0.955** | **[0.849, 0.987]** | **±6.9pt** |
| 41/44 | 0.932 | [0.818, 0.977] | ±7.9pt |
| 40/44 | 0.909 | [0.788, 0.964] | ±8.8pt |
| 35/44 | 0.795 | [0.655, 0.888] | ±11.7pt |

p≈0.95 で所定の精度を得るのに必要な標本数: **±5pt に n ≥ 82、±3pt に n ≥ 208、±2pt に n ≥ 465。**

**チャンク変更のA/Bで実際に重要なのは対応つき検定**であり、ここで結果は厳しい。**Kotawala（プリンストン大）, "Resolution Diagnostics for Paired LLM Evaluation", arXiv:2605.30315、2026-05-28** の対応つき二値（McNemar–Connor）定式化を用いる（σ_D² = p_A q_A + p_B q_B − 2ρ√(p_A q_A p_B q_B)、δ_MDE = (z_{1−α/2}+z_{1−β})·σ_D/√N、α=0.05、検出力0.8）:

**N=44、ベースライン recall@5 = 0.955 における最小検出可能効果（MDE）**:

| ペア内相関 ρ | MDE |
|---|---|
| 0.50 | 8.76pt |
| 0.70 | 6.78pt |
| 0.80 | 5.54pt |
| 0.90 | 3.92pt |
| 0.95 | 2.77pt |

**0.955 から完璧な 1.000 までの余地はわずか 4.5ポイントしかない。したがって2つの構成が質問の約90%以上で一致（ρ ≥ 0.9）しない限り、44問のセットは原理的に recall@5 の統計的に有意な改善を生み出せない** — 天井が MDE を下回っているため。**これが本節で最も重要な一文である。**

+3ポイントの recall@5 改善（0.955 → 0.985）を検出するのに必要な N: **ρ=0.7 → N*≈196、ρ=0.8 → 152、ρ=0.9 → 108、ρ=0.95 → 86。**

厳密符号検定での健全性チェック: 44ペアで p<0.05 の有意性には**6つ以上の不一致ペアが全て同方向に落ちる**必要がある（b=6 → 両側厳密 p=0.031、b=5 → p=0.063。本サーベイで独自に再計算し一致を確認）。N=44 での厳密 McNemar 検定のシミュレート検出力: **項目の10%が改善 / 0%が悪化 → 検出力 0.27**、15%改善/2%悪化 → 0.42、20%改善/5%悪化 → 0.41。N=200 で 10%/0% なら検出力 ≈ 1.00。

Kotawala の再利用可能な語彙: **MDE**、**N\***、**解像度比 q = N/N\***（q ≥ 1 なら「解像可能」）を、主張する改善のすべてに併記せよ。彼の HellaSwag の作業例 — 差 0.46pt、ρ̂=0.81、N=10,042、N\*≈20,255、**q≈0.50「未解像」にもかかわらず p=0.049** — は「p値が通ることは解像度ではない」の完璧な例示。また **Cohen (1988)、G\*Power、R の `pwr` は、ユーザが非対応の出力に (1−ρ) を後から掛けると、対応つき N\* を約2倍過小評価する**ことも文書化している。

##### (b) LLM判定スコアに対する統計 — 2026年の方法

**Arawjo, "How to Run Statistics over LLM Judges and Trust the Results: Calibrated Inference for Small-Sample AI Evaluation with `evalstats`", arXiv:2609.35815、2026-09。** 見つけた中で最も直接適用可能な方法論論文。中核の主張と閾値:

- **生のLLM判定スコアに統計を走らせると偽陽性が膨らむ**。しかも直感に反して、**偽陽性リスクは評価者間信頼性が高いところでしばしば最大になる** — 判定者間の κ が良いことは素朴なt検定を許可しない。
- 手法は **prediction-powered inference（PPI）** — 多数のLLM判定項目と小規模な人間ラベル校正サブセットを組み合わせて下流の推論を補正する。9つのPPI補正検定を搭載し、**順位ベース検定（Wilcoxon, Mann–Whitney U, Friedman, Kruskal–Wallis）への初のPPI補正**を含む。ブートストラップ適応的な検出力調整つきで、**N < 100** 向けにCI/p値手法を自動選択。
- **具体的な閾値**: 人間校正ラベルは **N_lab ≥ 15 が下限、25〜30 以上が望ましい**。PPIが確実に機能するには **N ≥ 50 の判定済み項目**。判定者–人間の整合は **ρ² ≥ 0.4** で使う価値があり、**0.2 を下回ると判定者は信頼できない**。ρ²=0.4 では、人間＋AI混合設計は同予算の人間のみに対し**約1.5倍の統計的検出力**を出す。
- **ここで重要な明示的警告: 「ブートストラップCI手法はほぼどこでも過信だった」— N < 100 ではブートストラップ信頼区間を推奨しない。** 代わりに Wilson / 厳密二項検定と PPI補正検定を使う。（これは1,000リサンプルの対応つきブートストラップという長年のIRの既定値を改訂するもので、TREC規模のNでは問題ないがN=44では不可。）

補足として、**ARES（2024-06）** は独立に **約150件の人間注釈**をPPI校正に要するという結論に至った。`evalstats`（2026-09）はこの下限を単純な比較について 25〜30 に下げる。

##### (c) 推奨される2026年の手順（組み立て）

14文書の閉じた日本語ドメインRAGについて、具体的に:

1. **評価セットを150〜200問に、層化して拡大する。これが最も価値が高く、しかも安価な行動である。** 層は title-chain 論文の設計に倣い **完全一致 / 言い換え / 含意意図 / ディストラクタ（回答不能）**、加えて**多ホップ・文書横断**の層。ディストラクタは約30%が適切（彼らは20%）。回答不能質問は**棄権（abstention）を測る唯一の手段**。200問あれば 0.95 の指標に ±3pt、項目の10%改善に対する検出力 ≈ 1.00。
2. **2つの測定を分離する。** (i) *検索*: スパン単位の正解証拠に対する recall@k と context precision — **正解証拠スパンを質問セット全体について一度、手で注釈する**。これが arXiv:2608.00824 の言う「テキスト変換 ablation が要求する不変のアンカー」であり、チャンク ablation を解釈可能にする唯一のもの。nDCG ではなく Chroma（2024-07）のトークン単位 recall/precision/IoU、または集合スコアが欲しければ RA-nWG@K（2025-11）。(ii) *生成*: faithfulness/groundedness、参照に対する answer correctness、そして **citation precision** — 観光案内エージェントは出典を示さなければならない。
3. **recall@5 単独の報告をやめる。飽和している。** 0.955 で余地4.5ptでは測定可能に動かない。余地のある指標を足す: **recall@1 / MRR@5**（title-chain 論文のプレフィックス効果は top-1 の86.9%の入れ替えとして現れ、k=5 では不可視だった）、**context precision**（無関係チャンクがプロンプトに届く数は減ったか）、証拠密な質問での **evidence recall / fact coverage**（HiChunk、2025-09）、そして **answer correctness**（遥かに余地が大きい — ベースライン0.70 なら N=44 での MDE は 11.7〜18.2pt、+10pt の利得に N\*≈60〜147）。
4. **判定者の選択。** **パネルより単一の強い判定者を優先する**（2026-05: 9判定者 ≈ 実効2.18票）。文書化された位置バイアスが低い判定者を選ぶ — 2026-06 の証拠では、小型コスト最適化モデル（Qwen 3 8B 0.192）よりフロンティア／推論モデル（Gemini 2.5 Pro 0.002。3ベンチマークで安定して top-3 なのは Gemini 3.1 Pro と Claude Opus 4.6 のみ）。**grounded RAG では自己優先はほぼゼロ**（−0.5pt、CI [−2.7,+1.7]、2026-07）なので、文脈が固定されているなら生成器と判定者に同系統を使うことは擁護できる。**ただし日本語では判定精度が低いことを予期せよ**（JHARS: extrinsic hallucination で F1 10〜17%）— 判定者は高再現率のフラグ付けに使い、フラグされた項目は手で検証する。
5. **判定者のタスクを主観的でなく検証可能にする。** 2026-06 の geometry 結果（主観ルーブリックでは人間一致の58〜66%、検証可能タスクでは差が縮む）は、**固定解答キー＋自分の14文書から取った人間注釈つき few-shot 例**を指している。閉じたコーパスでは、これは判定者を恒久的にアップグレードする一回限りのコスト。
6. **生の一致率ではなく偶然補正した一致を報告する。** MVVP に従う: κ または Krippendorff's α、AB+BA の位置対応実行、temperature 0・キャッシュ無効で3回以上の反復、一貫性–バイアスのパラドックス監査。JHARS の **3/3一致 90.37%** は妥当な日本語の目標値。title-chain 論文の **κ 0.45** は LLM 二重注釈の現実的な下限あたりで、文脈を剥がしたときの **0.04** への崩壊が教訓。
7. **統計。** 対応つき・質問単位の比較のみ（**McNemar 厳密検定 / Wilcoxon 符号順位検定**）。比率には **Wilson 区間**を、主張する改善すべてに **MDE + N\* + 解像度比 q** を併記。**N≈100 未満ではブートストラップCIを避ける**（2026-09）。LLM判定スコアが意思決定を駆動するなら、**人間校正ラベル25〜30件以上でPPI**を使い、判定者整合 ρ² ≥ 0.4 を確認する。
8. **コストとレイテンシを一級の指標として計測する。** 先例: arXiv:2511.09545（2025-11）はRAG評価を明示的にコスト–レイテンシ–品質のパレートとして枠づける。HiChunk は文書あたりのインデックス秒数を報告。**EncouRAGe（2025-10）は「再ランクはレイテンシ増に対してわずかな利得しか与えない」および「Hybrid BM25 が4データセット全てで最良」**と報告しており、ローカル3090Ti配備に直接関係する。**Oracle-Context の上限**も報告して、検索の失敗と生成の失敗を分離すること。

#### E-6. Agentic / 多ターン検索ループの評価

3つの階層が標準になった: **エンドツーエンド（タスクは成功したか）→ 軌跡（経路は健全で効率的だったか）→ コンポーネント（どの検索器/ツール/サブエージェントが壊れたか）。**

- **AgenticRAGTracer** — You, Yu, Zhang, "A Hop-Aware Benchmark for Diagnosing Multi-Step Retrieval Reasoning in Agentic RAG", arXiv:2602.19127、**2026-02**（改訂 2026-07）。**1,305データ点**、複数ドメイン、既存ベンチマークと重複なし、**ステップ単位の検証**。指標は完全一致。「タスクの論理構造と整合したステップ配分ができないこと」を診断する — 早すぎる終了、あるいは過剰な延長。**GPT-5 は最難部分で 22.6% EM しか出なかった。** 失敗は「主に歪んだ推論連鎖によって駆動される」とし、これは従来のエンドツーエンド評価に欠けている次元。**留保: ベンチマークは「主に大規模言語モデルによって自動的に構築された」。**
- **LayerRAG-Bench** — Shams, "A Cross-Layer Reliability Benchmark for Agentic RAG", arXiv:2607.27353、**2026-07**。**8企業ドメイン、240タスク、9障害シナリオ、38,880のライブなタスクレベル記録、9モデル。** 4つの障害層を分離: **証拠（古い情報）、ツール契約（ツール出力欠落）、認可（権限拒否）、セッション状態（誤セッションの文脈）**。引用に値する2点: **スキーマ正規化はスキーマドリフトの成功率を 0.000 → 0.913 に引き上げるが、他の4層は1つも直さない**。そして **groundedness のみの評価は、古い証拠や誤セッション証拠の下で実質的な偽陽性を生む**。原則: 信頼性修正の功績はその対象層にのみ帰す。**（独立研究者・単著・非査読。）**
- **RAGCap-Bench**（arXiv:2510.13910、**2025-10**）: Planning / Evidence Extraction / Grounded Reasoning / Noise Robustness をカバーするコンポーネント単位の能力ベンチマーク。**検索レベルのみ、未読。**
- **Ragas** は既に実務的な指標集合を搭載: **Tool Call Accuracy, Tool Call F1, Agent Goal Accuracy, Topic Adherence**（現ドキュメントで確認、2026-10）。
- **多ターン**: **MTRAG**（4ドメインコーパスに根拠づけた人手生成の多ターン会話。**110会話、平均7.7ターン**）と **MTRAGEval** ハーネス。**SemEval-2026 Task 8** は多ターンRAGの共有タスク。**いずれも検索レベルのみ — 数値は印字前に検証が必要。**
- **Case-Aware LLM-as-a-Judge**（arXiv:2602.20379、**2026-02**）: 企業向け多ターン判定アーキテクチャ。ケース/ワークフロー整合を含む8指標、バッチ評価と回帰テスト向けの厳密JSONによる決定的プロンプティング。

**本プロジェクトのエージェントに対する実務的最小構成**: ターンごとのツール呼び出し正しさ（正しいツール・正しい引数）＋ オラクルのホップ数に対する軌跡長 ＋ エンドツーエンドの回答正確性を**別々に**採点し、**棄権を試すためのディストラクタ／回答不能層**を置く。加えて **P2-8（NLP2026、2026-03）の検索スコア分散 / Clarity による曖昧性検出器**をループ制御シグナルとして追加する: 日本語では主格の約46%が省略されるため、仕様不足のクエリが常態であり、測定された代償は **Recall@1 53.8% → 34.0%** だった。

---

## 3. 現構成の判定

判定にあたり、本リポジトリの既存ドキュメント（`docs/02R_retrieval_results.md`、`docs/08_eval_report.md`）と `backend/app/core/settings.py` / `spike/models.py` の実コードを参照し、**既に測定済みの事項を「新しい提案」として再提示しないよう**に突き合わせた。その過程で2点、本サーベイの結論に直接影響する事実が判明した。

- **① 再ランクは既定で無効である。** `settings.py: rerank_enabled = False`（単機構成の既定）。02R §4 の測定では再ランクが recall@4k字 と R@5 をそれぞれ 0.900 → 0.950 に引き上げている（+5pt、2問）。つまり **recall@5 = 0.95 は再ランク有効時の数字で、既定で動いているのは 0.900 の構成**である。
- **② `cl-nagoya/ruri-v3-reranker-310m` は既に試され、却下されている。** `spike/models.py: "ruri_rr": "cl-nagoya/ruri-v3-reranker-310m"`。02R §4 の表では `ruri_rr` が recall@4k字 0.850 / R@5 0.875 / MRR 0.683 で、`bge_rr` の 0.900 / 0.900 / 0.699 に劣後したため採用されなかった。**この却下判断は再検討すべきである（§4-① で詳述）。**

| 層 | 現構成 | 判定 | 理由 |
|---|---|---|---|
| **チャンク** | C4: `###` 単位 → 800字再分割・行境界・表保護・見出しパンくず前置、1419件 | **最新水準** | 2026-08 の arXiv:2608.00824（title-chain prefixes）が**ほぼ同一の設計を独立に定式化し、1,600クエリで MRR@5 +23.8% を測定**している。同論文はパンくず前置を「contextual retrieval の LLM呼び出しゼロの実現形」と位置づけ、プレフィックス重み λ=1.0（＝丸ごと前置）が λ=0.5 / 0.0 より明確に良いことも示した。加えて 2026-05 の arXiv:2606.00881（9チャンカー×9データセット、bge-m3 + bge-reranker-v2-m3 という本構成とほぼ同じ検索系）が「semantic chunking は固定長を一貫して上回らない」「チャンクの品質と構造的整合性が量より重要」と結論している。構造で切ってサイズを揃えるのは2026年の勝ち筋そのもの。2026年の埋め込みの文脈上限が32Kトークン（日本語で2〜2.5万字）であることから、1編7.4万字のコーパスではセクション単位が自然な粒度であることも裏づけられる |
| **密ベクトル** | `cl-nagoya/ruri-v3-310m` | **最新水準**（商用可ライセンス制約下では最適） | **JMTEB v2.0（LREC 2026、2026-05、公開40モデル、2025-09-30評価）で平均 75.85 の2位**。1位の sarashina-embedding-v2-1b（76.38）は**非商用ライセンス**で除外されるため、**商用利用可の中では1位**。しかも 314M で、1.2B 級に 0.53pt しか負けていない（論文自身が「モデル規模のスケーリングによる収穫逓減が顕著」と明記）。cl-nagoya は 2025-04-09 以降リリースがなく **ruri-v4 は存在しない**。sbintuitions・retrieva・PFN も2025年後半以降に商用可の後継を出していない。NLP2026 でも新しい日本語埋め込みモデルの発表はなかった。**ただし注意**: 旧16データセット版 JMTEB の「77.24」とは別の数字である（混同しないこと） |
| **学習済みスパース** | `BAAI/bge-m3` の lexical weights | **許容**（最新水準ではない） | **機能していることは確かで、02R §4 で単独最大の改善（+7.5pt）**を生み、形態素辞書にない固有名詞（獅子ヶ鼻湿原・胴腹滝）の失敗 D01/D02 を直した。これは §D の「密ベクトルは固有名詞・数値に弱い」という2026年の知見と完全に整合する。一方で bge-m3 は **2024-01 のモデル**で、JMTEB v2.0 の平均は 72.46（ruri-v3-310m の 75.85 より 3.4pt 低い）。日本語専用に学習された `hotchpotch/japanese-splade-v2`（2024-12、0.1B、**MIT**）は JMTEB 検索サブセットの Avg<512 で 0.7309 を出し、ruri-large（0.6826）や multilingual-e5-large（0.6685）を上回っている。**この比較は本プロジェクトで未実施**。また 2026-06 の HAKARI-Bench は「SPLADE系は英語中心のため多言語平均が低い」と明言しており、*汎用*の学習済みスパースを第一段にするのは不利 — だが japanese-splade-v2 は日本語専用なのでこの批判は当たらない |
| **融合** | RRF、`rrf_k = 60` | **最新水準** | RRF は2026年もスコア正規化不要・教師なしという理由で既定のまま。**2026-06 の HAKARI-Bench が、551タスクの再ランク実験の標準候補集合として「BM25＋密の RRF 融合 top-100」を採用している**ことが、この構成が2026年の土台として当然視されている最良の証拠。2026年の進展は RRF の置き換えではなく精緻化の方向（vstash のクエリ単位適応IDF重み、EAHR / DiBud の適応的実行深度）。`rrf_k=60` は標準値（HAKARI-Bench は100を使用）で、1419チャンクでは実質的な差は出ない |
| **再ランク** | `BAAI/bge-reranker-v2-m3`、pool 20、**既定 off** | **モデル選定は許容。「既定 off」は時代遅れ** | モデルそのものは**陳腐化していない**: 2026-06 の HAKARI-Bench で、**「短い多言語クエリ」スライス（本プロジェクトの条件そのもの）で bge-reranker-v2-m3 がマクロ 67.4 を出し、同条件の最良密ベクトル 65.9 を上回った**。Jina 自身の2025-10の表でも **MIRACL（日本語を含む18言語）では bge-reranker-v2-m3 が 69.32 で最高**であり、jina-reranker-v3（66.83）や Qwen3-Reranker-4B（67.52）を上回る。崩れるのはコード検索（CoIR 36.28）だけ。**問題は「既定 off」である。** 測定済みの +5pt（2問）を既定構成が捨てている。2025-10 の EncouRAGe は「再ランクはレイテンシ増に対してわずかな改善しか観測されなかった」と報告しており（4データセット、25k QAペア、51k文書）慎重論の根拠にはなるが、本プロジェクトの実測は +5pt と 0.7秒/クエリで、観光案内の対話レイテンシなら払える |
| **ツールループ** | LangGraph tool-calling、`search_knowledge` ＋ `grep_knowledge`（＋ `scope_note`） | **最新水準**（先取りしている） | **`grep_knowledge`（完全一致検索）を LLM に露出している設計は、2026-05 の arXiv:2605.05242（Direct Corpus Interaction）が提唱したものを先取りしている。** 同論文はエージェントが grep / ファイル読みで生コーパスを直接探索する方式で BrowseComp-Plus 80.0%（対 Qwen3-Embedding-8B 69.0%）を達成し、ただし 100K→200K文書で正答率 −13.6pt と崩れると報告した。**1419チャンク（104万字）という規模は DCI が最も効く領域にある。** また 2026-06 の EMNLP 2026 Findings（arXiv:2606.08577）は「検索段でのクエリ分解は nDCG@10 を 1.6〜4.3pt 下げる（意味的希釈）、再ランク段での分解は 3.9〜7.6pt 上げる」と示しており、**エージェントに検索クエリを分割させるべきではない**という設計指針を与える。現構成は1クエリ1検索なのでこの罠を踏んでいない。**唯一の疑問点は `top_k_retry = 3 < top_k_default = 5`**（2回目以降に候補を縮める）。2026-05 の Pi-Serini は検索深度 k=5 → k=1000 で recall +25.3% を測定しており、再試行で*狭める*のは逆向きに見える |
| **評価** | 44問、主指標 recall@5 = 0.95 | **時代遅れ**（唯一明確に） | **recall@5 は飽和しており、原理的にこれ以上測定できない。** 42/44 = 0.955 の Wilson 95% CI は [0.849, 0.987]（幅13.9pt）。完璧な 1.000 までの余地は **4.5pt しかない**。一方、N=44 の対応つき McNemar 検定の最小検出可能効果は ρ=0.9 でも 3.92pt、ρ=0.8 なら 5.54pt（arXiv:2605.30315、2026-05）。**つまり2構成が質問の90%以上で一致しない限り、44問セットでは有意な recall@5 改善を生み出せない。** 厳密符号検定では「6つ以上の不一致ペアが全て同方向」が必要だが、残存失敗は2問しかない。02R 自身が「44問セットでは2問＝5pt、10pt未満の差は本来誤差扱い」と正しく自覚しているとおりで、**この評価系はもう意思決定を支えられない。** さらに recall@5 単独では §C-7 が測定したような「top-1 の86.9%入れ替え」が完全に不可視である |

### 3.1 判定のまとめ

**アーキテクチャとしては、現構成は2026年の標準そのものである。** 「ハイブリッド検索やBM25的な語彙検索は古いのではないか」という問題意識に対する回答は明確に No で、むしろ2026年は語彙経路を**再評価**している（LIMIT で BM25 recall@2 97.8 対 密 1.3〜33.7、金融文書で BM25 > SOTA密、Pi-Serini で BM25 単独エージェントが密エージェントを上回る）。置き換え候補（後期相互作用・生成検索・agentic・長文脈）はいずれも、閉じた小規模日本語コーパスという条件下でハイブリッド＋再ランクを置き換えるには至っていない。

**時代遅れなのは検索アーキテクチャではなく評価系である。** そして評価系が測定不能であることが、他のすべての改善判断を支えられなくしている — 現に `ruri-v3-reranker-310m` の却下が1問差（R@5 0.875 対 0.900）で行われ、その1問差は統計的に解像できない。**順序として、評価セットの拡大が他のどの変更よりも先に来る。**

---

## 4. 乗り換えを検討すべき候補（優先順位つき）

制約の再確認: **ローカル実行（RTX 3090 Ti 24GB、vLLM が約22GB を占有）／日本語／商用利用可ライセンス**。VRAM 競合が最大の制約であり、02R §9 時点では埋め込み・再ランクを CPU 実行している。

### ① 【最優先】評価セットを 150〜200問に拡大し、主指標を入れ替える

| 項目 | 内容 |
|---|---|
| **根拠** | §E-5。44問 recall@5=0.95 では MDE（3.92〜8.76pt）が残存余地（4.5pt）を上回り、**どんな改善も原理的に有意にならない**。+3pt を検出するには ρ=0.9 でも N≈108、ρ=0.8 で N≈152 |
| **測定方法** | (1) 既存44問を維持したまま、**層化して150〜200問に拡大**: 完全一致 / 言い換え / 含意意図 / **ディストラクタ（回答不能、約30%）** / 多ホップ・編横断。ディストラクタは棄権（`scope_note`）を測る唯一の手段で、現状まったく測られていない。(2) **正解証拠スパンを手で一度注釈する** — これが arXiv:2608.00824 の言う「テキスト変換 ablation に必要な不変のアンカー」であり、チャンク変更を解釈可能にする唯一の手段。(3) 主指標を **recall@1 / MRR@5 / context precision / answer correctness** に差し替え、recall@5 は飽和した健全性チェックとして残す。(4) 統計は **McNemar 厳密検定・Wilcoxon 符号順位検定＋Wilson 区間**、主張ごとに **MDE / N\* / 解像度比 q** を併記。**N<100 ではブートストラップCIを使わない**（arXiv:2609.35815、2026-09） |
| **予想効果** | 検索精度は1ポイントも上がらない。**上がるのは意思決定の質**。現に ②〜⑥ のどれも現行評価系では判定不能である |
| **導入コスト** | VRAM 0。実行時間は評価1回が約4倍（44 → 200問）。実装量は小（`eval/` のデータ追加と指標追加）。**最大のコストは人間の注釈工数** — 106〜156問の作成＋全問の証拠スパン注釈。ただし 14編・104万字の閉じたコーパスなので一回限りで、以後恒久的に効く |

### ② 【高】再ランクを既定 on にし、`ruri-v3-reranker-310m` の却下を再検証する

| 項目 | 内容 |
|---|---|
| **根拠** | 2つある。**(a) 既定 off の是正**: 02R の実測で再ランクは +5pt（0.900 → 0.950）。`rerank_enabled=False` のままでは既定構成がこれを捨てている。02R §9 自身が「GPU化で0.1〜0.2s/q見込み、既定 on に昇格」と書いている。**(b) ruri_rr 却下の再検証**: 公開ベンチマークは真逆を指している。**JQaRA（1,667問×候補100件）で ruri-v3-reranker-310m が nDCG@10 0.8688、bge-reranker-v2-m3 が 0.6730 — 19.6ポイント差**（モデルカード）。ELYZA が独立に追認（2026-03-03、同じ JQaRA で ruri-v3 0.869 対 Qwen3-Reranker-8B 0.700 対 jina-reranker-v3 0.643、L4 GPU でレイテンシ ruri-v3 0.881秒 対 Qwen3-8B 4.808秒）。しかもパラメータは **315M 対 568M で半分**、ライセンスは Apache 2.0。それに対して本プロジェクトの却下根拠は **R@5 で 0.875 対 0.900 = 1問差**であり、§E-5 の MDE（ρ=0.9 で 3.92pt）では解像不能。**1,667問で19.6pt の差と、44問で1問の逆差 — 後者を信じる統計的理由はない** |
| **測定方法** | ① の拡大セット（150〜200問）で、`bge_rr` 対 `ruri_rr` を**対応つき**で再測定。指標は **recall@1 と MRR@5 を主**にする（再ランクが効くのは順序であり、recall@5 では見えない）。`spike/models.py` に両方とも既に登録済みなので追加実装は不要。あわせて **AB/BA の順序対応は不要**（cross-encoder は位置バイアスを持たない）だが、**プール（pool 20 / 50 / 100）との交互作用**は見ること（02R §9 で既に 20→50→100 を試しているので、その結果と突き合わせる） |
| **予想効果** | 再ランク既定 on は **測定済みの +5pt を取り戻す**（確実）。ruri_rr への切替は、JQaRA の 19.6pt 差が本コーパスで再現すれば **recall@1 / MRR の大幅改善**。ただし本コーパスで再現しない可能性も実在する（JQaRA は Wikipedia 400字チャンク、本コーパスは観光Markdown 800字で分布が違う。また 02R の D01/D02 のような固有名詞failure は疎ベクトルが既に解決済みで、再ランカーの出番が減っている） |
| **導入コスト** | **VRAM: ruri-v3-reranker-310m は 315M で fp16 約0.65GB — bge-reranker-v2-m3（568M、約1.2GB）より約0.55GB 軽くなる。** 24GB 制約に対しては純粋な改善。実行時間は ELYZA 実測で L4 で 0.881秒／T4 で約1秒、3090 Ti なら同等以下。最大系列長 8192（bge-m3 と同じ）。実装量はほぼゼロ（設定の文字列変更と `rerank_enabled` の既定変更） |

### ③ 【中】疎レイヤを `hotchpotch/japanese-splade-v2` と比較する

| 項目 | 内容 |
|---|---|
| **根拠** | 現構成の疎は bge-m3（2024-01、多言語汎用）の lexical weights。日本語専用に学習された japanese-splade-v2（**2024-12、0.1B、MIT**）は JMTEB 検索サブセットの Avg<512 で **0.7309**、Avg ALL で 0.7722 を出し、ruri-large（0.6826 / 0.7302）や multilingual-e5-large（0.6685 / 0.7098）を上回る（学習データに JMTEB を含めない条件で評価）。**この比較は本プロジェクトで未実施**。疎レイヤは 02R で単独最大の改善（+7.5pt）を出した層なので、ここの品質向上は効率が良い。加えて 2025-08 の arXiv:2508.01405 が報告した**「最弱リンク」現象 — 融合に混ぜた弱い経路が全体精度を実質的に劣化させる** — に照らし、疎経路を単独で測っておく価値がある |
| **測定方法** | ① の拡大セットで、**まず疎単独の recall@k を測る**（現状おそらく未測定。密単独 0.825 は測られているが疎単独は表にない）。次に bge-m3-sparse 対 japanese-splade-v2 を RRF 融合に差し替えて対応つき比較。注意点として、**japanese-splade-v2 の最大系列長は 512 トークン**であり、800字のチャンクは日本語で概ね 500〜800 トークンになるため**切り詰めが起きうる**。これは実測で確認が必要（切り詰めるなら不利になる可能性がある。bge-m3 は 8192 で余裕がある） |
| **予想効果** | 中程度。固有名詞・数値の経路が強化されるので、§D-1 の Opitz & Michail（2026-09）が指摘した「埋め込みは物理量を弱くモデル化し、文字列類似度に支配される」問題への直接の対策になる。観光コーパスは標高・所要時間・料金・路線番号に満ちているため、効く余地はある。**ただし 512トークン上限がボトルネックになるリスクを明示的に見積もるべき** |
| **導入コスト** | VRAM: 0.1B で約0.2GB — bge-m3（568M）を疎専用に常駐させているなら**むしろ軽くなる**。ただし密に ruri-v3、疎に japanese-splade-v2 を使うと bge-m3 を落とせるので、合計では約1GB の削減になりうる。実行時間はほぼ変わらない。実装量は小〜中（SPLADE の疎ベクトル生成は bge-m3 の lexical weights とインタフェースが異なるため、`catalog/knowledge_store.py` の疎インデックス部に分岐が必要） |

### ④ 【中】F02（兄弟チャンクに分かれた表）を階層 auto-merge で直す

| 項目 | 内容 |
|---|---|
| **根拠** | 02R §5 が残存失敗2問を特定しており、うち **F02「県別の面積内訳は？」は「正解の表の行が、同セクションの兄弟チャンクに分かれて5位圏外」= 唯一の本質的な取りこぼし**と自己診断されている。**これは 2025-09 の HiChunk（arXiv:2509.11552）の Auto-Merge がまさに狙う失敗モードである**（文書木を作り、検索時に兄弟リーフを統合する）。HiCBench の複数チャンク証拠密タスクで **Evidence Recall 72.95 → 80.65、Fact-Cov 60.87 → 66.36** を報告。重要な留保として、同論文は **GutenQA / OHRBench では「証拠の疎さにより手法間の差はほとんど見られなかった」**とも報告しており、44問セットでは測れない可能性が高い（→ ① が前提） |
| **測定方法** | 現構成は既に C4 のパンくず（編 > h1 > h2 …）を持っているので、**文書木は再構築不要で、親セクションIDで兄弟関係が引ける**。実装は「検索でヒットしたチャンクと同一親を持つ兄弟チャンクが規定数以上ヒットしたら、親セクション全体に差し替える」という auto-merge 規則。① の拡大セットのうち**多ホップ・編横断層と、表が絡む質問**を対象に、evidence recall / fact coverage で測る（recall@5 では見えない）。既に `search_knowledge` が「親セクション文脈付き」で返す実装（02R §7-2）があるので、その拡張になる |
| **予想効果** | F02 系（表の行分割、箇条書きの分割）に限定的だが確実。観光コーパスには料金表・時刻表・県別内訳のような表が多いと推測されるため、質問分布次第では見た目以上に効く。**一般的な質問には効かない**（HiChunk 自身が証拠の疎いセットでは差が出ないと報告） |
| **導入コスト** | **VRAM 0、追加モデル 0、LLM呼び出し 0。** HiChunk 本体はファインチューニングした Qwen3-4B で木を作るが、**本プロジェクトは Markdown の見出し構造という正解の木を既に持っているので、その部分は丸ごと不要**。実装量は小〜中（auto-merge 規則と、統合後の文脈予算管理）。なお 2026-09 の NavTree（arXiv:2610.06902）は「階層検索の利益は LLM生成要約ではなくナビゲーションから来る」「リーダーを揃えた抽象型RAPTOR再現は、インデックスコストゼロの NavTree に全予算で負ける」と報告しており、**RAPTOR 型の要約木を作る必要はない**ことを裏づける |

### ⑤ 【中】日本語の曖昧クエリ検出をループ制御に入れる

| 項目 | 内容 |
|---|---|
| **根拠** | **NLP2026 P2-8（2026-03、Acroquest）**: JDocQA の106問で、格要素を省略してクエリを曖昧にすると **Recall@1 が 53.8% → 34.0% に低下**。BCCWJ の統計で日本語の名詞句省略率は**主格 46.2%、対格 22.7%、与格 27.6%** — **曖昧さは日本語RAGの構造的性質**である。観光案内の対話（「料金は？」「どのくらいかかる？」）はまさにこれ。検出シグナルは **top-k 検索スコアの分散**と、**結果埋め込みの平均類似度と分散を組み合わせた Clarity 指標**で、いずれも**単独のLLM曖昧性判定を上回る**。ラベル不要・追加モデル不要 |
| **測定方法** | 既に `search_knowledge` が検索スコアを持っているので、スコア分散と Clarity を計算して返すのは軽微。① の拡大セットに**意図的に省略した曖昧クエリの層**を追加し、(a) 検出器の分離性能（ROC/AUC）、(b) 明確化質問に振り分けたときのエンドツーエンド回答正確性、を測る。注意: P2-8 自身が「『曖昧』と『回答不能／ドメイン外』の区別は未解決」と明記しており、`scope_note` との競合設計が必要 |
| **予想効果** | recall 系の指標はほぼ動かない。効くのは**エンドツーエンドの体験**（曖昧なまま答えて外すのではなく聞き返す）。観光案内という用途では価値が高い。定量化は ① のディストラクタ層と明確化層がないと不可能 |
| **導入コスト** | **VRAM 0、追加モデル 0。** 実装量は小（スコア統計の計算と、LangGraph ノードでの分岐）。閾値のチューニングに評価データが必要（→ ①） |

### ⑥ 【低・条件付き】後期相互作用（JaColBERTv2.5）を疎レイヤの代替として評価する

| 項目 | 内容 |
|---|---|
| **根拠** | 2026年に**理論的な追い風が最も強い方向**: ICLR 2026 の LIMIT で **GTE-ModernColBERT が recall@2 83.5**（密モデル最高 33.7、BM25 97.8）、2026-08 の arXiv:2608.21494 が単一ベクトルと multi-vector の**指数的分離**を証明、ECIR 2026 に専用ワークショップ新設。日本語では **JaColBERTv2.5**（arXiv:2407.20750、**2024-07**、査読版が『自然言語処理』32巻1号）が全日本語ベンチマーク平均 **0.752** で、**BGE-M3 の 0.714 に対し +5.32%**、110M パラメータ |
| **なぜ低優先か** | (a) **2024-07 のモデルで、JaColBERT v3 は存在しない**（2026年の日本語後期相互作用モデルは見つからなかった）。(b) 2026-06 の HAKARI-Bench の統一条件では、後期相互作用6モデルが**総合マクロ順位で上位密モデルを上回らなかった**。(c) 2026-06 の MPE は MLDR-en で **BGE-M3 multi-vector が 0.558** と、素朴な MaxP チャンク（0.758）にすら大きく負けると報告している（ただし BGE-M3 の multi-vector であり JaColBERT ではない）。(d) インデックスが文書あたり O(トークン数) ベクトルになり、1419チャンク × 平均800字でも索引が二桁膨らむ。(e) **現構成は疎ベクトルで既に固有名詞問題を解決している**（D01/D02）ので、後期相互作用が埋める穴が小さい |
| **測定方法** | ① の拡大セットで、(a) JaColBERTv2.5 単独、(b) ruri-v3 + JaColBERTv2.5 の RRF、(c) 現構成（ruri-v3 + bge-m3-sparse）を対応つき比較。**PyLate**（arXiv:2508.03555、2025-08）が現行の学習・検索ライブラリ |
| **予想効果** | 不確実。理論的には固有名詞・数値・レア語で強いはずだが、その穴は既に疎で埋まっている。**上振れするなら recall@1 と言い換えクエリ**。下振れの可能性も同程度にある |
| **導入コスト** | VRAM: 110M で約0.25GB と軽い。**本当のコストはインデックスと実装**: トークン単位ベクトルのストレージ（概算で現在の密インデックスの数十倍。ただし 1419チャンクなら絶対量は数百MB で収まる）、PyLate / ColBERT 系の検索経路の新規実装（中〜大）。ライセンスは要確認（JaColBERTv2.5 のモデルカードを本サーベイでは未確認） |

### 採用を推奨しない候補（検討した上で却下）

| 候補 | 却下理由 |
|---|---|
| **密ベクトルを jina-embeddings-v5-text-small に変更** | nano-BEIR-ja（2026-04）で nDCG@10 0.6152 と ruri-v3-310m（0.5788）を上回り、HAKARI-Bench でも密1位（64.93）だが、**ライセンスが CC BY-NC 4.0（非商用）**で本プロジェクトの制約を満たさない |
| **密ベクトルを Qwen3-Embedding に変更** | **JMTEB v2.0 に数値が存在しない**（40モデルの表に不在）。hotchpotch の旧JMTEB測定では Qwen3-Embedding-0.6B の Retrieval が 72.81 で ruri-v3-310m の 81.89 に大きく劣後。02R §3 でも 8B 級を検証済みで「多言語系は日本語検索で日本語特化に届かない」が本コーパスで再現している |
| **密ベクトルを sarashina-embedding-v2-1b に変更** | JMTEB v2.0 首位（76.38）だが **Sarashina Model NonCommercial License**。なお SB Intuitions の「Sarashina3 embedding」（2026-07）も同系ライセンスと推測され、本サーベイでは一次確認できていない |
| **late chunking の導入** | **§C-1 のとおり BGE-M3 では破滅的に失敗する**（nDCG@5 0.246 → 0.070、相対71%低下、ECIR 2025 workshop）。現構成の疎は bge-m3 由来。効く場合でも +0.006〜0.019 nDCG@5 で、contextual retrieval に負ける |
| **Contextual Retrieval（LLMでチャンクごとに文脈生成）** | §C-2 のとおり、プロトコルを揃えた追試では contextual 0.317 対 late chunking 0.309 nDCG@5 で **+0.008 しかなく、利得の大半はランク融合と再ランカー由来**（著者が明記）。さらに **arXiv:2608.00824 が、見出しパンくず自体が「LLM呼び出しゼロの contextual retrieval」であると位置づけている** — 現構成は既にその恩恵を受けている。LLM をインデックスのループに入れる再現性コスト（生成文言が実行ごとに変わる）も払う価値がない |
| **semantic chunking への変更** | Findings of NAACL 2025 と arXiv:2606.00881（2026-05）が揃って「計算コストに見合わない」と結論。02R も C1/C5/C5N を試して C4 が最良と判定済み |
| **生成検索（DSI / SEAL 系）** | §A-5。識別子曖昧性で LIMIT-H で R@2 が 33.7〜35.8% 低下、再現性も未解決（ReDSI、2026-09）。観光コーパスは意味的に近い固有名詞（獅子ヶ鼻湿原・胴腹滝・出壺…）が多く、識別子曖昧性が直撃する |
| **GraphRAG への移行** | タスク依存で、単一ホップの事実照合では素のRAGが優位という整理（ただし一次情報の数値は未確認）。インデックスコストが一桁高い。**本リポジトリには既に `docs/09_gazetteer_survey.md` があり、固有名詞の正規化・異表記吸収という的を絞った対策の方がコスト対効果が高い** |
| **LLM-as-reranker（ローカル）** | NLP2026 P2-17 の実測で、ローカル Qwen3-8B listwise は nDCG@10 67.20 を**クエリあたり91秒**で達成 — 315M cross-encoder に対し3桁遅く、日本語では日本語専用 cross-encoder に負ける。ELYZA（2026-03）も「高トラフィックには cross-encoder、低・不確実な量にのみ LLM API」と結論 |
| **Qwen3-Reranker-4B への切替** | 02R §9 で既に測定済み（R@1 0.60 / MRR 0.751 で top-1 最強だが R@5 で bge_rr に届かず、2.8秒/クエリ、+8GB VRAM）。②（ruri_rr、0.65GB、0.9秒）を先に試す方が合理的 |
| **長文脈への丸投げ** | §A-7。104万字は 24GB のローカル実行で物理的に不可能。仮に可能でも「正答率 +7.7pt に対しトークン26倍」（arXiv:2606.20898、2026-06）で、Context Rot は113kトークンで既に全モデル劣化を示す |
| **Matryoshka / 量子化** | 1419チャンクでは 768次元 fp32 でもインデックスは約1MB。**何も買わない** |
| **エイリアス展開の再挑戦** | 02R §4 で寄与ゼロを2回確認済み（表記ゆれ失敗は綴りではなく意味表現の問題で、疎ベクトルが直接解決した） |
| **エージェントによるクエリ分解・多段検索** | **arXiv:2606.08577（Findings of EMNLP 2026、2026-06）が、検索段での分解は nDCG@10 を 1.6〜4.3pt 下げる（意味的希釈）と測定**。分解は再ランク段に置くべき（+3.9〜7.6pt）。なお同論文の再ランカー別の利得は bge-reranker-v2-m3 +3.9pt、Qwen3-Reranker-0.6B +7.6pt |

### 4.1 推奨する実施順序

1. **①（評価セット拡大）を単独で先に完了させる。** これなしでは ②〜⑥ の判定ができない。現に ruri_rr の却下が1問差で行われている。
2. **②（再ランク既定 on ＋ ruri_rr 再検証）。** VRAM が減り、実装量がほぼゼロで、公開ベンチマークの差が19.6ptと大きい。期待値が最も高い。
3. **④（兄弟 auto-merge）と ⑤（曖昧クエリ検出）を並行。** どちらも追加モデル 0・VRAM 0 で、既存の構造情報と検索スコアを使うだけ。
4. **③（japanese-splade-v2）。** 512トークン上限の確認が前提。
5. **⑥（JaColBERTv2.5）は ①〜④ の後、まだ改善余地がある場合のみ。**

### 4.2 本サーベイで見つからなかったもの（明記）

- 2025〜2026年に**ハイブリッド検索の有効性を否定した研究**。探した範囲（arXiv 2025-08〜2026-09、ICLR/EMNLP 2026、SIGIR系、企業研究ブログ）では**存在しない**。
- **EntityQuestions が2026年の新しいモデルで解決したと主張する論文**。見つからなかった。固有名詞に対する密ベクトルの弱点は2026年時点で未解決。
- **ruri-v4 / cl-nagoya の ruri-v3 以降のリリース**。存在しない（HF API で確認、最新は 2025-04-09）。
- **JaColBERT v3 / 2026年の日本語後期相互作用モデル**。見つからなかった。
- **2025〜2026年の日本語学習済みスパースの後継**（japanese-splade-v2 は 2024-12）。見つからなかった。
- **日本語のチャンクサイズを文字 vs トークンで測定した学術研究**。anlp.jp / arXiv / ACL Anthology を探索したが**存在しない**。日本語圏で流布する数値はすべて商業ブログ由来で再現可能なプロトコルがない。**本プロジェクトのコーパスで安価に実施でき、公表価値のある実験である。**
- **JQaRA / JaCWIR を置き換える新しい汎用日本語RAG検索ベンチマーク**（2025〜2026）。見つからなかった（JFWIR 2025-06 は学習データ、JMTEB-lite 2026-05 は既存セットの高速ハーネス）。
- **Rakuten / CyberAgent / LINE・LY / Stockmark の2025年後半〜2026年の日本語埋め込みモデル**。見つからなかった。
- **Ragas の現行バージョン番号・リリース日**。ドキュメントに記載なし。
- **Anthropic の Contextual Retrieval 35%/49%/67% のプロトコル一致の学術的追試**。存在しない。

### 4.3 引用してはならない流布情報（確認の結果、誤りまたは出典なし）

- 「Vectara 2026年2月のベンチマーク、学術論文50本、固定512字 69% vs semantic 54%、semantic断片が平均43トークン、min_chunk_size=150 で解決」 → **実ページは 2024-11-19 公開で、BEIR + RAGBench・各100クエリ・stella_en_1.5B_v5 を使い F1@5 をグラフでのみ報告。これらの数値は存在しない。**
- 「Anthropic の contextualization はインデックスが約120倍遅い」 → **一次情報が見つからない。**
- 「RAGAS faithfulness が金融QAで83.5%の null を返した」 → **ベンダーブログのみ。未確認。**
- ハイブリッド融合の per-model デルタ（Octen-8B +0.0152 / Llama-Embed-Nemotron-8B +0.0021 など） → **一次情報で確認できなかった。** 確認できたのは arXiv:2605.24297（2026-05）の「22モデル全てが in/out-of-domain 間に 55〜65% のギャップを持ち、BM25-密ハイブリッド融合では緩和できない」という記述のみ。
- 「voyage-4-large が RTEB のホスト型モデル1位」 → **二次ブログのみ。Voyage / HF の一次ページで未確認。**
- EncouRAGe について「再ランカー比率を上げると最大10%性能が上がる」 → **アブストラクトの原文は「わずかな性能改善と、より高い応答レイテンシを観測した」**。10%の数値は本文の ablation に由来する可能性があるが未確認。

---

## 5. 参考文献一覧（公開年月つき）

公開年月は arXiv の投稿月、ブログ・モデルカードの公開日、学会の開催月を用いた。**査読状況を明記する**（2026年の資料は査読前プレプリントが多く、数値の重みが異なるため）。本サーベイでは全件 WebFetch で実ページを開いて記述を確認した。アブストラクトのみ確認・本文未確認のものはその旨を記した。

### 5.1 検索アーキテクチャ全般・理論（A, D）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 1 | Weller, Boratko, Naim, Lee, "On the Theoretical Limitations of Embedding-Based Retrieval"（LIMIT） | 2025-08 | **ICLR 2026 採択** | https://arxiv.org/abs/2508.21038 |
| 2 | Agarwal, Agrawal, Basu, Garg, Shiragur, "Retrieval Needs Multivectors: An Exponential Separation" | 2026-08 | プレプリント | https://arxiv.org/abs/2608.21494 |
| 3 | Tateno (hotchpotch), "HAKARI-Bench: A Lightweight Benchmark for Comparing Retrieval Architectures and Efficiency Settings under Unified Conditions" | 2026-06 | プレプリント（MIT） | https://arxiv.org/abs/2606.22778 |
| 4 | Akarsu, Karaman, Mierbach, "From BM25 to Corrective RAG: Benchmarking Retrieval Strategies for Text-and-Table Documents" | 2026-04 | プレプリント | https://arxiv.org/abs/2604.01733 |
| 5 | Wang, Tan, Gao, Jin, Zhang, Ke, Xu, Zhu, "Balancing the Blend: An Experimental Analysis of Trade-offs in Hybrid Search" | 2025-08（v2 2025-11） | プレプリント | https://arxiv.org/abs/2508.01405 |
| 6 | Zhang, "Exact Adaptive Hybrid Retrieval Without Fixed Top-L Cutoffs"（EAHR） | 2026-08 | プレプリント | https://arxiv.org/abs/2608.07152 |
| 7 | Zhang, "Top-K Is Not a Budget for Hybrid Retrieval"（DiBud） | 2026-09 | プレプリント | https://arxiv.org/abs/2609.15143 |
| 8 | Steffens, "vstash: Local-First Hybrid Retrieval with Adaptive Fusion for LLM Agents" | 2026-04 | プレプリント | https://arxiv.org/abs/2604.15484 |
| 9 | Shah, Badhe, Kathrotia, "Taxonomy of the Retrieval System Framework: Pitfalls and Paradigms" | 2026-01 | プレプリント | https://arxiv.org/abs/2601.20131 |
| 10 | Clavié, Lee, Shakir, Kato, "Latent Terms: Dense Retrievers Contain Trivially Extractable BM25-ready Zipfian Vocabularies" | 2026-05 | プレプリント | https://arxiv.org/abs/2605.29384 |
| 11 | Opitz, Michail, "Embedding Models Measure in Peculiar Ways" | 2026-09 | プレプリント | https://arxiv.org/abs/2609.20821 |
| 12 | Yousefiramandi, Cooney, "Benchmarking Patent Embeddings: A Multi-Task Evaluation of 22 Models Across Retrieval, Classification, and Clustering" | 2026-05 | プレプリント | https://arxiv.org/abs/2605.24297 |
| 13 | Sciavolino, Zhong, Lee, Chen, "Simple Entity-Centric Questions Challenge Dense Retrievers"（EntityQuestions） | 2021-09 | **EMNLP 2021** | https://arxiv.org/abs/2109.08535 |
| 14 | Rao, Alipour, Pendar, "Rethinking Hybrid Retrieval: When Small Embeddings and LLM Re-ranking Beat Bigger Models" | 2025-05 | プレプリント | https://arxiv.org/abs/2506.00049 |
| 15 | 二宮貫（FP16）「【2026年版】日本語RAGのEmbeddingモデル、結局どれが最強なのか？6構成で2000問ベンチマークした」 | 2026-02-12 | 実務者報告（非査読） | https://zenn.dev/fp16/articles/aa48dcae23974e |

### 5.2 後期相互作用 / multi-vector（A-3）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 16 | Clavié, "JaColBERTv2.5: Optimising Multi-Vector Retrievers to Create State-of-the-Art Japanese Retrievers with Constrained Resources" | 2024-07 | **『自然言語処理』32巻1号に査読版掲載** | https://arxiv.org/abs/2407.20750 / https://www.jstage.jst.go.jp/article/jnlp/32/1/32_176/_pdf |
| 17 | Takehi, Clavié, Lee, Shakir, "Fantastic (small) Retrievers and How to Train Them: mxbai-edge-colbert-v0 Tech Report" | 2025-10 | プレプリント | https://arxiv.org/abs/2510.14880 |
| 18 | "LIR: The First Workshop on Late Interaction and Multi Vector Retrieval @ ECIR 2026" | 2025-11 | ワークショップ提案（**PDF本文は抽出不能で未確認**） | https://arxiv.org/abs/2511.00444 |
| 19 | Yu, Ma, Zhuang, Xu, Gao, Zhang, Lin, "Improving Long-Context Retrieval with Multi-Prefix Embedding"（MPE） | 2026-06 | プレプリント | https://arxiv.org/abs/2606.23642 |
| 20 | PyLate（後期相互作用の学習・検索ライブラリ） | 2025-08 | **検索レベルのみ・未読** | https://arxiv.org/abs/2508.03555 |

### 5.3 学習済みスパース（A-4）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 21 | hotchpotch/japanese-splade-v2 モデルカード（0.1B、MIT） | 2024-12-19 | モデルカード | https://huggingface.co/hotchpotch/japanese-splade-v2 / https://secon.dev/entry/2024/12/19/100000-japanese-splade-v2-release/ |
| 22 | Mistral-SPLADE / Echo-Mistral-SPLADE | 2024-08 | プレプリント（**本文未確認**） | https://arxiv.org/abs/2408.11119 |
| 23 | "Effective Inference-Free Retrieval for Learned Sparse Representations"（Li-LSR） | 2025-05 | **SIGIR 2025**（**本文未確認・数値はスニペット由来**） | https://arxiv.org/abs/2505.01452 |
| 24 | Velev, Spitz, "A Systematic Multi-Domain Evaluation of Document Retrievers" | 2026-09-24 | プレプリント | https://arxiv.org/abs/2609.29455 |

### 5.4 生成検索（A-5）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 25 | Bracher, Vakulenko, "Generative Retrieval Overcomes Limitations of Dense Retrieval but Struggles with Identifier Ambiguity" | 2026-04 | プレプリント | https://arxiv.org/abs/2604.05764 |
| 26 | Nicolas, Randrianarivo, Sébillot, Corro, "ReDSI: Addressing the Reproducibility and Evaluation Consistency of Differentiable Search Indexing for Document Retrieval" | 2026-09 | プレプリント | https://arxiv.org/abs/2609.08860 |
| 27 | "Does Generative Retrieval Overcome the Limitations of Dense Retrieval?" | 2025-09 | プレプリント（**未読・存在のみ**） | https://arxiv.org/abs/2509.22116 |

### 5.5 Agentic retrieval（A-6）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 28 | Ferrazzi, Cvjeticanin, Piraccini, Giannuzzi, "Is Agentic RAG worth it? An experimental comparison of RAG approaches" | 2026-01 | プレプリント（**結果表はPDF圧縮ストリーム内で抽出不能・数値未確認**） | https://arxiv.org/abs/2601.07711 |
| 29 | Hsu, Yang, Lin, "Rethinking Agentic Search with Pi-Serini: Is Lexical Retrieval Sufficient?" | 2026-05 | プレプリント | https://arxiv.org/abs/2605.10848 |
| 30 | Li, Zhang, Wei, Lu, Nie ほか, "Beyond Semantic Similarity: Rethinking Retrieval for Agentic Search via Direct Corpus Interaction"（DCI） | 2026-05 | プレプリント | https://arxiv.org/abs/2605.05242 |
| 31 | Yin, Lu, Qi, Shen, "When Should Queries Be Decomposed? A Stage-Aware Study of Query Decomposition for Multi-Condition Retrieval" | 2026-06 | **Findings of EMNLP 2026** | https://arxiv.org/abs/2606.08577 |
| 32 | Jin ほか, "Search-R1: Training LLMs to Reason and Leverage Search Engines with Reinforcement Learning" | 2025-03 | プレプリント（**本文未確認・文脈提示のみ**） | https://arxiv.org/abs/2503.09516 |

### 5.6 長文脈 vs 検索（A-7）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 33 | Hong, Troynikov, Huber（Chroma Research）, "Context Rot: Evaluating LLM Performance Degradation with Increasing Input Tokens" | 2025-07-14 | 企業研究レポート | https://www.trychroma.com/research/context-rot |
| 34 | Hamilton, Singh, Wise, Yousif, Carvalho, Shan, Mayyas, Cavuoto, Megahed, "The Token Tax of Epistemic Accuracy: Comparing RAG and Long-Context Architectures for Document-Grounded Generative AI Applications" | 2026-06 | プレプリント | https://arxiv.org/abs/2606.20898 |
| 35 | Gollapudi, Gupta, Singhal, Min, "Can Language Models Actually Retrieve In-Context? Drowning in Documents at Million Token Scale" | 2026-07 | プレプリント | https://arxiv.org/abs/2607.01538 |

### 5.7 GraphRAG（A-8）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 36 | Xiao, Dong, Zhou, Dong, Zhang, Yin, Sun, Huang, "GraphRAG-Bench: Challenging Domain-Specific Reasoning for Evaluating Graph Retrieval-Augmented Generation" | 2025-06 | プレプリント（**数値は抽出できず未確認**） | https://arxiv.org/abs/2506.02404 |

### 5.8 埋め込みモデル・ベンチマーク（B）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 37 | Li, Ohagi, Ri, Fukuchi, Shibata, Kawahara, "JMTEB and JMTEB-lite: Japanese Massive Text Embedding Benchmark and Its Lightweight Version" | 2026-05 | **LREC 2026**（pp. 7423–7434） | https://aclanthology.org/2026.lrec-1.588/ |
| 38 | Enevoldsen ほか, "MMTEB: Massive Multilingual Text Embedding Benchmark" | 2025-05 | **ICLR 2025** | （JMTEB 論文 §2 経由で確認） |
| 39 | Liu, Enevoldsen, Solomatin, Chung, Aarsen, "RTEB: A New Standard for Retrieval Evaluation" | 2025-10-01 | HF ブログ＋リポジトリ | https://huggingface.co/blog/rteb / https://github.com/embedding-benchmark/rteb |
| 40 | MTEB issue #5492「MTEB 訓練スプリットでの学習は許容されるか」（未解決。Nils Reimers の2024-12の発言を引用） | 2026-09-19 起票 | GitHub issue | https://github.com/embeddings-benchmark/mteb/issues/5492 |
| 41 | 塚越駿, 笹野遼平「Ruri：日本語に特化した汎用テキスト埋め込みモデル」 | 2026-06-15 | **『自然言語処理』33巻2号（査読付）** | https://www.jstage.jst.go.jp/article/jnlp/33/2/33_591/_pdf |
| 42 | cl-nagoya/ruri-v3-310m モデルカード（315M、768次元、8192文脈、Apache 2.0、2025-04-09 作成） | 2025-04 | モデルカード | https://huggingface.co/cl-nagoya/ruri-v3-310m |
| 43 | nvidia/nemotron-3-embed-1b-bf16 モデルカード／NVIDIA「Nemotron-3-Embed wins RTEB」 | 2026-07-16 | モデルカード＋企業ブログ | https://huggingface.co/blog/nvidia/nemotron-3-embed-wins-rteb |
| 44 | Akram, Sturua, Havriushenko, Herreros, Günther, Werk, Xiao, "jina-embeddings-v5"（**CC BY-NC 4.0 = 非商用**） | 2026-02（v2 2026-04-28） | プレプリント | https://arxiv.org/abs/2602.15547 |
| 45 | hotchpotch「bekko-embedding-v1」（MIT、活性7.67M/24.93M）。著者が「日本語のみの用途なら ruri-v3 の方が小さく高性能」と明記 | 2026-07-29 | モデルカード＋ブログ | https://secon.dev/entry/2026/07/29/080000-bekko-embedding/ |
| 46 | hotchpotch「EmbeddingGemma-300m の日本語性能（旧JMTEB）」 | 2025-09-18 | ブログ（実務者計測） | https://secon.dev/entry/2025/09/18/100000-embedding-gemma300m/ |
| 47 | hotchpotch「Qwen3-Embedding の日本語性能（旧JMTEB）」 | 2025-06-11 | ブログ（実務者計測） | https://secon.dev/entry/2025/06/11/100000-qwen3-embedding-jmteb/ |
| 48 | Ahogrammer「日本語に対応した埋め込みモデルの検索性能を比較する（nano-BEIR-ja）」 | 2026-04-10 | ブログ（実務者計測） | https://hironsan.hatenablog.com/entry/benchmark-nano-beir-ja |
| 49 | Zhou ほか, "Beyond Content Relevance: Evaluating Instruction Following in Retrieval Models"（InfoSearch / SICR / WISE） | 2024-10（改訂 2025-03） | プレプリント | https://arxiv.org/abs/2410.23841 |
| 50 | Kostiuk, Enevoldsen, "One prompt is not enough: Instruction Sensitivity Undermines Embedding Model Evaluation" | 2026-05 | プレプリント | https://arxiv.org/abs/2605.22544 |
| 51 | Zhang, Chen, Liu, Zheng, "SMEC"（MRL の勾配分散・次元剪定時の情報劣化を修正） | 2025-10-14 | プレプリント | https://arxiv.org/abs/2510.12474 |
| 52 | Opitz, Michail（再掲 #11。埋め込みは物理量を弱くモデル化し文字列類似度に支配される） | 2026-09 | プレプリント | https://arxiv.org/abs/2609.20821 |

### 5.9 再ランカー（B-7）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 53 | cl-nagoya/ruri-v3-reranker-310m モデルカード（Apache 2.0、315M / 236M 非埋め込み、ModernBERT-Ja-310m 基盤、8192文脈。JQaRA nDCG@10 **86.9** 対 bge-reranker-v2-m3 **67.3**、JaCWIR MAP@10 95.4 対 93.4、MIRACL Recall@30 97.3 対 94.9） | 2025-04 | モデルカード | https://huggingface.co/cl-nagoya/ruri-v3-reranker-310m |
| 54 | hotchpotch/japanese-reranker-base-v2 モデルカード（v2系比較表。MIT） | 2025-06-23 | モデルカード | https://huggingface.co/hotchpotch/japanese-reranker-base-v2 |
| 55 | ELYZA「RAG の Reranker 比較」（JQaRA 1,667問×候補100件。ruri-v3-reranker-310m nDCG@10 **0.869**、Qwen3-Reranker-8B 0.700、japanese-bge-reranker-v2-m3-v1 0.692、jina-reranker-v3 0.643。L4 GPU レイテンシ 0.881秒 対 4.808秒） | 2026-03-03 | 企業技術ブログ | https://zenn.dev/elyza/articles/2642fd1b964fd2 |
| 56 | hotchpotch/open-provence-reranker-v1（再ランク＋文剪定の同時実行。MIT。MLDR-ja has-answer 77.71% → 83.13%、正例圧縮 80.98%） | 2025-10 | モデルカード | https://huggingface.co/hotchpotch/open-provence-reranker-v1 |
| 57 | Qwen Team, "Qwen3-Embedding / Qwen3-Reranker"（Apache 2.0、0.6B/4B/8B） | 2025-06-05 | プレプリント＋ブログ | https://arxiv.org/abs/2506.05176 / https://qwenlm.github.io/blog/qwen3-embedding/ |
| 58 | Jina AI, "jina-reranker-v3"（MIRACL では bge-reranker-v2-m3 の 69.32 が同表最高。**ライセンス記載を確認できず**） | 2025-10 | 企業ブログ＋プレプリント | https://arxiv.org/abs/2509.25085 |
| 59 | mixedbread-ai/mxbai-rerank-base-v2 / large-v2（Apache 2.0） | 2025-06-04 | モデルカード | https://huggingface.co/mixedbread-ai/mxbai-rerank-base-v2 |
| 60 | Zhong ほか, "Querit-Reranker"（ラベル不要の分布適応。**日本語の内訳なし**） | 2026-06-17（改訂 2026-09-05） | プレプリント | https://arxiv.org/abs/2606.19037 |
| 61 | 沖本祐典, 中野佑哉, 官上大輔（LINEヤフー）「長文脈LLMによるゼロショット文書ランキングにおけるランキング手法とモデル規模が有効性・効率性に与える影響」**NLP2026 P2-17**（TREC-DL2019、英語。ローカル Qwen3-8B listwise は nDCG@10 67.20 を 91.22秒/クエリ） | 2026-03 | 年次大会予稿 | https://www.anlp.jp/proceedings/annual_meeting/2026/ |

### 5.10 チャンク戦略（C）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 62 | Günther, Mohr, Williams, Wang, Xiao, "Late Chunking: Contextual Chunk Embeddings Using Long-Context Embedding Models" | 2024-09（v3 2025-07） | **SIGIR 2025**（Jina の刊行物一覧による） | https://arxiv.org/abs/2409.04701 |
| 63 | Merola, Singh, "Reconstructing Context: Evaluating Advanced Chunking Strategies for Retrieval-Augmented Generation"（**BGE-M3 で late chunking が nDCG@5 0.246 → 0.070**） | 2025-04 | **ECIR 2025 ワークショップ（Springer LNCS）**。arXiv 版には査読前の注記あり | https://arxiv.org/abs/2504.19754 |
| 64 | Anthropic, "Introducing Contextual Retrieval"（検索失敗率 −35% / −49% / −67%、文書100万トークンあたり $1.02） | 2024-09 | 企業エンジニアリングブログ | https://www.anthropic.com/engineering/contextual-retrieval |
| 65 | Qu, Tu, Bao, "Is Semantic Chunking Worth the Computational Cost?" | 2024-10 / 2025-04 | **Findings of NAACL 2025** | https://aclanthology.org/2025.findings-naacl.114/ |
| 66 | Śmigielski, Rajkowski, Zbrocki, Bernacki-Janson, Kunicki, Godziszewska, Piasecki, Wojtasik, "Chunking Methods on Retrieval-Augmented Generation — Effectiveness Evaluation Against Computational Cost and Limitations"（9チャンカー×9データセット、**bge-m3 + bge-reranker-v2-m3**） | 2026-05-30 | プレプリント | https://arxiv.org/abs/2606.00881 |
| 67 | Shaukat, Adnan, Kuhn, "A Systematic Investigation of Document Chunking Strategies and Embedding Sensitivity"（36手法×5モデル×6ドメイン） | 2026-03 | プレプリント | https://arxiv.org/abs/2603.06976 |
| 68 | Chroma, "Evaluating Chunking Strategies for Retrieval"（トークン単位 recall/precision/IoU の方法論。**個別チャンカーの数値は未確認**） | 2024-07 | 企業研究レポート | https://research.trychroma.com/evaluating-chunking |
| 69 | Lu, Chen, Qiao, Sun, "HiChunk: Evaluating and Enhancing RAG with Hierarchical Chunking"（Auto-Merge。HiCBench T2 Evidence Recall 72.95 → 80.65。**証拠の疎いセットでは差が出ないと自ら報告**） | 2025-09（v2 2025-10） | プレプリント | https://arxiv.org/abs/2509.11552 |
| 70 | Jayraj, Goyal, Goyal, "Tree Navigation Without LLM Summaries: A Matched-Cost Study of Hierarchical Retrieval for Long-Document QA"（NavTree。**RAPTOR 型要約木のコスト一致の正当化が失われた**） | 2026-09-30 | プレプリント | https://arxiv.org/abs/2610.06902 |
| 71 | Yang, "Structure-Aware Semantic Chunking with Title-Chain Prefixes: A 1600-Query Evaluation and the Measurement Trap in Text-Transform Ablations"（**現構成とほぼ同一設計。MRR@5 +23.8%、top-1 の86.9%入れ替え、κ 0.45 → 0.04 の崩壊**） | 2026-08-01 | **単著プレプリント。自身の初期ドラフト数値を明示的に撤回** | https://arxiv.org/abs/2608.00824 |
| 72 | Bhat, Rudat, Spiekermann, Flores-Herr, "Rethinking Chunk Size For Long-Document Retrieval: A Multi-Dataset Analysis" | 2025-05 | プレプリント | https://arxiv.org/abs/2505.21700 |
| 73 | de Moura Júnior, Lelong, Blangero, "Adaptive Chunking: Optimizing Chunking-Method Selection for RAG"（RC/ICC/DCC/BI/SC の5内在指標。回答正確性 62〜64% → 72%） | 2026-03 | プレプリント | https://arxiv.org/abs/2603.25333 |
| 74 | Shin, Park, Park, Seo, Lim, "MultiDocFusion" | 2026-04 | **EMNLP 2025**（abs ページの記載） | https://arxiv.org/abs/2604.12352 |
| 75 | Yan ほか, "Visual Late Chunking / ColChunk" | 2026-04 | プレプリント | https://arxiv.org/abs/2604.10167 |
| 76 | Mortezaagha, Rahgozar, "Graph-Aware Late Chunking (GraLC-RAG)" | 2026-03 | プレプリント | https://arxiv.org/abs/2603.22633 |
| 77 | "Cross-Document Topic-Aligned Chunking for RAG"（CDTA） | 2026-01（投稿 2025-11） | **単著プレプリント。faithfulness は LLM 判定** | https://arxiv.org/abs/2601.05265 |
| 78 | 池松潤「RAG 時代の言語資源設計原理ー構造化テキストによる『参照可能性』の実証」**NLP2026 Q5-8**（構造化メタデータのみ Recall@10 59.0% 対 本文のみ 5.3%） | 2026-03 | 年次大会予稿。**PDF に「査読なし」の明記あり** | https://www.anlp.jp/proceedings/annual_meeting/2026/pdf_dir/Q5-8.pdf |
| 79 | BGE Landmark Embedding（チャンクフリー埋め込みの起源） | 2024-02 | プレプリント | https://arxiv.org/abs/2402.11573 |

### 5.11 評価方法（E）

| # | 文献 | 公開 | 査読 | URL |
|---|---|---|---|---|
| 80 | Dallaire, "Practical RAG Evaluation: A Rarity-Aware Set-Based Metric and Cost-Latency-Quality Trade-offs"（RA-nWG@K / PROC） | 2025-11 | プレプリント | https://arxiv.org/abs/2511.09545 |
| 81 | Ragas 公式ドキュメント「Available Metrics」（**バージョン番号・リリース日は記載なし**） | 2026-10 閲覧 | ドキュメント | https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/ |
| 82 | Saad-Falcon ほか, "ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems"（PPI。約150件の人間注釈で校正） | 2024-06 | **NAACL 2024** | https://aclanthology.org/2024.naacl-long.20.pdf |
| 83 | Ru ほか, "RAGChecker: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation"（**PDF未読。相関の主張はアブストラクト由来**） | 2024-12 | **NeurIPS 2024 D&B** | https://proceedings.neurips.cc/paper_files/paper/2024/file/27245589131d17368cccdfa990cbf16e-Paper-Datasets_and_Benchmarks_Track.pdf |
| 84 | Friel ほか, "RAGBench / TRACe"（10万例、5産業ドメイン） | 2024-07 | プレプリント | https://arxiv.org/abs/2407.11005 |
| 85 | Yang ほか, "CRAG: Comprehensive RAG Benchmark"（KDD Cup 2024。**閉じた静的コーパスには適用外**） | 2024 | **NeurIPS 2024 / KDD Cup 2024** | https://dl.acm.org/doi/10.5555/3737916.3738251 |
| 86 | Norman, Rivera, Hughes（UC Berkeley）, "Reliability without Validity: A Systematic, Large-Scale Evaluation of LLM-as-a-Judge Models Across Agreement, Consistency, and Bias"（21判定モデル / 約541,000判定。**MVVP**） | 2026-06 | プレプリント | https://arxiv.org/abs/2606.19544 |
| 87 | Kohli（Apple）, "Nine Judges, Two Effective Votes: Correlated Errors Undermine LLM Evaluation Panels"（**9判定者 → 実効2.18票**。PoLL の独立性前提を定量的に反証） | 2026-05 | プレプリント | https://arxiv.org/abs/2605.29800 |
| 88 | Mukherjee, Hamna, Bali, Sitaram, "The Geometry of LLM-as-Judge: Why Inter-LLM Consensus Is Not Human Alignment"（主観ルーブリックで人間一致の58〜66%。**検証可能タスクでは差が縮む**） | 2026-06（改訂 2026-09） | プレプリント | https://arxiv.org/abs/2606.03043 |
| 89 | Selvam, Ghosh, "Eval-Pair Matrix: Answer-Paired Meta-Evaluation of LLM Judges for Grounded RAG"（**grounded RAG では自己優先バイアスがほぼゼロ: −0.5pt, CI [−2.7,+1.7]**） | 2026-07 | プレプリント | https://arxiv.org/abs/2607.10626 |
| 90 | Brabant, "Evaluating RAG Metrics in Applied Contexts: An Experiment, Its Findings and Its Limitations"（**指標ごとの相関係数は抽出できず未引用**） | 2026-07 | プレプリント | https://arxiv.org/abs/2607.07302 |
| 91 | Kotawala（プリンストン大）, "Resolution Diagnostics for Paired LLM Evaluation"（**MDE / N\* / 解像度比 q**。Cohen 1988・G\*Power・R `pwr` が対応つき N\* を約2倍過小評価） | 2026-05-28 | プレプリント | https://arxiv.org/abs/2605.30315 |
| 92 | Arawjo, "How to Run Statistics over LLM Judges and Trust the Results: Calibrated Inference for Small-Sample AI Evaluation with `evalstats`"（**N<100 でブートストラップCIを推奨しない**。PPI 校正は25〜30件以上） | 2026-09 | プレプリント | https://arxiv.org/abs/2609.35815 |
| 93 | Strich, Scharfenberg, Biemann, Semmann, "EncouRAGe: Evaluating RAG Local, Fast, and Reliable"（**Hybrid BM25 が4データセット全てで最良。再ランクは「わずかな改善と高いレイテンシ」**） | 2025-10 | プレプリント | https://arxiv.org/abs/2511.04696 |
| 94 | 亀井遼平, 坂田将樹, 邊土名朝飛, 栗原健太郎, 乾健太郎「JHARS: RAG 設定における日本語 Hallucination 評価ベンチマークの構築と分析」**NLP2025 Q2-17**（450応答・文単位3注釈者。3/3一致 90.37%。**GPT-4o 検出器の F1 は 10.08〜17.07%**） | 2025-03 | 年次大会予稿。データは CC BY 4.0 | https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/Q2-17.pdf / https://github.com/cl-tohoku/JHARS |
| 95 | hotchpotch/JQaRA（1,667テスト問×候補100件。Wikipedia を**最大400文字**でチャンク。主要指標 nDCG@10。**2025〜2026年の更新なし**） | 2023-04 データ基準 | データセット | https://github.com/hotchpotch/JQaRA |
| 96 | hotchpotch「JFWIR: Japanese FineWeb Information Retrieval」（約6,400万ペア、ODC-By v1.0。**学習**資源。JaCWIR 0.9339 → 0.9586） | 2025-06 | ブログ＋データセット | https://secon.dev/entry/2025/06/19/100000-jfwir-japanese-fineweb-ir/ |
| 97 | 佐々木峻, 山本大輝（Acroquest）「日本語RAG検索における省略由来の曖昧クエリ検知」**NLP2026 P2-8**（JDocQA 106問。**Recall@1 53.8% → 34.0%**。BCCWJ の省略率 主格46.2% / 対格22.7% / 与格27.6%） | 2026-03 | 年次大会予稿 | https://www.anlp.jp/proceedings/annual_meeting/2026/pdf_dir/P2-8.pdf |
| 98 | You, Yu, Zhang, "AgenticRAGTracer: A Hop-Aware Benchmark for Diagnosing Multi-Step Retrieval Reasoning in Agentic RAG"（**GPT-5 が最難部分で 22.6% EM**。ベンチマークは主にLLMで自動構築） | 2026-02（改訂 2026-07） | プレプリント | https://arxiv.org/abs/2602.19127 |
| 99 | Shams, "LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic RAG"（**groundedness のみの評価は古い証拠・誤セッション証拠の下で偽陽性を生む**） | 2026-07 | **単著プレプリント** | https://arxiv.org/abs/2607.27353 |
| 100 | Vectara, "Is Semantic Chunking Worth the Computational Cost?"（**流布している「2026年2月・69% vs 54%」等の数値が存在しないことを確認するために参照**） | **2024-11-19** | 企業ブログ | https://www.vectara.com/blog/is-semantic-chunking-worth-the-computational-cost |

### 5.12 本リポジトリ内の関連ドキュメント

| 文献 | 内容 |
|---|---|
| `docs/02R_retrieval_results.md` | 検索方式の実測結果。段3の表（密のみ 0.825 → ＋疎 0.900 → ＋疎＋bge_rr 0.950）、`ruri_rr` の却下、Qwen3-Reranker 0.6B/4B/8B の比較、残存失敗2問（C01・F02）の診断 |
| `docs/03_tools_and_eval.md` | ツール定義とターン状態（`ToolContext`）、評価手順 |
| `docs/08_eval_report.md` | フェーズ8 最終評価報告。「検索側は recall@5=0.95（02R）」「再ランク（既定off）」 |
| `docs/09_gazetteer_survey.md` | gazetteer / entity-linking の先行研究サーベイ（出典96本）。§D の固有名詞問題への対策の設計根拠 |
| `backend/app/core/settings.py` | `rerank_enabled = False`、`rrf_k = 60`、`chunk_target_chars = 800`、`top_k_default = 5`、`top_k_retry = 3`、`rerank_pool = 20` |
| `spike/models.py` | `"ruri_rr": "cl-nagoya/ruri-v3-reranker-310m"`、`"bge_rr": "BAAI/bge-reranker-v2-m3"` |
