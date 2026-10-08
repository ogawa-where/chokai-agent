# 固有名詞リスト（gazetteer／辞書）を使った検索・RAG — 先行研究と実装事例サーベイ

- 作成: 2026-10-08
- 目的: 「ベクトル検索を使わず、LLMに言い換え語を生成させて grep で掴む」方式（Agentic Search 寄り）の実現可能性検討のうち、**閉じたドメインの固有名詞リストを事前に作って活用する**という仮説の裏取り
- 関連: `02R_retrieval_results.md`（現行検索の実測）／`03_tools_and_eval.md`（`grep_knowledge` 仕様）／`spike/aliases.json`（30キー43別称）／`eval/retrieval_eval_set.jsonl`（44問）
- 出典規律: WebSearch で探し、**WebFetch で実ページ・実PDFを開いて確認**した記述のみを書いた。確認できなかったものは「確認できず」と明記。見つからなかったカテゴリは §B.4 に列挙した

---

## 1. 要約

この発想には確立した名前が複数あり、層ごとに別物である。(a) 語を見つける層は **Gazetteer-based / Dictionary-based NER**（辞書マッチ＝Aho–Corasick・トライ・最長一致）、(b) 見つけた語を一意のIDに繋ぐ層は **Entity Linking**（その入口が surface form / alias table による **Mention Detection・Candidate Generation**）、(c) 検索に効かせる層は **Query Expansion の統制語彙**（synonym map、Elasticsearch/Solr の synonym graph filter、kuromoji/Sudachi の user dictionary）と **entity-centric / entity-aware retrieval**（GraphRAG の entity extraction、SlimRAG、ELERAG）である。地名に限った原義は **gazetteer（地名辞典）＝geoparsing の toponym recognition/resolution** で、本プロジェクトの対象（滝・湧水・登山口）はまさにこの領域にあたる。

**効く対象**は明確で、①固有名詞の分割崩れ・表記ゆれによる0件ヒット（楽天: NER Recall 32.9%→53.4%、エムスリー: ヒット0件→791件）、②固有名詞中心の質問で dense 検索が壊れる現象（EntityQuestions: DPR 49.7 vs BM25 72.0、22.3pt差）、③閉じたドメインでの entity-aware 再ランク（ELERAG: 専門ドメインで EM 0.522→0.565、ただし一般ドメインでは cross-encoder に負ける）。

**効かない対象**も明確で、①固有名詞を含まない概念質問、②どの文書が正本かという選択問題、③そして**固有名詞が広く分布する閉じたコーパスでは「固有名詞」自体が選択的でない**（本コーパスは「鳥海山」が全7,291行中901行＝12%に出現。辞書は選択性の指標を持たないと grep のランキング不在を解決しない）。さらに現行システムでは**エイリアス展開は密＋疎ハイブリッドに対して効果ゼロが既に実測されている**（02R §4）。よって本サーベイの結論は「ベクトル検索の代替としては不成立、`grep_knowledge` の前処理（表記正規化＋編ルーティング）としては明確に有効」である。

---

## 2. A. 技術の名前と系譜

### A-1. Gazetteer — 原義は地名辞典、geoparsing の中核資源

「gazetteer」は地理情報分野の用語で、地名文字列と空間座標・種別を対応づけた辞典を指す。geoparsing は **toponym recognition（地名の検出）＋ toponym resolution（どの地点か決める曖昧性解消）** の2段構成で、初期研究は recognition に gazetteer 照合と文法規則を使い、resolution には人口最大・面積最大といったヒューリスティクスや共起・文脈を使う（EUPEG, Wang & Hu 2019, arXiv:2007.04524 / Toponym Extraction and Disambiguation survey）。

本プロジェクトに直結する知見として、**「GeoNames のような広域 gazetteer より、地域を限定した local gazetteer のほうが地名の曖昧性を減らし、細粒度の空間範囲を表現できる」**という指摘がある（検索結果経由で確認。原文PDF joiv.org は HTTP 403 で開けなかったため、この一文は二次確認にとどまる）。閉じたドメインで固有名詞リストを自前で作るという本件の仮説は、geoparsing 分野では「local gazetteer」として既に定番の設計である。

- https://arxiv.org/abs/2007.04524 （EUPEG: geoparser ベンチマーク基盤。アブストラクトのみ確認。geoparsing の内部構成は本文未確認）

### A-2. Dictionary-based / Lexicon-based NER と辞書マッチの実装

辞書マッチの古典的実装は **Aho–Corasick 法**。原論文は Alfred V. Aho, Margaret J. Corasick, "Efficient string matching: an aid to bibliographic search", *Communications of the ACM* 18(6):333–340, 1975。有限個のキーワード全出現を**テキスト1パス**で見つける有限状態機械を構成する手法で、原論文自身が「図書館の書誌検索プログラムの速度を5〜10倍改善した」と報告している（ACM DL 本体は 403 で開けず、書誌事項と要旨は検索結果で確認）。実装上は**トライ木＋failure link**、照合方針は **multi-token の最長一致（longest match）** と **single-token 照合**の2系統がある。

辞書マッチの効果と限界を**同じ論文内で定量化している最良の資料**が生物医学 NER の JensenLab tagger の研究（Bioinformatics 40(Suppl 2), ECCB 2024）。

| 実体型 | 辞書のみ（人手ブロックリスト）の Precision | 自動ブロックリスト追加後 |
|---|---|---|
| 遺伝子・遺伝子産物 | 89.8% | +7.8pt（Recall −1.1pt） |
| 化学物質 | 76.2% | +8.9pt（Recall −0.6pt） |
| 疾患 | 98.4% | +1.4pt（Recall −0.6pt） |
| 種 | 88.4% | +3.4pt（Recall −0.3pt） |
| 平均 | 88.2% | **+5.4pt（Recall −0.6pt）** |

ブロックリストは 148,143 名 → 350,862 名へ倍増した。誤爆の実例は "wingless"（タンパク質名か昆虫の形容か）、"toy"（転写因子名か一般語か）。**辞書マッチの主要コストは「辞書を増やす」ことではなく「ブロックリストを保守する」こと**だと読める。

- https://academic.oup.com/bioinformatics/article/40/Supplement_2/ii45/7749086

ニューラル NER への gazetteer 併用の効果は**小さい**ことが複数論文で一致している。
- GazSelfAttn（Peshterliev et al. 2020, arXiv:2004.04060）: Wikidata から gazetteer を構成し self-attention で埋め込む。CoNLL-03 で **F1 92.34 → 92.86**、OntoNotes 5 で **89.11 → 89.32**。
- Song et al. 2020（arXiv:2003.03072）: Wikidata 由来の gazetteer 特徴を入力に足す。arXiv 版アブストラクトは「英語・中国語・ロシア語で性能向上」と述べるが**具体値は掲載なし**。検索結果には「F1 +0.52（p<0.001）」とあるが、本文を開いて確認できなかったため数値としては採らない。
- Chen et al. 2022, "Rethinking the Value of Gazetteer in Chinese NER"（NLPCC 2022、arXiv:2207.02802）: 「gazetteer は従来モデルが学習しにくい状況でこそ効く」「高品質な事前学習 lexeme 埋め込みの寄与が大きい」。※ACL 2022 ではなく NLPCC 2022。

つまり**「強い学習済みモデルに辞書を足す」利得は 0.2〜0.5pt オーダー**で、辞書が桁違いに効くのは「そもそもモデルがその語を知らない／分割を誤る」ケースに限られる。これは本プロジェクトの状況（bge-m3 疎ベクトルが既に字面一致を取れている）と照らして重要な予測を与える。

### A-3. Entity Linking / Mention Detection / Candidate Generation — alias table の正体

Entity Linking の標準パイプラインは **mention detection（spotter）→ candidate generation → entity disambiguation**。この第1段の最も一般的な実装が、**知識ベースのエイリアスと Wikipedia の人手情報（アンカーテキスト・記事タイトル・リダイレクト）から作った辞書を引く**ことである。この辞書のキーは **surface form（表層形、別名 name variant / alias）**、値は KB の実体ID。候補集合を小さく保つこの辞書が **alias table** と呼ばれる。

**`spike/aliases.json` は構造上まさにこの alias table である**（canonical → surface forms）。

- https://arxiv.org/abs/2006.00575 （Sevgili et al., Neural Entity Linking: A Survey）
- https://link.springer.com/content/pdf/10.1007/978-3-319-93935-3_5.pdf （Balog, *Entity-Oriented Search*, Chapter 5 Entity Linking）
- https://arxiv.org/pdf/1704.02788 （Entity Linking for Queries: mention detection → candidate generation → disambiguation の3段構成）

### A-4. Query Expansion の語彙資源（統制語彙・シソーラス）

2026年の包括サーベイ（Query Expansion in the Age of Pre-trained and Large Language Models, arXiv:2509.07794, ACM 刊、42ページ）が本件に直接答えている。QE を4軸で整理する枠組み（**どこで注入するか / コーパス根拠との結合 / 学習と整合 / 構造化知識の取り込み**）のうち、本件に関わる記述を原文から引く。

- 選択型（explicit）QE について: **"keeps the expansion vocabulary under control, is easy to constrain with domain ontologies or user profiles"** — 拡張語彙を統制でき、ドメインオントロジーで制約しやすい。
- §2.2.2「事前定義された知識資源を使う手法」: **"Domain ontologies (e.g., UMLS/MeSH in biomedicine; legal/tourism ontologies) enable precise, concept-level expansion with fewer sense conflicts."** — **tourism ontology が明示的に例示されている**。
- 同節のトレードオフ: **"Benefits are high precision and expert semantics; costs are curation/maintenance and domain dependence."**
- §4.4 は **KG-augmented Query Expansion** を独立章として扱い、KGQE（entity-aware text injection）、CL-KGQE、KAR、QSKG を分類する。
- 失敗モード: PRF は **"highly susceptible to topic drift because they treat documents as bags of co-occurring words"**、WordNet 拡張は短いクエリで語義判別の文脈が足りず **"can underperform stemming/bag-of-words"**、生成型 LLM 拡張は **"require safeguards (e.g., grounding, self-checks) to prevent hallucinated entities"**。
- 選択的発火の必要性: Exp4Fuse の結果から **"regressions on strong queries suggest selective invocation via query-quality predictors"** — すでに十分効いているクエリに拡張をかけると悪化しうる。

**ただし本サーベイは query-time 注入が主で、index-time 拡張（doc2query/docTTTTTquery 系）は実質扱っていない**（本文を開いて確認）。index-time と query-time の比較は §C-3 に検索エンジン側の資料でまとめた。

- https://arxiv.org/abs/2509.07794 ／ https://arxiv.org/html/2509.07794v2

### A-5. 検索エンジンの synonym filter と日本語形態素解析のユーザー辞書

**Elasticsearch `synonym_graph` token filter**（公式ドキュメント）:
- **"This token filter is designed to be used as part of a search analyzer only."** — 検索時アナライザ専用。インデックス時には通常の `synonym` filter を使う
- 事前条件の警告: **"Synonym sets must exist before they can be added to indices. If an index is created referencing a nonexistent synonym set, the index remains in a partially created and inoperable state."**
- `word_delimiter_graph` や `ngram` との併用はエラー。`stop` を synonym の前に置くとシノニム規則から停止語が消えて規則が壊れる。サーキットブレーカ発動時は index が red になる
- https://www.elastic.co/docs/reference/text-analysis/analysis-synonym-graph-tokenfilter

**Apache Solr Synonym Graph Filter**（公式リファレンス）:
- **"This filter maps single- or multi-token synonyms, producing a fully correct graph output."**
- **"If you use this filter during indexing, you must follow it with a Flatten Graph Filter to squash tokens on top of one another ... To get fully correct positional queries when your synonym replacements are multiple tokens, you should instead apply synonyms using this filter at query time."**
- https://solr.apache.org/guide/solr/latest/indexing-guide/filters.html

