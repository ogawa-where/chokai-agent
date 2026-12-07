A（システムの部品・検証で実際に使った手法・モデル・道具・データ）、B（指定の設計書で名前を挙げて設計判断の根拠にした研究・枠組み）、C（採用したアンケート・評価尺度）のいずれかについて、根拠箇所を確認できたものだけを選んだ。関連するだけの文献・比較対象だけのサービス・不採用の候補は含めない。書誌は `related_work_list.md` の該当欄を転記し、「（資料に記載なし）」の表示のみ空欄にした。元一覧にないものは「道具・データ」とし、指定資料にある名称・出所だけを記す（公式URLの未記載欄は空欄）。B は設計根拠の採用を示し、提案された評価や人手確認の実施完了を意味しない。外部検索や書誌の補完はしていない。節番号は各ファイルに印刷された番号を使い、21編の §3.2・§6.3 等と後半の §21.x を区別する。

| 番号 | 書誌／道具・データ | A・B・C | このシステムのどこで使ったか（根拠） | 一行の説明 |
| --- | --- | --- | --- | --- |
| 1（元一覧 2-02） | 著者・題（資料の書誌表記）: Kambhampati, S. et al. LLMs Can't Plan, But Can Help Planning in LLM-Modulo Frameworks。会議／雑誌・媒体: ICML 2024 Position（arXiv 2024-02）。年: 2024。ID／URL: https://arxiv.org/abs/2402.01817 | B | `docs/21_stage2_design.md` §3.2 手順7（LLM-Modulo） | 計画の後に独立したコードで再判定する設計の根拠。特定ソルバーを導入したという意味ではない。 |
| 2（元一覧 1-09） | 著者・題（資料の書誌表記）: Qi, J. et al. TREK: A Travel Reasoning and Evaluation Kit for LLM Agents in Complex Trip Planning。会議／雑誌: 。媒体・版: arXiv 2026-07（v2 2026-08）。年: 2026。ID／URL: https://arxiv.org/abs/2607.26977 | B | `docs/21_stage2_design.md` §3.2 手順7（TREK） | 組んだプランの制約違反を再検査する判断に明記されている。ベンチマーク自体の採用とはしない。 |
| 3（元一覧 3-42） | 著者・題（資料の書誌表記）: Xiao, J. et al. AlpsBench: An LLM Personalization Benchmark for Real-Dialogue Memorization and Preference Alignment。会議／雑誌: 。媒体・版: arXiv 2026-03（v2 2026-05）。年: 2026。ID／URL: https://arxiv.org/abs/2603.26680 | B | `docs/21_stage2_design.md` §6.3「LLM の差分の提案」 | LLM が抽出した嗜好を inferred とし、明示操作と重みを分ける根拠。重みの数値はプロジェクトの仮説。 |
| 4（元一覧 3-63） | 著者・題（資料の書誌表記）: Kim, T. S., Lee, Y., Park, Y., Kim, J., Kim, Y.-H., Kim, J. CUPID: Evaluating Personalized and Contextualized Alignment of LLMs from Interactions。会議／雑誌・媒体: COLM 2025（arXiv 2025-08）。年: 2025。ID／URL: https://arxiv.org/abs/2508.01674 | B | `docs/21_stage2_design.md` §6.3「LLM の差分の提案」 | CUPID が嗜好更新の設計根拠として名前で引用されている。 |
| 5（元一覧 3-31） | 著者・題（資料の書誌表記）: Balog, K., Radlinski, F., Arakelyan, S. Transparent, Scrutable and Explainable User Models for Personalized Recommendation。会議／雑誌・媒体: SIGIR 2019（2019-07）。年: 2019。ID／URL: https://research.google/pubs/transparent-scrutable-and-explainable-user-models-for-personalized-recommendation/ | B | `docs/superpowers/specs/2026-10-25-experience-based-design.md` §2「確認」 | 推定した嗜好を利用者に見せ、訂正できるようにする根拠。 |
| 6（元一覧 5-23） | 著者: 。題: ；資料内の呼称: 4E。会議／雑誌: 。年: 。ID／URL: 。 | B | `docs/superpowers/specs/2026-10-25-experience-based-design.md` §1 対応表；`docs/21_stage2_design.md` §21.34 | 審美・教育・脱日常を6次元への対応付けに参照。原尺度をそのまま実装したものではない。 |
| 7（元一覧 6-24） | 著者: 。題: ；資料内の呼称: MTE。会議／雑誌: 。年: 。ID／URL: 。 | B | `docs/superpowers/specs/2026-10-25-experience-based-design.md` §1 対応表；`docs/superpowers/specs/2026-10-25-survey-questionnaire.md`「第1版から削った項目と理由」 | 知識・リフレッシュ・地元文化・新奇性を価値軸の設計に参照。MTE の期待6項目は後の質問票で削除されており、採用尺度 C には数えない。 |
| 8（元一覧 5-25） | 著者: Ham（フルネームは）。題: ；資料内の呼称: TORE。会議／雑誌: 。年: 。ID／URL: 。 | B | `docs/superpowers/specs/2026-10-25-experience-based-design.md` §4「テーマのある1日の組み立て」 | Ham の TORE の「主題」を、テーマの一文を置く設計の根拠にする。専門家評価の実施済みとはしない。 |
| 9（元一覧 6-25） | 著者: Voutsa ら。題: ；資料内の呼称: Voutsa ら 2025。会議／雑誌: 。年: 2025。ID／URL: 。 | B | `docs/superpowers/specs/2026-10-25-experience-based-design.md` §3「LLM の下書き」 | タグの下書きをまとめず1件ずつ生成する方針の根拠。人による確認完了を示すものではない。 |
| 10（元一覧 6-26） | 著者: Törnberg。題: ；資料内の呼称: Törnberg 2024。会議／雑誌: 。年: 2024。ID／URL: 。 | B | `docs/superpowers/specs/2026-10-25-experience-based-design.md` §3「人の確認」 | プロンプト固定後に LLM と人の一致を報告する設計の根拠。一致評価の実施済みとはしない。 |
| 11（元一覧 5-26） | 著者・機関: 環境省。題: 熱中症予防情報サイト。会議／雑誌: （資料に記載なし；公的情報サイト）。年: ；資料の取得日 2026-10-12。ID／URL: https://www.wbgt.env.go.jp/wbgt.php。 | B | `docs/21_stage2_design.md` §19.1「熱中症の注意（GATE-WX-7）」 | 気温の参考値を注意判定の境界に採用。WBGT の実測・取得とは区別する。 |
| 12（元一覧 6-06） | 著者・題（資料の書誌表記）: Pu, P., Chen, L., Hu, R. A user-centric evaluation framework for recommender systems（ResQue）。会議／雑誌・媒体: RecSys 2011。年: 2011。ID／URL: https://doi.org/10.1145/2043932.2043962 | C | `docs/superpowers/specs/2026-10-25-survey-questionnaire.md` §2 項目2-3・2-4・2-6；`docs/superpowers/specs/2026-10-25-experience-based-design.md` §6 | 推薦の的確さ・新しい発見・利用意図の項目に採用。質問票で削除された信頼等まで採用扱いにしない。 |
| 13（道具・データ） | ruri-v3-310m（`cl-nagoya/ruri-v3-310m`）。出所：モデルカード https://huggingface.co/cl-nagoya/ruri-v3-310m （11編 参考文献#42） | A | `docs/02R_retrieval_results.md` §1・§3；`README.md` 開発時の注意 | 地域ナレッジの密ベクトル検索。現在の構成では CPU で実行する。 |
| 14（道具・データ） | bge-m3（`BAAI/bge-m3`）。出所：BAAI のモデル識別子（02R §1）。公式URL： | A | `docs/02R_retrieval_results.md` §1；`docs/03_tools_and_eval.md` §1；`README.md` 開発時の注意 | lexical weights による疎検索を密検索と融合する。BM25 を使ったとは記さない。 |
| 15（道具・データ） | RRF（検索順位の融合）。原典の公式出所： | A | `docs/03_tools_and_eval.md` §2.1 設計判断5；`backend/app/catalog/knowledge_store.py` `search` のコメント（k=60） | 密・疎の検索結果を融合する実装手法。元一覧に原典書誌がないため論文書誌を補わない。 |
| 16（道具・データ） | bge-reranker-v2-m3（`BAAI/bge-reranker-v2-m3`）。出所：BAAI のモデル識別子（02R §1）。公式URL： | A | `docs/02R_retrieval_results.md` §4・§6.6；`docs/03_tools_and_eval.md` §3 R12 | 検索スパイクで top-20 の再順位付けに実使用。後に ruri へ変更されており、現行の既定モデルとはしない。 |
| 17（道具・データ） | ruri-v3-reranker-310m（`cl-nagoya/ruri-v3-reranker-310m`）。出所：モデルカード https://huggingface.co/cl-nagoya/ruri-v3-reranker-310m （11編 参考文献#53） | A | `docs/03_tools_and_eval.md` §3 R12；`backend/app/catalog/knowledge_store.py` `Reranker` | 再順位付けの実装に採用。既定 off の任意機能であり、常時使っているとはしない。 |
| 18（道具・データ） | Qwen3.8-27B（原モデル `Qwen/Qwen3.8-27B`、採用重み `cyankiwi/Qwen3.8-27B-AWQ-INT4`）。出所：05編 §8 のモデル識別子。公式URL： | A | `docs/05_llm.md` §8・§9；`README.md` 主な機能・モデル切替 | 自由文から条件・嗜好を取り出し、説明文を生成する既定モデル。thinking OFF。 |
| 19（道具・データ） | vLLM。出所：README の vLLM サービス、05編 §8.1 の起動構成。公式URL： | A | `README.md` 構成・起動；`docs/05_llm.md` §8.1；`docs/21_stage2_design.md` §21.63 | ローカル LLM を配信し、バックエンドから呼び出す。 |
| 20（道具・データ） | OSRM／OpenStreetMap（OSM）の東北道路網。出所：README の `make osrm-build` と OSRM 車・徒歩サービス。公式URL： | A | `README.md`「ルート検索（OSRM）」；`docs/21_stage2_design.md` §21.35「移動時間」 | 地図上の道順を返す。別に、計画内の移動時間は OSRM table による事前計算表を使う。 |
| 21（道具・データ） | 気象庁の予報JSON・防災情報XML（`extra.xml`・`eqvol_l.xml`）。出所：気象庁（設計書 §5.3）。 | A | `docs/21_stage2_design.md` §5.3「天気・警報・火山の取得」・§4.3；`README.md` 主な機能 | 訪問日の予報と、市町村の警報・鳥海山の火山情報を成立判定に使う。 |
| 22（道具・データ） | 国土地理院の地図タイル。出所：国土地理院（README 主な機能）。公式URL： | A | `README.md` 主な機能；`docs/21_stage2_design.md` §2.2 | 地図表示の背景データ。座標についても地理院地図を第一の読み取り元に指定している。 |

## 論文で書誌を確かめる必要があるもの

元一覧の確認一覧のうち、上表に採録したものだけを示す。

- 2-02（LLM-Modulo）：省略された著者情報。
- 1-09（TREK）：未記載の書誌項目と省略された著者情報。
- 3-42（AlpsBench）：正式な掲載先（SIGIR 2026 は未確認）、未記載の書誌項目と省略された著者情報。
- 5-23（4E）・6-24（MTE）：原典の著者・正式題・掲載先・年・ID／URL。
- 5-25（TORE／Ham）：正式な著者表記・題・年・掲載先・ID／URL。
- 6-25（Voutsa ら 2025）・6-26（Törnberg 2024）：どの研究かの特定、未記載の題・掲載先・ID／URL（Voutsa は省略された著者情報も）。
- 5-26（環境省 熱中症予防情報サイト）：元一覧で未記載の書誌項目。取得日を公開年にしない。
- 6-06（ResQue）：採用項目の原文、引用する版、利用条件、本研究での変更範囲（元一覧は書誌のみ）。