**Elasticsearch kuromoji tokenizer の `user_dictionary`**（公式ドキュメント）: 固有名詞の分割を明示的に指定する機構。CSV 形式は `<text>,<token 1> ... <token n>,<reading 1> ... <reading n>,<part-of-speech tag>`。公式例は `東京スカイツリー,東京 スカイツリー,トウキョウ スカイツリー,カスタム名詞`。ファイル指定（`user_dictionary`）とインライン指定（`user_dictionary_rules`）の2通り。`lenient` で重複エントリをエラーにするか選べる（既定 false）。
- https://www.elastic.co/docs/reference/elasticsearch/plugins/analysis-kuromoji-tokenizer

**Sudachi**（公式 README）: 本件の「表記ゆれ」に最も直接効く日本語資源。
- 分割単位3モード: **"A：選挙/管理/委員/会 B：選挙/管理/委員会 C：選挙管理委員会"**。**モードCが固有表現の単位**
- **正規化表記**の5分類（原文の例そのまま）: 送り仮名 `打込む → 打ち込む`／字種 `かつ丼 → カツ丼`／異体字 `附属 → 付属`／誤用 `シュミレーション → シミュレーション`／縮約 `ちゃあ → ては`
- 辞書3種: **"Small: includes only the vocabulary of UniDic" / "Core: includes basic vocabulary (default)" / "Full: includes miscellaneous proper nouns"**
- ユーザー辞書あり
- https://github.com/WorksApplications/Sudachi

### A-6. Knowledge Graph / Entity-centric retrieval、GraphRAG の entity extraction

**Microsoft GraphRAG**（公式ドキュメント）は、インデックス時に LLM で entity / relationship / claim を抽出し、Leiden 法でコミュニティ検出、階層的にコミュニティ要約を作る。entity extraction の方式が2つある。
- Standard: **"LLM is prompted to extract named entities and provide a description from each text unit."**
- FastGraphRAG: **"entities are noun phrases extracted using NLP libraries such as NLTK and spaCy. There is no description; the source text unit is used for this."**
- コスト: **"Standard GraphRAG provides a rich description of real-world entities and relationships, but is more expensive than FastGraphRAG"**、かつ **graph extraction が indexing コストの約75%**を占める。FastGraphRAG は安いが **"the graph tends to be quite a bit noisier"**
- https://microsoft.github.io/graphrag/index/methods/ ／ https://microsoft.github.io/graphrag/index/overview/

**→ 本件への含意**: GraphRAG で言う entity extraction は、ここで検討している「固有名詞リストの自動構築」とほぼ同じ作業である。ただし GraphRAG はそれをグラフとコミュニティ要約に発展させるのでコストが重い。**固有名詞リストだけ取り出して grep のガイドに使うのは、GraphRAG のコストの大半（75%）を払わずに entity 層だけを取る設計**にあたる。

### A-7. 2024〜2026 の RAG 文脈での entity-aware / structured retrieval

| 研究 | 年・会議 | 中身 | 本件への含意 |
|---|---|---|---|
| **EntityQuestions**（Sciavolino et al., EMNLP 2021, arXiv:2109.08535） | 2021 | Wikidata 由来の固有名詞中心質問で dense 検索が崩れることを示した | 本件の前提そのもの。§B-1 に数値 |
| **Entity Retrieval for Answering Entity-Centric Questions**（Shavarani & Sarkar, KnowledgeNLP@NAACL 2025） | 2025 | 質問–文書類似度ではなく**質問中の顕著な実体で検索文書を決める**手法。原文: "depends on the salient entities within the question to identify the retrieval documents"。"great potential of entity-driven methods for improving augmentation document retrieval in both accuracy and efficiency" | 「固有名詞で引く」を正面から定式化した最も近い先行研究。※PDF本文の表は取得できず、数値は未確認 |
| **SlimRAG**（arXiv:2506.17288, 2025） | 2025 | グラフを捨て、インデックス時に**実体→チャンクの表**だけを作る。クエリ時に実体を同定してチャンクを取得・採点。"semantic similarity does not imply semantic relevance" | **固有名詞リストを「実体→編／見出し」の逆引き表として持つ**という本件の設計案と同型。RITU（index token 利用効率）16.31 vs 56+ |
| **ELERAG**（arXiv:2512.05967, 2026） | 2026 | イタリア語の教育QA。spaCy NER → Wikidata entity linking → dense と entity overlap の2系列を RRF 融合 | §B-3 に数値。**閉じたドメインで勝ち、一般ドメインで cross-encoder に負ける**という本件に直結する結果 |
| **KPR**（Yamada et al., arXiv:2507.03922, 2025） | 2025 | context-entity attention 層と**後から更新できる実体埋め込み**を dense retriever に足す。英語 Wikipedia **720万実体**、BERT で [MASK] 置換して埋め込みを作る | 辞書を**モデル再学習なしで差し替えられる**設計。§B-1 に数値 |
| **Microsoft GraphRAG** | 2024– | §A-6 | — |

### A-8. 【重要】生成検索 × 完全一致の保証 — SEAL / FM-index

本件の「LLMに言い換え語を複数生成させて grep する」という発想は、**Autoregressive Search Engines: Generating Substrings as Document Identifiers**（Bevilacqua, Ottaviano, Lewis, Yih, Riedel, Petroni, NeurIPS 2022, arXiv:2204.10628）として既に定式化・実測されている。これは本サーベイで見つけた中で**最も直接的な先行研究**である。

- 仕組み: BART が文書識別子として **n-gram（部分文字列）を生成**し、**FM-index（圧縮全文部分文字列索引）で制約付きデコード**する。ar5iv 版本文で確認した機構は、ビームサーチの各ステップで接尾辞配列上の一致範囲を保持し、範囲が空になる継続トークンは **"tokens corresponding to unattested continuations are blocked by masking the logit to −∞"** でマスクする。これにより**コーパスに実在しない n-gram は生成されない**。次トークン候補の列挙は O(|V| log|V|)
- 効果（KILT, passage-level R-precision 平均）: **SEAL 54.5 / DPR 42.5 / BM25 33.1**
- 索引サイズ（Natural Questions, 約2,100万パッセージ）: **SEAL FM-index 8.8GB / DPR 埋め込み 64.6GB / BM25 (Lucene) 18.8GB / 平文 13.4GB** → DPR の約1/7.3、**GPU 不要**

**→ 本件への含意**: 「LLMが語を生成 → 完全一致で引く」は筋のある設計であり、しかも**ベクトル索引より小さく速い**という実測がある。ただし SEAL の成功の鍵は「生成語がコーパスに実在することを索引で強制している」点にある。LLM に自由に言い換えさせて grep する素朴な実装はこの保証を持たず、**0件ヒットを量産する**。固有名詞リストはこの保証を安価に与える手段（＝生成語を辞書に射影する）と位置づけられる。

---

## 3. B. 定量的な効果が報告されている事例

### B-1. 「固有名詞質問では dense が壊れる」の基準値

**EntityQuestions**（Sciavolino, Zhong, Lee, Chen, EMNLP 2021）— top-20 retrieval accuracy。

| 条件 | DPR | BM25 |
|---|---|---|
| EntityQuestions 全体（NQ 学習 DPR） | **49.7%** | **72.0%** |
| 「Where was [E] born?」 | 25.4% | 75.3% |
| 「Who is [E] married to?」 | 35.6% | 89.7% |
| 「What is the capital of [E]?」 | 77.3% | 90.6% |
| 複数データセット学習 DPR | 56.7% | — |

原因は **"dense retrievers can only generalize to common entities unless the question pattern is explicitly observed during training"**。データ拡張は効かず（特定関係は上がるが他でトレードオフ）、PAQ 学習の passage encoder ＋関係別 question encoder で 68.4%。
- https://aclanthology.org/2021.emnlp-main.496/ ／ https://ar5iv.labs.arxiv.org/html/2109.08535

**KPR**（Yamada et al. 2025）— 実体知識を後付け注入した場合の上限値（top-20 accuracy）。

| モデル | EntityQuestions | NQ | TriviaQA | 平均 |
|---|---|---|---|---|
| bge-base | 71.0 | 82.3 | 80.0 | 77.8 |
| KPR (bge-base) | **76.8** | 82.4 | 81.5 | 80.2 |

**EQ で +5.8pt、NQ ではほぼ横ばい（+0.1pt）**。実体知識は固有名詞質問にだけ効く、という本件の仮説を支持する最もきれいなデータ。
- https://arxiv.org/html/2507.03922v2

### B-2. 日本語 — 形態素解析のユーザー辞書・辞書マッチによる改善

#### 楽天: 日本語EC検索クエリの辞書マッチ（NAACL 2024 Industry Track）

スペースなしの連結クエリ（「カネテツデリカフーズ」等）を正規化するため、辞書マッチを第1段に置き、文字単位 BERT-CRF に注入。辞書は手動 ManDic ／ Wikipedia 由来 WikiDic（**101,152,647 エントリ**）／クエリログ由来 QryDic（**53,570,779 エントリ**、PMI で n-gram 抽出）。

*クエリ正規化タスク*（実クエリ 10,209件、日本語アノテータ2名が BILOU 付与、chunk-level F1 完全一致）

| 手法 | F1 |
|---|---|
| MeCab + UniDic | 32.58 |
| 再学習 MeCab + UniDic | 46.30 |
| 文字単位 BiLSTM-CRF | 79.66 |
| 文字単位 BERT-CRF | 80.36 |
| **辞書マッチのみ** | **82.41** |
| 　w/o ManDic | 78.20 |
| 　w/o WikiDic | 80.40 |
| 　w/o QryDic | 76.30 |
| **辞書マッチ + BERT-CRF（提案）** | **83.86** |

*下流タスク（ブランド抽出 NER、実クエリ 13,473件、FLAIR BiLSTM tagger、前処理のみ差し替え）*

| 前処理 | Precision | Recall | F1 |
|---|---|---|---|
| MeCab | 71.5% | 32.9% | 45.0 |
| 提案（辞書込み正規化） | 59.9% | **53.4%** | **56.7** |

**Recall +20.5pt / F1 +11.7pt、ただし Precision −11.6pt**。誤り分析では QryDic 由来の過剰結合（「キャラクターエプロン刺繍」を1語扱い）が最多要因（272語中64件）。IR 指標（nDCG/MRR）ではない点、辞書が1億エントリ規模で中小ドメインに一般化できない点に注意。
- https://aclanthology.org/2024.naacl-industry.39.pdf

#### エムスリー: 医療ドメイン検索の Kuromoji → Sudachi 移行

`kuro2sudachi` で既存ユーザー辞書を変換、`chinormfilter` で Sudachi の正規化で代替できるシノニムを削除（**340行 → 284行**）、`hirakandic` で平仮名/カタカナの表記ゆれに対応。

| クエリ | Kuromoji | Sudachi |
|---|---|---|
| ぼうこう結石 | 2件 | **1,156件** |
| めがしら痒み | 0件 | **791件** |
| 手指こわばり | 8件 | **425件** |

**ヒット件数であって recall/precision ではない**（件数増＝精度向上とは限らない）。A/B テストは記事執筆時点で実施中、結果数値なし。
- https://www.m3tech.blog/entry/sudachi-es

#### ヤフー: 検索クエリ共起によるランドマーク辞書の自動拡張（NLP2023 Q6-10）

「地図上の一点を指す意味でしか使われない語」の二値分類器を作り、拠点名称DBから gazetteer を自動拡張。本番の固有表現抽出システムに投入。

分類器（train 56,345 / dev 10,000 / test 10,000）: 頻度フィルタ F1 0.652、接尾辞一致 0.680、fastText 0.836、東北大BERT 0.888、クエリBERT+共起語 **0.907**。

**本番への効果（オフライン）: 既存辞書を 10.9% 拡張 → 直近1週間のウェブ検索クエリでランドマーク認識率が 7.5% 増加。増加分の人手評価で 98.7%が改善 / 1.3%が改悪**（改悪はチェーン店の誤認識）。学習データ1,000〜5,000件でも F1 0.8前後。

検索ランキング精度ではなく**クエリ上の固有表現認識率**の改善である点、「7.5%」が相対値か絶対値か原文で明示されていない点に注意。
- https://www.anlp.jp/proceedings/annual_meeting/2023/pdf_dir/Q6-10.pdf

### B-3. 閉じたドメインの RAG — シノニム辞書／entity-aware

#### Ahogrammer（中山光樹）: Azure AI Search のシノニムマップ（日本語・自治体QA）

**尼崎市QAデータ 784問**、BM25（`ja.lucene`）に対しクエリ時シノニム拡張。

| モデル | Hit Rate@10 | MRR@10 | Recall@100 |
|---|---|---|---|
| BM25 (ja.lucene) | 0.6862 | 0.4649 | 0.7374 |
| **＋シノニムマップ** | **0.7130** | **0.4874** | **0.7861** |

**Hit Rate@10 +2.68pt / MRR@10 +2.25pt / Recall@100 +4.87pt**。シノニム件数は記事から確認できず。
- https://hironsan.hatenablog.com/entry/information-retrieval-with-synonyms

**同一データでの対照実験（ハイブリッド検索）が本サーベイで最も有用な比較**。

| 設定（尼崎市QA 784問） | Hit Rate@10 | MRR@10 |
|---|---|---|
| BM25（LangChain 既定） | 0.5918 | 0.3955 |
| text-embedding-ada-002 単体 | 0.8355 | 0.6440 |
| 素朴な組み合わせ | 0.7819 | 0.5855 |
| 全文検索をチューニング後の組み合わせ | **0.8954** | **0.6616** |

**辞書・シノニムで BM25 を +2〜5pt 改善する効果と、dense を入れる効果（+14pt超）はオーダーが違う。**かつチューニングしていない BM25 を素朴に混ぜると dense 単体より悪化する（0.8355 → 0.7819）。
- https://hironsan.hatenablog.com/entry/improving-performance-of-hybrid-search

#### エクサ: 社内規程 RAG への同義語辞書（69件）

Azure AI Search に **69件の同義語**を登録（例: 産前産後休暇＝産休/出産休暇）。評価データ **30件**で Context Recall **0.34 → 0.45**、正解率 **53% → 57%**。

**評価30件は極小**（正解率4pt差は1〜2問相当）。記事自身が「同義語辞書が検索時にしか参照されず、回答生成時には同義語関係を理解していない」ため正解率は微増にとどまったと限界を明記している。日本語RAGで最も孫引きされる数値だが**原典はこの小規模実験**。
- https://www.exa-corp.co.jp/column/generative-ai_column-5.html

#### ELERAG: entity linking を RAG に入れた場合の「閉じたドメインで勝ち、一般で負ける」

イタリア語教育QA。spaCy イタリア語 NER で実体抽出 → Wikidata API で候補生成 → `HybridScore = α·similarity + (1−α)·popularity`（α=0.9、similarity は multilingual-e5-large）で候補選択 → dense 順位と entity overlap 順位を `1/(K+rank_dense) + 1/(K+rank_entity)`（K=60）で RRF 融合。

*独自の学術ベンチマーク（専門ドメイン）*

| パイプライン | EM | R@1 | R@3 | R@5 | MRR_G | P@1 |
|---|---|---|---|---|---|---|
| ベースライン | 0.522 | 0.377 | 0.640 | 0.729 | 0.652 | 0.652 |
| Weighted-Score | 0.536 | 0.391 | 0.647 | 0.717 | 0.654 | 0.681 |
| **ELERAG (RRF)** | **0.565** | **0.399** | 0.647 | 0.725 | **0.668** | **0.696** |
| RRF + Cross-Encoder | 0.536 | 0.408 | 0.645 | 0.698 | 0.647 | 0.652 |

*SQuAD-it（一般ドメイン）*

| パイプライン | EM | R@1 | R@3 | R@5 | MRR | P@1 |
|---|---|---|---|---|---|---|
| ベースライン | 0.693 | 0.693 | 0.843 | 0.884 | 0.776 | 0.693 |
| ELERAG (RRF) | 0.672 | 0.672 | 0.829 | 0.875 | 0.760 | 0.672 |
| **Cross-Encoder** | **0.777** | **0.777** | **0.885** | **0.912** | **0.836** | **0.777** |

著者はこれを **"domain mismatch effect"** と呼ぶ。**専門ドメインでは entity-aware が cross-encoder に勝ち、一般ドメインでは cross-encoder に負ける。**本プロジェクトは「閉じたドメイン」かつ「cross-encoder 再ランク済み」なので、両方の条件が交差する位置にいる。
- https://arxiv.org/abs/2512.05967 ／ https://arxiv.org/html/2512.05967v1

#### 三菱重工: 製造業実データ RAG — LLM クエリ拡張は効かなかった（重要な負の実証）

実文書 **約15,500ファイル / 約1億トークン**（客先仕様書・取扱説明書・見積仕様書・社内技術資料）。closed QA **58問**、Hit Rate@10。

| 構成 | 正規化 | ハイブリッド | リランク | クエリ拡張 | HyDE | Hit Rate@10 |
|---|---|---|---|---|---|---|
| ベースライン（埋め込みのみ） | – | – | – | – | – | **40%** |
| 手法1 | ✓ | – | – | – | – | 71% |
| 手法2 | ✓ | ✓ | – | – | – | 74% |
| 手法3 | ✓ | ✓ | ✓ | – | – | **87%** |
| 手法4 | ✓ | ✓ | – | ✓ | – | 71%（手法2比 **−3pt**） |
| 手法5 | ✓ | ✓ | – | – | ✓ | 66%（手法2比 **−8pt**） |

原文の原因分析: 「クエリ拡張は LLM がユーザークエリを言い換えるため、一般的知識に基づいた言い換え表現にとどまり、**社内固有の風習・暗黙知に基づく言い換えができなかった**」。例として「設計変更の時期」→「設計変更書の発行年月日」が導出できなかった。

**この論文の拡張は LLM による言い換えであって固有名詞辞書ではない。**だからこそ「LLM の汎用拡張では閉じたドメインの語彙ギャップは埋まらない＝ドメイン辞書を人手で持つ必要がある」という主張の最も強い実証的根拠になる（ただし著者は辞書を試していない）。58問で 3pt 差は有意性未検証。
- https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/C5-3.pdf

### B-4. LLM クエリ拡張が効かない条件の定量化（SIGIR 2025）

**LLM-based Query Expansion Fails for Unfamiliar and Ambiguous Queries**（arXiv:2505.12694, SIGIR 2025 short）。データセット Natural Questions / TriviaQA / MS MARCO / BioASQ、retriever は BM25 / Contriever / E5-base-v2。

| 条件 | 指標 | 値 |
|---|---|---|
| BM25 / MS MARCO 拡張なし | NDCG@10 | 22.07（不親近）/ 27.24（親近） |
| 同 ＋Q2D 拡張 | NDCG@10 差分 | **+3.18（不親近）/ +1.13（親近）** |
| Contriever / BioASQ 拡張なし | NDCG@10 | 46.43（不親近）/ 32.46（親近） |
| 同 ＋Q2D 拡張 | NDCG@10 差分 | **−10.02（不親近）/ −1.89（親近）** |
| BM25 / AmbigDocs 高曖昧 ＋Q2E | Recall@100 差分 | **−0.49**（ベースライン 60.01） |
| BM25 / AmbigDocs 低曖昧 ＋Q2E | Recall@100 差分 | **+0.86**（ベースライン 76.94） |
| Contriever / TREC Web ＋Q2E | Recall@100 差分 | **−13.10（高曖昧）/ −3.91（低曖昧）** |

結論: **"LLM-based QE can significantly degrade the retrieval effectiveness when knowledge in the LLM is insufficient or query ambiguity is high."** 稀な解釈ほど効果が落ちる。
- https://arxiv.org/abs/2505.12694 ／ https://arxiv.org/html/2505.12694v1

参考として **日本語RAG検索における省略由来の曖昧クエリ検知**（Acroquest, NLP2026 P2-8）: JDocQA から106問・106チャンクを抽出し、主語/目的語/修飾語を省略して曖昧化すると **Recall@1 が 53.77% → 33.96%（−19.8pt）**。クエリ側で語が欠けると dense が壊れることの日本語での裏付け。
- https://www.anlp.jp/proceedings/annual_meeting/2026/pdf_dir/P2-8.pdf

### B-5. 数値が無い参考事例（日本語）

| 主体 | URL | 判定 |
|---|---|---|
| asken | https://tech.asken.inc/entry/20241204 | Sudachi ユーザー辞書で OpenSearch 改善。**数値なし**（「セブン」で「セブンイレブン」をヒットさせる実装手順、定性記述のみ） |
| メルカリ | https://engineering.mercari.com/blog/entry/20220210-eab9f5d823/ | ログ＋言語モデルで同義語辞書を自動構築。**精度・A/B とも数値なし**。候補ペア 64億→100万→最終15万ペアという処理規模のみ |
| Sansan | https://buildersbox.corp-sansan.com/entry/2025/08/28/150000 | **検索精度の数値なし**。運用数値はあり: 辞書数十万行/数十MB、**query-time synonym を採用**、index 作成 100ms→約2分（約20倍悪化）→ N-gram を Sudachi に変更して約18秒、CPU 60-80%→40% |
| コネヒト | https://tech.connehito.com/entry/2022/09/27/164009 | カスタム辞書から地名（「厚木市」等）を除外、Kuromoji を normal→search モードへ。**数値なし**（「CTRで既存エンジンと有意差なしまで持っていけた」） |
| Rista | https://blog.rista.jp/entry/2018/03/27/100100 | ユーザー辞書＋シノニムの典型例。**数値なし** |
| SIOS | https://elastic.sios.jp/blog/comparison-of-japanese-language-analyzers-performance-verification-of-kuromoji-sudachi-mecab-and-llm/ | 検証対象が医薬品説明文**137字1件のみ**、指標はトークン数と Jaccard 係数。**ユーザー辞書・固有名詞の検証は一切なし** |
| Legalscape | https://tech.legalscape.co.jp/entry/2026/05/29/095159 | 数値は豊富だが**英語データ**（FRAMES 824問、英語Wikipedia 約650万ページ）。BM25比 Recall@10 平均 +29.5%。**辞書・シノニム不使用**（LLM 拡張のみ） |
| Golden-Retriever | https://arxiv.org/abs/2408.00798 ／ https://note.com/cubec/n/nb1a994576b3e | jargon dictionary（略語・正式名称・説明をSQL DB化）でクエリ拡張。紹介記事は vanilla LLM比 平均+57.3% / 従来RAG比 +35.0% と記載だが、**arXiv アブストラクトに数値の記載はない**（"significantly improving retrieval accuracy" のみ）。英語、評価は研修文書6領域×9〜10問 |
| 弁護士ドットコム | https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/P8-14.pdf | 企業法務向け日本語文書検索評価データセット。リランカー評価（japanese-bge-reranker-v2-m3-v1 nDCG@10 0.491→0.606）はあるが**辞書・シノニムの検証なし** |

### B-6. 探したが見つからなかったカテゴリ（明記）

1. **観光／地域ドメインの日本語RAGで、地名・施設名 gazetteer 導入の定量評価** — **見つからなかった**。地名辞書そのものや観光RAGの実装記事はあるが、辞書投入前後で IR 指標を測った公開事例はゼロ。本プロジェクトに直接当てはまる先行数値は存在しない
2. **Elasticsearch/OpenSearch の `kuromoji user_dictionary` を入れた前後で recall/nDCG/MRR を測った日本語事例** — **見つからなかった**。確認した全ての企業ブログは実装手順＋定性的 before/after にとどまる。エムスリーのヒット件数比較が唯一の定量で、IR 指標ではない
3. **mecab-ipadic-NEologd / SudachiDict の辞書バージョン差による検索精度の定量比較** — **見つからなかった**。評価セットを伴う記事は皆無
4. **Solr の synonym graph filter を日本語ドメイン文書に適用した定量評価** — **見つからなかった**（機能解説のみ）
5. **大手EC/メディアのシノニム辞書導入 A/B テスト数値** — **非公開**。メルカリは構築手法のみ、コネヒトは「有意差なし」までの定性記述
6. **言語処理学会 NLP2023〜NLP2026 で「ユーザー辞書／gazetteer を検索に入れて nDCG/Recall を改善した」直球の論文** — **見つからなかった**。最も近いのが B-2 のヤフー（辞書拡張→NER改善）と B-3 の三菱重工（辞書ではなく LLM 拡張、かつ負の結果）。**日本語IRにおける「辞書 × ランキング指標」の学術的実測は、調べた範囲では空白領域**

---

## 4. C. 実装パターンと落とし穴

### C-1. 固有名詞リストをどう作るか

| 方式 | 先行事例 | コストと質 |
|---|---|---|
| 人手 | JensenLab tagger の人手ブロックリスト、楽天 ManDic | 最高精度。ブロックリスト保守が主コスト（§A-2） |
| 既存KBから引く | GazSelfAttn / Song et al.（Wikidata）、ELERAG（Wikidata API）、KPR（英語Wikipedia 720万実体） | 無料で巨大。ただしドメイン外語が混ざり曖昧性が増える |
| コーパス統計から自動抽出 | 楽天 QryDic（クエリログ n-gram ＋ PMI、5,357万件）、ヤフー（拠点DB＋クエリ共起の二値分類器で既存辞書を 10.9% 拡張） | 本件に最も近い。ヤフーは**人手評価で 98.7%改善 / 1.3%改悪**まで検証している |
| LLM 抽出 | GraphRAG Standard（LLM に named entity と description を抽出させる） | 記述も取れて質は高いが **indexing コストの約75%** |
| 軽量NLP抽出 | GraphRAG FastGraphRAG（NLTK/spaCy の名詞句） | 安いが **"the graph tends to be quite a bit noisier"** |

**実務的な順序**: まずコーパスから機械的に候補を出し（接尾辞パターン・頻度）、人手で採否とブロックリストを決め、LLM は description と別称の補完に使う、が各事例の公約数。

### C-2. 別称・表記ゆれの扱い

- **正規化（normalization）**: Sudachi の正規化表記が日本語では最も実用的（送り仮名・字種・異体字・誤用・縮約の5分類、§A-5）。NFKC は三菱重工の手法1でも前処理として入っており、**正規化だけで Hit Rate@10 40%→71%**（ただし同時にノイズ除去も実施）
- **エイリアス（alias table）**: canonical ↔ surface forms の表。Entity Linking の mention detection の標準実装（§A-3）
- **曖昧性解消**: ELERAG の `α·similarity + (1−α)·popularity`（α=0.9）が軽量な実例。geoparsing では人口最大・面積最大ヒューリスティクスと文脈・共起（§A-1）
- **最長一致の必須性**: 短い表層が長い名前を壊す。`spike/run_eval.py` の `expand_aliases` は既に `key=lambda p: -len(p[0])` で長い別称から処理しており（「湯の台温泉 鳥海山荘」を「湯ノ台温泉…」に壊さないため）、この設計は正しい

### C-3. クエリ側か、インデックス側か、両方か

公式ドキュメントの指針は**「multi-token シノニムはクエリ時」**で一致している。

| | クエリ時 | インデックス時 |
|---|---|---|
| Elasticsearch | `synonym_graph`。**"designed to be used as part of a search analyzer only"** | 通常の `synonym` filter |
| Solr | **"To get fully correct positional queries when your synonym replacements are multiple tokens, you should instead apply synonyms using this filter at query time."** | `SynonymGraphFilter` + **`FlattenGraphFilter` が必須** |
| 実運用 | Sansan は query-time を採用（辞書数十万行で index 作成が約20倍悪化したため） | — |

一方で、**多語シノニムのフレーズクエリが壊れる**（Lucene が position length を保存しないため位置がずれる）、**クエリ時拡張では稀なシノニムの IDF が持ち上がって直感に反する順位になる**という古典的トレードオフがある（Lucidworks / OpenSource Connections / nolanlawson の解説群。公式 Solr ドキュメント自体は FlattenGraph 要件とクエリ時推奨を明記）。QE サーベイ（§A-4）は query-time 注入を主に扱い、**index-time 拡張（doc2query 系）は実質扱っていない**。

**本プロジェクトへの含意**: `grep_knowledge` は Lucene ではなく自前の行インデックスなので、トークン位置や IDF の問題は発生しない。**「クエリ側で別称→正式表記に書き換える」一本でよい**（すでに `knowledge_store.py` がその形）。

### C-4. 固有名詞が「ない」質問への限界をどう補っているか

先行事例はいずれも**辞書を単独で使っていない**。
- ELERAG: dense 順位と entity 順位の **RRF 融合**。実体が無ければ dense 側だけが効く
- SlimRAG: 実体→チャンク表と意味スコアの併用
- KPR: dense retriever の**内部に**実体知識を足す（EQ +5.8pt、NQ +0.1pt — 実体質問にだけ効き、それ以外を壊さない）
- QE サーベイ: **"regressions on strong queries suggest selective invocation via query-quality predictors"** — 選択的に発火させる
- SIGIR 2025（§B-4）: 曖昧・不親近クエリでは拡張が**最大 −13.10pt** 悪化する

**結論: 辞書は「発火条件つきの追加経路」として設計する。常時適用は害になる。**

### C-5. 保守コスト、衝突、部分一致の誤爆

- **保守の主コストはブロックリスト**（§A-2。JensenLab は 148k→351k 名）
- **部分一致の誤爆**は日本語でとくに起きやすい。楽天の最多エラーは**過剰結合**（「キャラクターエプロン刺繍」を1語扱い、272語中64件）。ヤフーの改悪1.3%はチェーン店の誤認識
- **一般語との衝突**: "wingless"、"toy"、"Hope"/"Justice" 型。日本語では「中島台」「丸池」のように**固有名詞が一般語の連結で書けてしまう**ケースが該当
- **Precision/Recall のトレードオフは避けられない**: 楽天は Recall +20.5pt の代わりに Precision −11.6pt
- **辞書を増やすと運用が重くなる**: Sansan は辞書数十万行で index 作成が 100ms→約2分（約20倍）

---

## 5. D. Agentic Search との関係（2025〜2026）

### D-1. 「ベクトル検索を grep に置き換えた」の一次ソース確認

| 製品 | 一次記述 | 判定 |
|---|---|---|
| **Claude Code** | 公式ブログ（2026-05-14）: **"Claude navigates a codebase the way a software engineer would: it traverses the file system, reads files, uses grep to find exactly what it needs, and follows references across the codebase."** / **"There's no embedding pipeline or centralized index to maintain"**。埋め込み索引を持たない理由は陳腐化: **"By the time a developer queries the index, it reflects the codebase as it previously existed weeks, days, or even hours before."** 公式ツール一覧（`Glob`/`Grep`/`Read`/`Bash`/`LSP`）に**埋め込み・ベクトル・セマンティック索引ツールは存在しない**。`Grep` は ripgrep ベース | **公式確認済み** |
| **Anthropic Engineering** | "effective context engineering": **"agents built with the 'just in time' approach maintain lightweight identifiers (file paths, stored queries, web links, etc.) and use these references to dynamically load data into context at runtime"**。ただし埋め込みを捨てたとは言わず **"augmenting these retrieval systems"**（併用） | **公式確認済み（併用の表現）** |
| **Cursor** | 2025-11-06 のブログは逆に **"semantic search significantly improves agent performance"** と主張し、自社 Cursor Context Bench で **平均 +12.5%（モデル次第で 6.5〜23.5%）**、A/B でコード保持率 +0.3%（**1,000ファイル超のリポジトリでは +2.6%**）。ところが**2026年現在の公式ドキュメント**は **"Cursor does not upload file paths or code to build a search index, and it does not store embeddings of your codebase for search."** と書き、**"Instant Grep"**（ripgrep を上回るローカル索引）を前面に出している。「廃止した」という公式アナウンスは**見つからなかった**（changelog にも記述なし） | **方針転換は現行ドキュメントからの推定。廃止宣言は未確認** |
| **Cline** | 公式ブログ（2025-05-27）: **"We don't index your codebase ... No RAG. No embeddings. No vector databases."** ／ 二次情報が言う「AST parsing を使う」は**公式本文に記述なし** | **公式確認済み** |
| **Sourcegraph** | 2024-02-15 に埋め込みを自社検索エンジン（BM25適応）へ置換。2026-05-21 のブログは **"Approximate retrieval is fine on a small repo. On Big Code, it returns plausible-looking results that miss cross-cutting impact"** とし、**approximate retrieval（embeddings, vector similarity）vs deterministic search（exact symbol references, every callsite, every interface implementer）**という対比を立てる。**数値はいずれも記載なし** | **公式確認済み・数値なし** |
| **Windsurf / Devin** | 公式ドキュメントは逆に **"retrieval-augmented generation (RAG) on your codebase using our own M-Query techniques"** と明記 | **RAG 使用を公式確認** |
| **Augment Code** | **"embeddings for snippets"** と独自 context model を使用 | **埋め込み使用を公式確認** |

※ Claude Code 作者の「初期は RAG + local vector db だったが agentic search の方が良かった」という発言は x.com が HTTP 402 を返し**一次確認できなかった**。上記公式ブログが同趣旨を代替する。

### D-2. 【核心】コード側は grep だけではない — シンボル索引を公式に併用している

これが本サーベイで最も重要な発見である。**「Claude Code は grep only」は誤り。**

**Claude Code 公式ドキュメント（code intelligence plugin / `LSP` tool）**
- **"A code intelligence plugin gives Claude the live diagnostics and go-to-definition that your editor has ... and finds definitions and references by symbol instead of by text search."**
- **"Claude gets an `LSP` tool that looks up symbols through the server instead of searching text for them."**（read-only）
- `LSP` ツールでできること（公式 tools-reference より）: 定義へジャンプ／全参照の検索／型情報／**ファイル内シンボル一覧**／**ワークスペース全体のシンボル名検索**／インターフェース実装の検索／**コール階層の追跡**
- 公式ブログの明言: **"LSP returns only the references that point to the same symbol, so the filtering happens before Claude reads anything"** / **"Without LSP, Claude pattern-matches on text and can land on the wrong symbol."**
- 制約: ターミナルセッション限定、既定では非アクティブ（プラグイン＋言語サーバの導入が必要）
- https://code.claude.com/docs/en/plugins/code-intelligence ／ https://code.claude.com/docs/en/tools-reference

**Aider の repo map（ソースコードで一次確認）**
- 公式ブログ（2023-10-22）で **ctags → tree-sitter への移行**を明記
- `aider/repomap.py` 実物: `ranked = nx.pagerank(G, weight="weight", **pers_args)` ＝ **networkx の personalized PageRank**。tree-sitter の `.scm` クエリで `name.definition.*` を def、`name.reference.*` を ref として抽出。**埋め込みの記述は一切ない**
- 既定トークン予算は `--map-tokens` 1k
- https://aider.chat/2023/10/22/repomap.html ／ https://raw.githubusercontent.com/Aider-AI/aider/main/aider/repomap.py

**Serena MCP**: **"operating at the symbol level and exploiting relational structure"**、LSP ベースで find symbol / find referencing symbols / symbol overview、**40言語超**。「低レベルな行番号や原始的な検索パターンに頼るアプローチとは異なる」と明記。
- https://github.com/oraios/serena

**Sourcegraph MCP サーバ**: **exact keyword 検索とシンボル索引が別ツールとして並置**されている。
- Code Search: `keyword_search`（"Perform exact keyword code searches."）／`nls_search`（"Semantic search with flexible linguistic matching."）
- Code Navigation: `go_to_definition`／`find_references`（cross-repository, **compiler-level accuracy**）
- 精密版は **SCIP Code Intelligence Protocol**（"a language-agnostic protocol for indexing source code"）に依拠し、索引が無い場合は **"Search-based Code Navigation is used as a fallback"**
- https://sourcegraph.com/docs/api/mcp ／ https://sourcegraph.com/docs/code-search/code-navigation/precise_code_navigation

**シンボル索引の併用が効くことの実測（2026）**: "Code Isn't Memory: A Structural Codebase Index Inside a Coding Agent"（arXiv:2606.22417, 2026-06-21）。Claude Opus 4.7、SWE-PolyBench Verified / SWE-bench Pro、**agentic-grep ベースラインとの比較**で **"a large localization gain and a statistically separated resolve gain, with no cost penalty per cell and lower cost per solve"**。構造索引の中身はシンボル/定義・相互参照・AST・コールグラフ（tree-sitter/LSP）。※PDF が圧縮形式で**表の正確な数値は抽出できなかった**。

### D-3. 「シンボル索引 ≒ 固有名詞リスト」という対応関係は成立するか

**このアナロジーを明示的に述べた文献は見つからなかった。**以下は本サーベイの推論である（根拠となる一次記述は上記のとおり確認済み）。

| gazetteer の性質 | コード側の対応物（一次確認済み） |
|---|---|
| 正規形の固有名詞リスト | LSP の**ワークスペース全体のシンボル名検索**、SCIP の全シンボル索引 |
| 表記の一意性・曖昧性解消が要る | **"LSP returns only the references that point to the same symbol"**（同名異シンボルの解消） |
| 辞書と全文検索の併用設計 | Sourcegraph MCP が `keyword_search`（exact）と `go_to_definition`/`find_references`（索引）を**別ツールとして並置** |
| 辞書は名前だけでなく重要度・関係も持つ | Aider: tree-sitter の def/ref からグラフを作り **personalized PageRank でランク** |
| 辞書が無いと字面検索は誤爆する | **"Without LSP, Claude pattern-matches on text and can land on the wrong symbol."** |

**成立する部分**: 「字面検索（grep）」と「正規名の索引（＋宣言箇所と参照関係）」を**別レイヤとして明示的に併用する**という二層構造は、Claude Code 公式ドキュメント・Sourcegraph MCP・Aider ソースの3系統で一次確認でき、gazetteer ＋全文検索と構造的に同型である。**つまり「grep に辞書を添える」という本件の仮説は、コードの世界では既に標準設計である。**

**成立しない部分**: コードのシンボル索引は**コンパイラ／言語サーバが機械的に正解を出せる**（宣言箇所が一意に決まり、網羅性が保証される）。自然言語の gazetteer は誰かが作らねばならず、網羅性・表記ゆれ吸収・曖昧性解消のすべてが人手の品質に依存する。**構造は同型だが、索引の生成コストと正確性が根本的に違う。**

### D-4. 自然言語の閉じたドメインで grep + 辞書が成立するか — 肯定側と否定側の実測

**肯定側①: Amazon (AWS), AAAI 2026 — ripgrep だけで RAG の90%超**

"Keyword search is all you need: Achieving RAG-Level Performance without vector databases using agentic tool use"（arXiv:2602.23368）。エージェントのツールは **ripgrep-all (rga) + pdfgrep + PDFメタデータ抽出のみ**。RAG ベースラインは Bedrock KB + Titan Text Embedding V2（1024次元）+ OpenSearch serverless、300トークン/20%オーバーラップ。モデルは Claude 3 Sonnet。6データセット平均で **faithfulness 94.52% / context recall 88.05% / answer correctness 91.48%（いずれも RAG 比の到達率）**。個別では BlockchainSolana 99.97%、LLM Survey 99.51%、PaulGrahamEssay 79.91%、**FinanceBench は agent 30.40% vs RAG 24.24% でエージェント側が上**。

**肯定側②: Waterloo (Jimmy Lin ら) — BM25 だけで deep research**

"Rethinking Agentic Search with Pi-Serini"（arXiv:2605.10848, 2026-05-11）。BM25 のみ＋深い検索深度で **answer accuracy 83.1%（gpt-5.5）／evidence recall 94.7%**。BM25 チューニングだけで accuracy +18.0pt 相当・recall +11.1pt、検索深度を深くすると **evidence recall +25.3%**。dense retriever ベースの公開検索エージェントを上回ったと報告。

**肯定側③【最重要】RMIT 2026 — 固有名詞ドメインでは辞書が埋め込みを圧倒する**

"Do We Still Need Gazetteers in the Era of LLMs? Chaining Retrieval with a Spatial Neuro-Symbolic Index"（Horde-Vo, Duckham, He, RMIT, arXiv:2610.05028, 2026-10-06）。**地名＝固有名詞ドメインで、gazetteer 階層で制約した階層ビームサーチ（HBS）と、制約なしの埋め込み全探索を直接比較**した2026年の一次実測。

- データセット: GeoVirus（2,000注釈）/ LGL（5,000）/ TR-News（1,000）/ WikTor（25,000）
- 埋め込みモデル: all-MiniLM-L6-v2, ColBERTv2, BGE base, EmbeddingGemma-300M, Qwen3 Embeddings
- 国レベル到達精度（GeoVirus）: **BGE base 0.26 → HBS 0.84** ／ **ColBERTv2 0.08 → HBS 0.52** ／ **Gemma 0.70 → HBS 0.90**
- 原文の論旨: **"text encoders implicitly assume that learned representations can function as reliable spatial-semantic indexes"** という仮定を検証し、**"Unconstrained embedding retrieval is often insufficient for reliable toponym resolution"**、**"incorporating explicit spatial structure through gazetteer hierarchies improves accuracy"**、結論は **"Gazetteers are indispensable for spatial grounding rather than being replaced by language models."**
- **注意**: これは「grep の代わりに辞書」ではなく「**埋め込み検索を辞書の階層で制約する**」構成である

**肯定側④: LLM にキーワードを生成させると grep が約10倍になる**

Zach Nussbaum（Nomic AI）, "On the Lost Nuance of Grep vs. Semantic Search"（2025-11-14）。Natural Questions コーパスを1行1ファイルに分割、NQ からランダム100クエリ。grep 単体は soft matching が無く「poor performance」だが、**"using a cheap model like gpt-5-mini to return relevant keywords based on the query nearly 10x'd performance"**。レイテンシは索引サイズに線形で numpy より遅い。※記事はグラフ中心で**正確なスコア値は取得できなかった**。

**否定側①: grep が勝つのは「答えが逐語で存在する」タスクに限る**

PwC, "Is Grep All You Need? How Agent Harnesses Reshape Agentic Search"（arXiv:2605.15184, 2026-05-14）。LongMemEval-S 116問。**inline 配信では grep が全ハーネス×モデルで vector を上回る**（Chronos+Claude Opus 4.6: **grep 93.1% vs vector 83.6%**、最大差 Chronos+Gemini Flash-Lite: 86.2% vs 62.9%）。ところが**ファイル経由配信にすると10組中5組で vector が勝つ**（Codex/GPT-5.4: inline grep 93.1% → programmatic grep 55.2%、programmatic vector 67.2%）。原文: **"moving the same backbone between Chronos and a provider CLI changes accuracy by margins comparable to swapping retrievers"**。著者自身の限界注記: LongMemEval は **"literal witnesses: exact dates, counts, preferences, and spans"** の回収を報酬にするため **"lexical tools may be disproportionately helpful"**。

**否定側②: 語彙ギャップは字面検索では原理的に埋まらない**

LlamaIndex, "grep vs. RAG"（2026-05-26）: **"Lexical search only finds what was literally typed. Ask for 'revenue recognition' and you'll miss documents that say 'ASC 606', 'booking rules', or 'when we record sales'."** かつ **"You can't `grep` a PDF, an image with text, or an Office document."**

**否定側③: 文書数が増えるとベクトル側が逆転する**

LlamaIndex, "Did Filesystem Tools Kill Vector Search?"（2026-01-13）。arXiv論文5本（22–52ページ）×5QA。**小規模では fs-explorer が正確性 8.4 vs RAG 6.4、関連性 9.6 vs 8.0 で勝つが、速度は RAG 7.36s vs fs 11.17s で RAG が 3.81秒速い。100件に拡大すると RAG が速度と正確性で勝ち、1000件では RAG が大幅に速く正確性もやや上。**

**否定側④: Anthropic 自身が、自然言語知識ベースには別の推奨を出している**

Contextual Retrieval（2024-09-19）: 20万トークン（約500ページ）未満ならプロンプトに全部入れ、それ以上なら Contextual Embeddings + Contextual BM25 + Reranking。top-20 チャンク取得失敗率 **5.7% → 3.7%（−35%）→ 2.9%（−49%）→ 1.9%（−67%）**。**同一ベンダーが、コードには agentic search、自然言語知識ベースには contextual hybrid retrieval を推奨している**という対照は重要である。

### D-5. D のまとめ

一次ソースから逆算すると、自然言語の閉じたドメインで「grep + 固有名詞辞書」が成立する条件は4つに絞られる。

1. **答えが文書中に逐語で存在する**（AWS / PwC）
2. **文書数が小〜中規模**（LlamaIndex の 100件境界）
3. **固有名詞の正規形と異表記が辞書化できる**（RMIT）
4. **LLM がクエリ語彙を生成して語彙ギャップを埋める**（Nussbaum の約10倍）

本プロジェクトは 1・2・3 を満たす（14編・104万字、固有名詞の正式表記が 13編5章で既に整理済み）。**しかし 4 は三菱重工の負の実証（§B-3: LLM クエリ拡張で Hit Rate@10 が 74%→71%、HyDE で 66%）が示すとおり、閉じたドメインでは LLM の汎用的な言い換えが当たらない。**したがって本件の設計は「LLM に自由に言い換えさせる」ではなく「**辞書で語彙を固定し、LLM にはその中から選ばせる**」方向が正しい（SEAL の FM-index 制約デコードと同じ思想、§A-8）。

---

## 6. 本プロジェクトへの適用提案

### 6-1. 前提の確認 — 既に判明している事実

1. **`search_knowledge`（密＋疎 RRF＋再ランク）にエイリアス展開は効果ゼロ**。02R §4 の実測で、単独（0.825→0.825、MRR 0.593→0.593）でも採用構成の上乗せ（0.950→0.950）でも**全指標±0**。理由は「bge-m3 の疎ベクトルが字面一致で同じ失敗を既に拾っている」。**この結論を覆す理由は本サーベイで見つからなかった**。ELERAG（§B-3）も「cross-encoder を入れた一般ドメインでは entity-aware が負ける」と報告しており、同方向である
2. 一方 **`grep_knowledge` では表記ゆれが直接0件ヒットを生む**（03 §2.2 の設計判断1）。辞書の置き場所はここが正しい
3. したがって**提案の射程は `grep_knowledge` 側に限定する**。`search_knowledge` への辞書投入は再提案しない

### 6-2. 本コーパスでの実測（本サーベイで新規に計測）

先行研究に観光ドメインの数値が無かった（§B-6）ため、自前で測った。対象は `grep_knowledge` の走査範囲である **01〜12編（空行除く 7,291行）**。

**(a) 現行 `spike/aliases.json`（30キー43別称）の被覆**

| 型 | 問数 | 辞書で固有名詞を検出 | 正式表記 grep で gold 編に到達 |
|---|---|---|---|
| A 概念 | 10 | 8 | 8 |
| B 固有名詞 | 8 | **3** | 3 |
| C 数値 | 6 | 3 | 3 |
| D 表記ゆれ | 6 | **6** | **6** |
| E 複数編 | 6 | 5 | 5 |
| F 正本選択 | 4 | **1** | 1 |
| G ナレッジ外 | 4 | 1 | 0 |

**型D は 6/6 で完璧に機能する。ところが型B（固有名詞質問＝grep が本来最も効くべき型）は 3/8 しか検出できない。**辞書に無いのは 遊佐鳥海観光協会・鳥海山案内人の会・鳥海山登山ガイド協会・鳥海ブルーライナー・西浜コテージ村・とびしまマリンプラザ・鳥海イヌワシみらい館・御室小屋 など。**現行辞書の律速は「別称の網羅」ではなく「見出し語の網羅」である。**

**(b) コーパスから機械的に拡張した場合**

接尾辞パターン（滝・湿原・小屋・山荘・神社・温泉・峠・展望台・センター・協会・登山口・湧水・池・潟・岩・駅・の会・ライナー・道の駅 ほか）＋ 行DF≧2 ＋ 断片除去で自動抽出し、`aliases.json` に合成すると **正規形 329／表層 363** になる。

| 型 | 問数 | 検出 | gold 編に到達 |
|---|---|---|---|
| A | 10 | 8 | 8 |
| B | 8 | **7**（+4） | **7** |
| C | 6 | **6**（+3） | 6 |
| D | 6 | 6 | 6 |
| E | 6 | 5 | 5 |
| F | 4 | **4**（+3） | 4 |
| G | 4 | 1 | **0** |

**30キー → 329キーで、型B の検出が 3/8 → 7/8 に上がった。**残る B07「とびしまマリンプラザ」は、抽出正規表現の文字クラスに**ひらがなを入れていなかった**ため落ちた（`とびしま` が拾えない）。これは §C-5 の「部分一致・境界の誤爆」と裏表の問題で、ひらがなを入れると今度は一般語を大量に拾う。**自動抽出は人手レビュー前提**という先行事例（ヤフーの人手評価 98.7%改善/1.3%改悪）の通りである。

**(c) 【最重要】固有名詞は閉じたドメインでは選択的でない**

grep にランキングが無い問題は、辞書を入れても**自動的には解決しない**。

| 語 | ヒット行数（01〜12編、全7,291行） | 占有率 |
|---|---|---|
| 鳥海山 | **901** | 12.4% |
| 獅子ヶ鼻湿原 | 261 | 3.6% |
| 遊佐鳥海観光協会 | 187 | 2.6% |
| 鳥海国定公園 | 147 | 2.0% |
| 桑ノ木台湿原 | 78 | 1.1% |
| 鳥海山大物忌神社 | 63 | 0.9% |
| 滝の小屋 | 57 | 0.8% |
| 大平山荘 | 52 | 0.7% |
| 鳥海山案内人の会 | 28 | 0.4% |
| 鳥海ブルーライナー | 19 | 0.3% |
| 御室小屋 | 14 | 0.2% |
| 鳥海イヌワシみらい館 | 8 | 0.1% |
| 西浜コテージ村・キャンプ場 | 6 | 0.08% |

自動抽出候補 211語（行DF≧3）の分布は **1〜5行 86語／6〜20行 82語／21〜50行 27語／51〜150行 12語／150行超 4語**。**8割は 20行以下に収まり grep で読める**が、上位の数語は実質ノイズになる。「鳥海山」のような山名トップは**辞書に入れてはいけない（または grep 禁止語に指定する）**。

**(d) 辞書は「編ルーター」として使える**

211語のうち **1編のみに出現 16語／2編のみ 55語** ＝ **71語（34%）が2編以内に閉じている**。つまり辞書に「この固有名詞はどの編にいるか」を持たせれば、**型F（正本選択）の候補絞り込みに直接使える**。

**(e) 別称 grep は「ヒットするが正本に当たらない」**

別称自体もコーパス内に出現する。01〜12編での実測は以下のとおり。

| 別称（質問表記） | 別称のヒット行数 | 正式表記 | 正式表記のヒット行数 |
|---|---|---|---|
| 祓川山荘 | **19** | 祓川ヒュッテ | 38 |
| 滝ノ小屋 | **12** | 滝の小屋 | 57 |
| 太平山荘 | **6** | 大平山荘 | 52 |
| 万助小舎 | **5** | 万助小屋 | 11 |
| 竹島潟 | **4** | 竹嶋潟 | 24 |
| 端末崖 | **1** | 末端崖 | 52 |

**6件中5件は別称で grep しても0件にならない。**当たるのは「表記ゆれの注記」や「県告示の路線名（湯ノ台滝ノ小屋線）」「県営施設名としての祓川山荘」といった副次的言及である。これは0件より危険で、LLM が「見つかった」と判断して副次情報だけで答えてしまう。**0件時のみエイリアス展開を発火させる現行実装（03 §2.2 設計判断1）では、この5件を救えない。**

### 6-3. 具体的な実装提案

#### 提案1: `spike/aliases.json` を `knowledge/gazetteer.json` に昇格し、属性を足す

現行は `canonical → [aliases]` の素朴な alias table（＝Entity Linking の mention detection 辞書、§A-3）。これに4属性を足す。

```jsonc
{
  "滝の小屋": {
    "aliases": ["滝ノ小屋"],
    "type": "山小屋",
    "primary_docs": ["05", "09"],      // 正本の編（README の境界整理に従う）
    "line_df": 57,                      // 01〜12編でのヒット行数＝選択性
    "note": "県告示の路線名「湯ノ台滝ノ小屋線」は原表記のまま引用（13編5章）"
  },
  "鳥海山": {
    "aliases": ["出羽富士", "出羽の富士", "秋田富士", "庄内富士"],
    "type": "山",
    "primary_docs": ["02", "05"],
    "line_df": 901,
    "grep_blocked": true                // 単独 grep 禁止。他語との併用を要求する
  }
}
```

- `type`: 滝／湧水／湿原／山小屋／登山口／神社／ビジターセンター／ガイド団体／観光協会／二次交通／道の駅／キャンプ場 など。`chokai_knowledge/data/activity_schema.json` の `aliases` フィールド（12編 §127 で既に定義済み）と整合させる
- `primary_docs`: README の正本ルーティング（「山小屋：定員・料金・建築年は05、開設期間と予約開始日は09」等）を固有名詞側から引けるようにする
- `line_df`: ビルド時にコーパスを走査して自動付与。**これが grep のランキング不在を埋める唯一の数値**
- `grep_blocked`: `line_df` が閾値（実測から **60行**を初期値に推奨）を超える語

#### 提案2: 辞書の構築手順（3段）

先行事例の公約数（§C-1）に従う。

1. **機械抽出**: 接尾辞パターン＋行DF≧2 でコーパスから候補を出す（本サーベイのスクリプトで 329語）。**文字クラスにひらがなを含め**、断片（「市観光協会」「東北森」のような他語の部分文字列）を長さ・DF 比較で除去
2. **既存資源から種を入れる**（新規に作る必要がない）
   - **`13_既存素材の検証メモ.md` 5章 表1「施設名の表記ゆれ」** — あぽん西浜/あぼん西浜、竹嶋潟/竹島潟、滝の小屋/滝ノ小屋、万助小屋/万助小舎（01編は万助平避難小屋）、祓川ヒュッテ/祓川山荘、大平山荘/太平山荘、新山溶岩流末端崖/端末崖。**主表記の方針と根拠（山形県環境審議会資料）まで書かれている**
   - **`README.md` の字名の表記ゆれ** — 中島**岱**（指定書・文化庁DB）／中島**台**（林野庁）
   - **`chokai_knowledge/data/activities_seed.json`** の `aliases` フィールド
3. **人手レビューとブロックリスト**: 採否判定と `grep_blocked` 付与。JensenLab（§A-2）が示すとおり**辞書本体よりブロックリストの保守が主コスト**になる

#### 提案3: `grep_knowledge` の挙動を4点変える

現行仕様（03 §2.2）からの差分として書く。

| # | 変更 | 根拠 |
|---|---|---|
| **G1** | **エイリアス展開を「0件時のみ」から「常時」へ**。別称が入力されたら正式表記でも引き、`expanded_from` に両方の結果件数を返す | §6-2(e)。別称は0件にならず副次的言及に当たるため、0件トリガでは発火しない |
| **G2** | **`line_df` による選択性ゲート**。`grep_blocked` な語が単独で来たら grep を実行せず、`{"too_broad": true, "line_df": 901, "suggestion": "「鳥海山」は901行にヒットします。『鳥海山 ＋ 御室小屋』のように限定的な固有名詞を併用してください"}` を返す | §6-2(c)。grep にランキングが無い問題への直接の対処。QE サーベイの **"selective invocation via query-quality predictors"**（§A-4）と同じ発想 |
| **G3** | **複数パターンの AND 検索を許可**（`patterns: ["鳥海山", "御室小屋"]` を同一行または同一ブロック内 AND）。辞書の `line_df` で最も選択的な語を優先 | §6-2(c)。型E・型F の複合質問は単語1本では絞れない |
| **G4** | **`primary_docs` を戻り値に添える**。「この固有名詞の正本は 05編と09編」をツール結果に書き、LLM の編選択を助ける | §6-2(d)。71/211 が2編以内。型F の支援 |

#### 提案4: 辞書の「不在」をナレッジ外判定に使う

型G（ナレッジ外）4問のうち G01 銀山温泉・G02 岩木山・G04 秋田竿燈まつりは、**辞書にも無く grep も0件**になる（評価セットの note が grep 0件を確認済み）。**「辞書に無い固有名詞 ＋ grep 0件」は『ナレッジ外』の高信頼シグナルとして使える**。

ただし **G03「今週末の鳥海山の天気予報」は辞書が「鳥海山」で発火し 901行を返してしまう**。これは提案 G2（選択性ゲート）で遮断され、「too_broad」として返るので誤った自信にはつながらない。**G2 は性能改善ではなくハルシネーション防止として効く。**

#### 提案5: やらないこと

- **`search_knowledge` への辞書投入**（02R で効果ゼロを2度実測。再試行の価値なし）
- **index-time のシノニム展開**（自前の行インデックスなので Lucene の position length / IDF 問題は存在せず、クエリ側書き換えで足りる。§C-3）
- **形態素解析器のユーザー辞書追加**（現行は形態素解析を使っていない。bge-m3 の疎ベクトルが辞書に無い固有名詞を既に拾えている — 02R §4 で「獅子ヶ鼻湿原・胴腹滝」について確認済み）
- **ベクトル検索の置き換え**（§7 参照）

### 6-4. 評価方法

辞書導入の効果は **`grep_knowledge` 単体の retrieval 指標**で測る。`search_knowledge` の指標（recall@5=0.95）とは別系統にする。

- 指標: **「正式表記1本の grep で gold 編に到達し、かつヒット行数が読める範囲（≦30行）に収まる」比率**
- 本サーベイで測った現状値（辞書329語、最も選択的な語1本）:

| 閾値 | 全体 | A | B | C | D | E | F | G |
|---|---|---|---|---|---|---|---|---|
| ヒット≦20行 | 7/44 | 0/10 | 3/8 | 0/6 | 2/6 | 0/6 | 2/4 | 0/4 |
| ヒット≦30行 | 10/44 | 0/10 | 5/8 | 0/6 | 3/6 | 0/6 | 2/4 | 0/4 |
| ヒット≦50行 | 13/44 | 1/10 | 5/8 | 1/6 | 4/6 | 0/6 | 2/4 | 0/4 |
| ヒット≦100行 | 20/44 | 1/10 | 6/8 | 2/6 | **6/6** | 3/6 | 2/4 | 0/4 |

- 比較対象は **現行の `search_knowledge`（recall@5 = 0.95 = 42/44）**。grep 単体は辞書を入れても最良で 20/44 であり、**置き換えは成立しない**
- 提案 G3（AND 検索）を入れた場合の再計測が次の作業になる

---

## 7. 予想される効果と限界

### 7-1. 質問型ごとの予測（`eval/retrieval_eval_set.jsonl` の具体的な問に当てはめる）

| 型 | 効くか | 根拠と具体例 |
|---|---|---|
| **型A 概念**（10問） | **効かない** | A01「田んぼの中の小さな丘は何でどうできた？」は「九十九島」「流れ山」という語をユーザーが知らないから訊いている。これが語彙ギャップそのもので、LlamaIndex の **"Ask for 'revenue recognition' and you'll miss documents that say 'ASC 606'"** と同型。辞書が発火する A03/A05/A06/A07/A09 はいずれも「鳥海山」（901行）だけで、絞り込みにならない。本サーベイの実測で **≦30行到達 0/10**。**この型は dense＋再ランクの担当で、辞書は無関係** |
| **型B 固有名詞**（8問） | **最も効く** | B05「鳥海ブルーライナーの予約電話番号」は 19行、B06「西浜コテージ村・キャンプ場の所在地と連絡先」は 6行、B08「鳥海イヌワシみらい館の開館時間と入館料」は 8行。**辞書を329語に広げると検出 3/8→7/8、≦30行到達 5/8**。EntityQuestions の DPR 49.7 vs BM25 72.0（§B-1）、KPR の EQ +5.8pt / NQ +0.1pt（§B-1）と整合する。**B03「鳥海山登山ガイド協会に電話番号はあるか」は『無い』ことを答える問いで、27行の grep 結果を読めば電話番号の不在が確認できる。dense 検索より grep のほうが『無い』を示しやすい**という副次的な利点がある |
| **型C 数値**（6問） | **部分的** | C05「滝の小屋の定員と素泊まり料金」は 57行、C06「法体の滝の落差」は辞書拡張で拾えて 37行。一方 C01「公園の面積」C03「利用者数」は**選択的な固有名詞が無い**（「鳥海国定公園」147行では絞れない）。さらに C01/C03 は**値が複数あってどれが正か（28,955ha か 27,523ha か 29,030ha か）を選ぶ問題**で、これは辞書の仕事ではない。実測 ≦30行到達 **0/6**、≦50行まで緩めて 1/6 |
| **型D 表記ゆれ**（6問） | **効く。かつ辞書以外では解けない** | D01 滝ノ小屋→滝の小屋（12行→57行）、D02 万助小舎→万助小屋（5→11）、D03 太平山荘→大平山荘（6→52）、D04 端末崖→末端崖（1→52）、D05 祓川山荘→祓川ヒュッテ（19→38）、D06 竹島潟→竹嶋潟（4→24）。**検出 6/6、gold 編到達 6/6**。重要なのは §6-2(e) のとおり**6件中5件は別称側も0件ではない**こと — 「祓川山荘」で19行ヒットするので現行の0件トリガでは展開が発火せず、県営施設名の文脈だけで答えてしまう。**提案 G1（常時展開）が必要なのはこの型のため** |
| **型E 複数編**（6問） | **絞り込みには効かないが、編ルーティングには効く** | E01「滝の小屋の料金・定員・営業期間・予約先」は 05編と09編の両方が必要。辞書の `primary_docs` が「滝の小屋 → 05, 09」を返せば**LLM が『2編を見る必要がある』と判断できる**。ただし grep のヒット行数は E01 で最大901行（鳥海山が混ざる）、E06 で261行（獅子ヶ鼻湿原）。実測 ≦30行到達 **0/6**。**この型は辞書＋`primary_docs`＋Parent Document Retrieval（02R §5 の提案）の組み合わせで扱う** |
| **型F 正本選択**（4問） | **候補提示までは効く。選択は効かない** | F03「御室小屋の予約開始日」は「御室小屋」14行で引ける（現行辞書に無い語。拡張で救われる）。F04「ねむの丘→大平山荘の運賃」は「ねむの丘→道の駅象潟ねむの丘」8行で引ける。一方 **F01（鳥獣保護区は今いくつ）F02（県別の面積内訳）は固有名詞が「鳥海国定公園」しかなく、147行で絞れない**。かつ F型 の本質は「01と03が挙げる旧値7か所ではなく07編の現行5か所を採る」という**正本の優先順位**であり、これは辞書ではなく **README の正本ルーティング表**の仕事。実測 ≦30行到達 2/4 |
| **型G ナレッジ外**（4問） | **効く（ただし新しい危険も生む）** | G01 銀山温泉・G02 岩木山・G04 秋田竿燈まつりは**辞書に無く grep も0件** → 「ナレッジ外」の高信頼シグナル。**閉じたドメインの辞書は、その外側を検出する装置としても働く**（§A-1 の local gazetteer が曖昧性を減らすのと同じ理屈）。一方 G03「今週末の鳥海山の天気予報」は「鳥海山」で発火して901行を返す＝**辞書が誤った自信を与える**。提案 G2（選択性ゲート）で `too_broad` として遮断する必要がある |

### 7-2. 全体としての予測

1. **ベクトル検索の置き換えは成立しない。** 現行 `search_knowledge` は recall@5 = 0.95（42/44）。辞書を10倍（30→329語）に広げた grep 単体は、ヒット行数を読める範囲（≦30行）に限ると **10/44**、≦100行まで緩めても **20/44**。差は 2倍以上ある。型A（概念）10問に対して ≦30行到達は 0/10 で、**概念質問は構造的に grep で取れない**。これは「答えが逐語で存在するタスクでは grep が勝つ」（AWS/PwC, §D-4）という条件を本コーパスが型Aについて満たしていない、ということである

2. **`grep_knowledge` の補強としては明確に有効。** 効く範囲は型B・型D に集中し、合わせて14問（32%）。辞書拡張で型B の検出が 3/8→7/8 に上がるのは**辞書を作らないと得られない利得**で、疎ベクトルでは代替されない（疎ベクトルは `search_knowledge` 側にしかない）

3. **最大の効果は精度向上ではなく「grep の誤爆と誤った自信の抑制」。** 提案 G2（`line_df` による選択性ゲート）は recall を上げないが、「鳥海山」901行・「獅子ヶ鼻湿原」261行を LLM に投げることを防ぐ。03 §3 のコンテキスト予算（累積約11,000字）と Context Rot の知見（検索文書の過剰投入で QA 精度が 70-75%→55-60%）に照らすと、**これは精度に効く**可能性がある

4. **効果の上限は「数ポイント」のオーダー。** 日本語の同一データでの対照実験（§B-3）が示すとおり、シノニム辞書の寄与は BM25 に対して **Hit Rate@10 +2.68pt / Recall@100 +4.87pt**、一方 dense を入れる寄与は **+14pt超**。桁が違う。辞書は「リランカーやハイブリッドの代わり」ではなく「それらを入れた上での取りこぼし対策」である

### 7-3. 想定されるリスク

| リスク | 具体例 | 対処 |
|---|---|---|
| **部分一致の誤爆** | 自動抽出で「市観光協会」（232行）が「にかほ市観光協会」「由利本荘市観光協会」から、「東北森」「由利森」が「東北森林管理局」等から生成された。楽天の最多エラーも**過剰結合**（272語中64件） | 長さ・DF 比較で断片を除去。人手レビュー必須 |
| **一般語との衝突** | 「中島台」「丸池」「御室」のように固有名詞が一般語の連結で書ける。JensenLab の "wingless"/"toy" 型 | ブロックリスト。保守が主コストになることを織り込む（148k→351k の前例） |
| **Precision の低下** | 楽天は Recall +20.5pt の代わりに **Precision −11.6pt** | grep は「読んで判断」なので precision 低下の害は dense より小さいが、コンテキスト予算を食う |
| **辞書に無い語への過信** | 「辞書に無い＝ナレッジ外」と短絡すると、単に辞書が未整備な固有名詞を「ナレッジ外」と答えてしまう。本サーベイで B07「とびしまマリンプラザ」が抽出漏れしたのが実例 | 「辞書に無い」単独では判定せず、**必ず grep 0件と併せる**。grep が引けるなら辞書の不在は問題にしない |
| **保守コスト** | コーパス更新時に `line_df` が変わる。Sansan は辞書数十万行で index 作成が約20倍悪化 | 本件は329語規模なのでビルド時再計算で足りる。コーパスのハッシュ（`_fingerprint`）に辞書を含めて再生成する |
| **LLM に言い換えを任せると悪化する** | 三菱重工: Hit Rate@10 74%→71%（クエリ拡張）、→66%（HyDE）。SIGIR 2025: 曖昧クエリで Recall@100 −13.10pt | **LLM に自由生成させず、辞書の表層形から選ばせる**（SEAL の制約デコードと同じ思想）。「言い換え語を複数生成させて grep」という当初案は、辞書で語彙を固定する形に改める |

### 7-4. 本サーベイの結論（当初の仮説への回答）

> **仮説**: 閉じたドメインなら固有名詞リスト（スポット名・施設名・団体名・別称）を事前に作って活用できるのではないか

**仮説は正しいが、効く場所が想定と違う。**

- 「ベクトル検索を使わず grep で掴む」方式の**代替としては成立しない**（型A概念 0/10、全体 10〜20/44 対 現行 42/44）
- **`grep_knowledge` の前処理（表記正規化・編ルーティング・選択性ゲート）としては明確に有効**で、型B（3/8→7/8）と型D（6/6、他手段では不可）に効く
- RMIT 2026 の **"Gazetteers are indispensable for spatial grounding rather than being replaced by language models."**（BGE base 0.26→0.84）は、**地名という固有名詞ドメインに限れば**辞書が埋め込みを圧倒することの強い証拠である。ただし同論文の構成は「埋め込みを辞書階層で制約する」neuro-symbolic であって、「辞書で埋め込みを置き換える」ではない。本プロジェクトも同じ形（ハイブリッド検索を残し、grep 側に辞書を置く）に落ち着くべきである
- コード世界の「grep ＋ シンボル索引（LSP/SCIP/tree-sitter）」という二層設計は一次ソースで確認でき（§D-2）、**この二層構造を自然言語に移すなら「grep ＋ 固有名詞辞書」が対応物になる**。ただしコードのシンボル索引は言語サーバが機械的に網羅するのに対し、固有名詞辞書は人手品質に依存する — これが**この対応関係の決定的な非対称**である

---

## 8. 参考文献一覧

### 学術論文（査読・プレプリント）

1. Aho, A. V., Corasick, M. J. (1975). Efficient string matching: an aid to bibliographic search. *Communications of the ACM* 18(6), 333–340. https://dl.acm.org/doi/10.1145/360825.360855 ※本体は HTTP 403。書誌事項と要旨は検索結果で確認
2. Bevilacqua, M., Ottaviano, G., Lewis, P., Yih, W., Riedel, S., Petroni, F. (2022). Autoregressive Search Engines: Generating Substrings as Document Identifiers. arXiv:2204.10628. https://arxiv.org/abs/2204.10628 ／ 本文 https://ar5iv.labs.arxiv.org/html/2204.10628
3. Chen, Q., Zeng, X., Zhu, J., Zhang, Y., Lin, B., Yang, Y., Jiang, D. (2022). Rethinking the Value of Gazetteer in Chinese Named Entity Recognition. NLPCC 2022, LNCS, 285–297. arXiv:2207.02802. https://link.springer.com/content/pdf/10.1007/978-3-031-17120-8_23.pdf
4. Horde-Vo, A., Duckham, M., He, E. (2026). Do We Still Need Gazetteers in the Era of LLMs? Chaining Retrieval with a Spatial Neuro-Symbolic Index. arXiv:2610.05028. https://arxiv.org/html/2610.05028
5. Peshterliev, S., Dupuy, C. (2020). Self-Attention Gazetteer Embeddings for Named-Entity Recognition. arXiv:2004.04060. https://arxiv.org/abs/2004.04060
6. Sciavolino, C., Zhong, Z., Lee, J., Chen, D. (2021). Simple Entity-Centric Questions Challenge Dense Retrievers. EMNLP 2021. https://aclanthology.org/2021.emnlp-main.496/
7. Sevgili, Ö. et al. (2022). Neural Entity Linking: A Survey of Models Based on Deep Learning. *Semantic Web*. arXiv:2006.00575. https://arxiv.org/pdf/2006.00575
8. Shavarani, H., Sarkar, A. (2025). Entity Retrieval for Answering Entity-Centric Questions. KnowledgeNLP@NAACL 2025, 1–17. https://aclanthology.org/2025.knowledgenlp-1.1/ ※PDF 本文の表は取得できず、数値未確認
9. Song, C. H. et al. (2020). Improving Neural Named Entity Recognition with Gazetteers. arXiv:2003.03072. https://arxiv.org/abs/2003.03072 ※F1 の具体値は arXiv 版アブストラクトに記載なし
10. Query Expansion in the Age of Pre-trained and Large Language Models: A Comprehensive Survey (2026). arXiv:2509.07794 / ACM. https://arxiv.org/abs/2509.07794 ／ 本文 https://arxiv.org/html/2509.07794v2
11. LLM-based Query Expansion Fails for Unfamiliar and Ambiguous Queries (2025). SIGIR 2025 short. arXiv:2505.12694. https://arxiv.org/abs/2505.12694 ／ 本文 https://arxiv.org/html/2505.12694v1
12. Yamada, I., Ri, R., Kojima, T., Iwasawa, Y., Matsuo, Y. (2025). Dynamic Injection of Entity Knowledge into Dense Retrievers. arXiv:2507.03922. https://arxiv.org/html/2507.03922v2
13. SlimRAG: Retrieval without Graphs via Entity-Aware Context Selection (2025). arXiv:2506.17288. https://arxiv.org/abs/2506.17288
14. Granata, F., Mongiovì, M. et al. (2026). Enhancing Retrieval-Augmented Generation with Entity Linking for Educational Platforms (ELERAG). arXiv:2512.05967. https://arxiv.org/abs/2512.05967 ／ 本文 https://arxiv.org/html/2512.05967v1
15. Improving dictionary-based named entity recognition with deep learning (2024). *Bioinformatics* 40(Suppl 2), ii45–. ECCB 2024. https://academic.oup.com/bioinformatics/article/40/Supplement_2/ii45/7749086
16. Wang, J., Hu, Y. (2019). Enhancing spatial and textual analysis with EUPEG. arXiv:2007.04524. https://arxiv.org/abs/2007.04524 ※アブストラクトのみ確認
17. Subramanian, A. et al. (AWS) (2025/2026). Keyword search is all you need: Achieving RAG-Level Performance without vector databases using agentic tool use. AAAI 2026. arXiv:2602.23368. https://arxiv.org/html/2602.23368v1
18. Sen, P., Kasturi, R., Lumer, E., Gulati, V., Subbiah, V. (PwC US) (2026). Is Grep All You Need? How Agent Harnesses Reshape Agentic Search. arXiv:2605.15184. https://arxiv.org/html/2605.15184v1
19. Hsu, C., Yang, E., Lin, J. (2026). Rethinking Agentic Search with Pi-Serini: Is Lexical Retrieval Sufficient? arXiv:2605.10848. https://arxiv.org/abs/2605.10848
20. Bhola, I., Krishnan, A., Kurmala, S., NS, M. (2026). Code Isn't Memory: A Structural Codebase Index Inside a Coding Agent. arXiv:2606.22417. https://arxiv.org/abs/2606.22417 ※表の数値は PDF から抽出できず
21. Zhang, F. et al. (2026). CORE-Bench. arXiv:2606.11864. https://arxiv.org/abs/2606.11864
22. Golden-Retriever: High-Fidelity Agentic Retrieval Augmented Generation for Industrial Knowledge Base (2024). arXiv:2408.00798. https://arxiv.org/abs/2408.00798 ※アブストラクトに数値の記載なし

### 日本語の論文・技術資料

23. 楽天グループ (2024). Search Query Refinement for Japanese Named Entity Recognition in E-commerce Domain. NAACL 2024 Industry Track. https://aclanthology.org/2024.naacl-industry.39.pdf
24. 柴田健吾ほか（三菱重工業）(2025). 製造業で取り扱う実データを対象とした RAG の改善. 言語処理学会第31回年次大会 C5-3. https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/C5-3.pdf
25. 西川荘介ほか（ヤフー）(2023). 検索クエリにおける共起情報を活用した非曖昧ドメイン固有語辞書の構築: ランドマークの事例. 言語処理学会第29回年次大会 Q6-10. https://www.anlp.jp/proceedings/annual_meeting/2023/pdf_dir/Q6-10.pdf
26. Acroquest (2026). 日本語RAG検索における省略由来の曖昧クエリ検知. 言語処理学会第32回年次大会 P2-8. https://www.anlp.jp/proceedings/annual_meeting/2026/pdf_dir/P2-8.pdf
27. 弁護士ドットコム (2025). 企業法務向け日本語文書検索評価データセットの構築と分析. 言語処理学会第31回年次大会 P8-14. https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/P8-14.pdf

### 日本語の技術ブログ（数値あり）

28. 中山光樹 (Ahogrammer). Azure AI Searchを使った同義語によるクエリ拡張とその効果. https://hironsan.hatenablog.com/entry/information-retrieval-with-synonyms
29. 中山光樹 (Ahogrammer). ハイブリッド検索で必ずしも検索性能が上がるわけではない. https://hironsan.hatenablog.com/entry/improving-performance-of-hybrid-search
30. エクサ. 第5回：RAGの精度、どう改善する？AIアシスタント「たまちゃん」の改善事例 vol.1. https://www.exa-corp.co.jp/column/generative-ai_column-5.html ※発行年は記事上で確認できず
31. エムスリー 検索基盤チーム. 検索基盤チームのElasticsearch×Sudachi移行戦略と実践. https://www.m3tech.blog/entry/sudachi-es

### 日本語の技術ブログ（数値なし・参考）

32. asken. https://tech.asken.inc/entry/20241204
33. メルカリ. ログデータと言語モデルを用いた同義語辞書の自動構築. https://engineering.mercari.com/blog/entry/20220210-eab9f5d823/
34. Sansan. 大規模同義語辞書でElasticsearchのIndex作成が重くなる問題とその対策. https://buildersbox.corp-sansan.com/entry/2025/08/28/150000
35. コネヒト. 検索システムで再現率向上に取り組んだ話. https://tech.connehito.com/entry/2022/09/27/164009
36. Rista. https://blog.rista.jp/entry/2018/03/27/100100
37. SIOS. 日本語アナライザーの比較. https://elastic.sios.jp/blog/comparison-of-japanese-language-analyzers-performance-verification-of-kuromoji-sudachi-mecab-and-llm/
38. Legalscape. クエリ拡張に使うLLMの違いは、検索性能にどれくらい効くのか. https://tech.legalscape.co.jp/entry/2026/05/29/095159 ※英語データ

### 公式ドキュメント

39. Elasticsearch. Synonym graph token filter. https://www.elastic.co/docs/reference/text-analysis/analysis-synonym-graph-tokenfilter
40. Elasticsearch. Kuromoji tokenizer (`user_dictionary`). https://www.elastic.co/docs/reference/elasticsearch/plugins/analysis-kuromoji-tokenizer
41. Apache Solr. Filters (Synonym Graph Filter). https://solr.apache.org/guide/solr/latest/indexing-guide/filters.html
42. WorksApplications. Sudachi (分割3モード・正規化表記・辞書3種). https://github.com/WorksApplications/Sudachi
43. Microsoft. GraphRAG — Indexing Methods / Overview. https://microsoft.github.io/graphrag/index/methods/ ／ https://microsoft.github.io/graphrag/index/overview/
44. Claude Code docs. Code intelligence plugins / Tools reference. https://code.claude.com/docs/en/plugins/code-intelligence ／ https://code.claude.com/docs/en/tools-reference
45. Claude (公式ブログ, 2026-05-14). How Claude Code works in large codebases. https://claude.com/blog/how-claude-code-works-in-large-codebases-best-practices-and-where-to-start
46. Anthropic Engineering. Effective context engineering for AI agents. https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
47. Anthropic (2024-09-19). Introducing Contextual Retrieval. https://www.anthropic.com/news/contextual-retrieval
48. Cursor docs. Codebase indexing / Search tools (Instant Grep). https://cursor.com/docs/context/codebase-indexing ／ https://cursor.com/docs/agent/tools/search
49. Cursor blog (2025-11-06). Semantic search. https://cursor.com/blog/semsearch
50. Cline (2025-05-27). Why Cline Doesn't Index Your Codebase. https://cline.bot/blog/why-cline-doesnt-index-your-codebase-and-why-thats-a-good-thing
51. Sourcegraph (2026-05-21). Agentic Coding in 2026. https://sourcegraph.com/blog/agentic-coding
52. Sourcegraph docs. Precise Code Navigation (SCIP) / MCP server. https://sourcegraph.com/docs/code-search/code-navigation/precise_code_navigation ／ https://sourcegraph.com/docs/api/mcp
53. Aider. Repository map / ctags→tree-sitter 移行 / `repomap.py`. https://aider.chat/docs/repomap.html ／ https://aider.chat/2023/10/22/repomap.html ／ https://raw.githubusercontent.com/Aider-AI/aider/main/aider/repomap.py
54. Serena MCP. https://github.com/oraios/serena
55. Devin / Windsurf docs. Context awareness (RAG + M-Query). https://docs.devin.ai/desktop/context-awareness/overview

### その他

56. LlamaIndex (2026-01-13). Did Filesystem Tools Kill Vector Search? https://www.llamaindex.ai/blog/did-filesystem-tools-kill-vector-search
57. LlamaIndex (2026-05-26). grep vs. RAG: Choosing the Right Search Strategy for AI Agents. https://www.llamaindex.ai/blog/is-grep-all-you-need-lexical-vs-sematic-search-for-agents
58. Nussbaum, Z. (Nomic AI) (2025-11-14). On the Lost Nuance of Grep vs. Semantic Search. https://www.nuss-and-bolts.com/p/on-the-lost-nuance-of-grep-vs-semantic
59. Zhang, C. (Zilliz/Milvus) (2025-08-25). Why I'm Against Claude Code's Grep-Only Retrieval. https://milvus.io/blog/why-im-against-claude-codes-grep-only-retrieval-it-just-burns-too-many-tokens.md
60. Balog, K. *Entity-Oriented Search*, Chapter 5 Entity Linking. https://link.springer.com/content/pdf/10.1007/978-3-319-93935-3_5.pdf

### 本サーベイで「見つからなかった」もの（創作していない箇所の明示）

- 観光／地域ドメインの日本語RAGで固有名詞 gazetteer 導入の定量評価（§B-6.1）
- `kuromoji user_dictionary` 導入前後の recall/nDCG/MRR 実測（§B-6.2）
- NEologd / SudachiDict のバージョン差による検索精度比較（§B-6.3）
- Solr synonym graph filter の日本語ドメイン定量評価（§B-6.4）
- 大手EC/メディアのシノニム辞書 A/B テスト数値（§B-6.5）
- 言語処理学会で「辞書 × ランキング指標」を直球で扱った論文（§B-6.6）
- 「シンボル索引 = gazetteer」というアナロジーを明示した文献（§D-3）
- Cursor が埋め込み索引を廃止したという公式アナウンス（§D-1）
- Cline が AST/tree-sitter を使うという公式記述（二次情報のみ）
- Boris Cherny の「初期は RAG + local vector db」発言の一次ページ（x.com が HTTP 402）
- Exa の「なぜ埋め込みを使わないか」ブログ、Qodo の grep vs embeddings 実測
- 「vector $0.001/100ms vs agentic $0.02–0.10/2–10秒」等のコスト比較の一次ソース
