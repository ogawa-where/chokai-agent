# 論文用の先行研究・サービスリスト

作成日: 2026-11-02。指定されたリポジトリ資料の記載だけを整理した。外部検索・リンク先の閲覧・保存 PDF 本文の追加調査は行っていない。資料の事実確認を独立に保証する一覧ではない。

「要約」は資料に書かれた内容、「本研究との関係」は今回の研究設定との比較・位置付けであり、新たな実証結果ではない。書誌の著者・題が一つのセルにある場合は原表記を保った。arXiv の公開年と会議年は区別し、資料にない著者のフルネーム・題・会場・ID を補完していない。記載がない項目は「（資料に記載なし）」とした。

学術文献に加え、指定資料で研究の根拠に使われる企業技術記事・行政報告・書誌不詳の枠組みも1〜6に種別を示して収録した。7はサービス単位であり、紹介記事自体を学術的な効果検証とは扱わない。複数分類に関係する文献は主分類に1回収録する。日本語版・英語版として別書誌がある報告は両方を残す。網羅的な新規文献調査ではなく、指定資料から本研究の関連研究に使う候補を抽出したリストである。

**重要な区別**: 本研究は利用直後のプランの一致・期待・満足を測る。訪問後の体験満足や実際の安全行動を測ったことにはならない。ログインなしの汎用 ChatGPT の比較条件に、記憶・agent・外部アプリ等の機能を資料からそのまま移して解釈しない。資料の「見つからなかった」は先例の不存在の証明にしない。

## 読み取り対象と扱い

| 指定資料 | 本リストでの扱い |
| --- | --- |
| `docs/14_travel_planning_research.md` | 本文の引用・参考文献表から抽出 |
| `docs/17_preference_learning.md` | 本文の引用・参考文献表から抽出 |
| `docs/19_preference_learning_deep.md` | 本文の引用・参考文献表から抽出 |
| `docs/19b_preference_learning_supplement.md` | 本文の引用・参考文献表から抽出 |
| `docs/09_gazetteer_survey.md` | 本文の引用・参考文献表から抽出 |
| `docs/10_frontier_lab_retrieval.md` | 本文の引用・参考文献表から抽出 |
| `docs/11_retrieval_sota_2026.md` | 本文の引用・参考文献表から抽出 |
| `docs/18_presentation_and_maps.md` | 本文の引用・参考文献表から抽出 |
| `docs/20_nature_park_and_hiking_apps.md` | 本文の引用・参考文献表から抽出 |
| `docs/20b_nature_park_supplement.md` | 本文の引用・参考文献表から抽出 |
| `docs/13_travel_service_survey.md` | 本文の引用・参考文献表から抽出 |
| `docs/15_global_travel_ai_services.md` | 本文の引用・参考文献表から抽出 |
| `docs/16_japan_travel_ai_services.md` | 本文の引用・参考文献表から抽出 |
| `docs/research/prior/README.md` | README の草稿紹介のみ。保存 PDF を出版済み論文とは扱わない |
| `docs/superpowers/specs/2026-10-25-experience-based-design.md` | 4E・DoVE・MTE・TORE、ResQue、タグ付けの引用を抽出。リンク先の未指定サーベイには範囲を広げない |
| `docs/21_stage2_design.md` | 文献・公的根拠の引用箇所のみ確認。実装の試験結果・模擬満足率は外部先行研究として収録しない |

## 件数

| 分類 | 件数 |
| --- | ---: |
| 1. LLM による旅行計画・旅程生成（ベンチマーク・エージェント） | 14 |
| 2. 制約充足・実行可能性（LLM＋記号的な計画・検証） | 16 |
| 3. 対話型推薦と嗜好の聞き取り（会話型推薦、質問の選び方、価値・体験価値） | 68 |
| 4. 検索拡張生成（RAG）・地域知識・幻覚の抑制 | 20 |
| 5. 観光・自然公園・地域観光の情報提供とミスマッチ（体験価値、観光の満足） | 26 |
| 6. 評価方法（ユーザー評価の尺度・LLM 判定） | 26 |
| 7. 実在のサービス（学術文献と区別） | 63 |
| 合計 | 233 |

1〜6の件数は学術論文だけの数ではなく、上記の技術・行政資料と書誌不詳の枠組みを含む。7はサービス単位。

## 1. LLM による旅行計画・旅程生成（ベンチマーク・エージェント）

### 1-01　Xie, J. et al. TravelPlanner: A Benchmark for Real-World Planning with Language Agents

- **書誌**: 著者・題（資料の書誌表記）: Xie, J. et al. TravelPlanner: A Benchmark for Real-World Planning with Language Agents。会議／雑誌・媒体: ICML 2024（arXiv 2024-02）。年: 2024。ID／URL: https://arxiv.org/abs/2402.01622
- **要約**: TravelPlanner は現実的な旅行要求に対し、常識制約・ハード制約と全制約通過率で言語エージェントを評価する。
- **本研究との関係**: 旅行計画の正確さ・実行可能性を扱う点は共通し、本研究は鳥海の日帰り計画と現地参加者の主観ミスマッチも測る。
- **出典**: `docs/14_travel_planning_research.md`「A-1 TravelPlanner（ベンチマーク）」、参考文献表 #1

### 1-02　Tang, Y. et al. ITINERA: Integrating Spatial Optimization with Large Language Models for Open-domain Urban Itinerary Planning

- **書誌**: 著者・題（資料の書誌表記）: Tang, Y. et al. ITINERA: Integrating Spatial Optimization with Large Language Models for Open-domain Urban Itinerary Planning。会議／雑誌・媒体: EMNLP 2024 Industry（arXiv 2024-02、v5 2025-01）。年: 2024／2025。ID／URL: https://arxiv.org/abs/2402.07204
- **要約**: ITINERA は要求分解・埋め込み検索・空間最適化・文章生成を組み合わせる都市旅程計画。
- **本研究との関係**: 地域の候補選択と経路計算の分担は共通し、本研究は営業時間等の実行可能性と体験価値の一致も重視する。
- **出典**: `docs/14_travel_planning_research.md`「A-6 ITINERA（ItiNera）」、参考文献表 #7

### 1-03　Chen, A. et al. TravelAgent: An AI Assistant for Personalized Travel Planning

- **書誌**: 著者・題（資料の書誌表記）: Chen, A. et al. TravelAgent: An AI Assistant for Personalized Travel Planning。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2024-09。年: 2024。ID／URL: https://arxiv.org/abs/2409.08069
- **要約**: TravelAgent はツール・推薦・計画・記憶を持ち、行程はアルゴリズムで組み立てる。
- **本研究との関係**: 対話と計画コードを組み合わせる点は共通し、本研究は自然公園の安全・季節と過ごし方のミスマッチを測る。
- **出典**: `docs/14_travel_planning_research.md`「A-8 TravelAgent」、参考文献表 #9

### 1-04　Shen, Y. et al. TripTailor: A Real-World Benchmark for Personalized Travel Planning

- **書誌**: 著者・題（資料の書誌表記）: Shen, Y. et al. TripTailor: A Real-World Benchmark for Personalized Travel Planning。会議／雑誌・媒体: Findings of ACL 2025（arXiv 2025-08）。年: 2025。ID／URL: https://arxiv.org/abs/2508.01432
- **要約**: TripTailor は実旅程を使い、実行可能性・合理性をルールで、個人化を LLM 等で評価する。
- **本研究との関係**: 実行可能性と個人化を分ける点は共通し、本研究は参加者本人の価値と満足を現地で測る。
- **出典**: `docs/14_travel_planning_research.md`「A-9 TripTailor」、参考文献表 #10

### 1-05　Oh, J., Kim, E., Oh, A. Flex-TravelPlanner: A Benchmark for Flexible Planning with Language Agents

- **書誌**: 著者・題（資料の書誌表記）: Oh, J., Kim, E., Oh, A. Flex-TravelPlanner: A Benchmark for Flexible Planning with Language Agents。会議／雑誌・媒体: ICLR 2025 Workshop（arXiv 2025-06）。年: 2025。ID／URL: https://arxiv.org/abs/2506.04649
- **要約**: Flex-TravelPlanner は多ターンで条件を追加した際の、既存制約の破壊や優先順位の誤りを調べる。
- **本研究との関係**: 対話で計画を修正する点は共通し、本研究は日帰り体験の条件全体をコードで再検査する。
- **出典**: `docs/14_travel_planning_research.md`「A-10 Flex-TravelPlanner（多ターンでの修正）」、参考文献表 #11

### 1-06　Choi, J. et al. ATLAS: Constraints-Aware Multi-Agent Collaboration for Real-World Travel Planning

- **書誌**: 著者・題（資料の書誌表記）: Choi, J. et al. ATLAS: Constraints-Aware Multi-Agent Collaboration for Real-World Travel Planning。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-09。年: 2025。ID／URL: https://arxiv.org/abs/2509.25586
- **要約**: ATLAS は制約管理と批評を分けた複数エージェント構成で旅行計画を扱う。
- **本研究との関係**: 旅行条件の維持は共通の課題だが、本研究は地域知識と計画コードを組み合わせる構成を評価する。
- **出典**: `docs/14_travel_planning_research.md`「A-10 Flex-TravelPlanner（多ターンでの修正）」、参考文献表 #12

### 1-07　Cheng, X. et al. Beyond Itinerary Planning: A Real-World Benchmark for Multi-Turn and Tool-Using Travel Tasks（TravelBench）

- **書誌**: 著者・題（資料の書誌表記）: Cheng, X. et al. Beyond Itinerary Planning: A Real-World Benchmark for Multi-Turn and Tool-Using Travel Tasks（TravelBench）。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-12（v3 2026-04）。年: 2025／2026。ID／URL: https://arxiv.org/abs/2512.22673
- **要約**: TravelBench は多ターン・ツール利用を伴う現実の旅行タスクを対象とする。
- **本研究との関係**: 対話とツールを使う点は共通し、本研究は鳥海での日帰り計画と現地利用者の満足に対象を絞る。
- **出典**: `docs/14_travel_planning_research.md`「A-11 対話型・多ターン（聞き返し）」、参考文献表 #14

### 1-08　Qin, T. et al. COMPASS: Benchmarking Constrained Optimization in LLM Agents

- **書誌**: 著者・題（資料の書誌表記）: Qin, T. et al. COMPASS: Benchmarking Constrained Optimization in LLM Agents。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-10（v2 2026-04）。年: 2025／2026。ID／URL: https://arxiv.org/abs/2510.07043 同一 arXiv ID の別題表記: COMPASS: A Multi-Turn Benchmark for Tool-Mediated Planning & Preference Optimization（19編 §6 #9）。題の版差は未解決。
- **要約**: COMPASS は米国の国立公園の旅行で、制約を満たす計画と好みを最適化した計画の隔たりを扱う（資料は要旨中心）。
- **本研究との関係**: 自然公園で制約と嗜好を分ける点は近く、本研究は地域特化の日帰り体験と主観ミスマッチを現地で測る。
- **出典**: `docs/14_travel_planning_research.md`「A-11 対話型・多ターン（聞き返し）」、参考文献表 #15；補足: 19_preference_learning_deep.md「2.1 (b) 多ターンで LLM が前の嗜好を壊す問題」「6. 参考文献」#9

### 1-09　Qi, J. et al. TREK: A Travel Reasoning and Evaluation Kit for LLM Agents in Complex Trip Planning

- **書誌**: 著者・題（資料の書誌表記）: Qi, J. et al. TREK: A Travel Reasoning and Evaluation Kit for LLM Agents in Complex Trip Planning。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2026-07（v2 2026-08）。年: 2026。ID／URL: https://arxiv.org/abs/2607.26977
- **要約**: TREK は解けないことが証明された要求も含み、LLM 判定を使わない決定的な評価器を備える。
- **本研究との関係**: 実行不能な要求を区別する点は共通し、本研究は現地参加者の価値との一致も評価する。
- **出典**: `docs/14_travel_planning_research.md`「A-12 2026年の新しいベンチマーク」、参考文献表 #17

### 1-10　Shen, Y. et al. TRIP-Bench: A Benchmark for Long-Horizon Interactive Agents in Real-World Scenarios

- **書誌**: 著者・題（資料の書誌表記）: Shen, Y. et al. TRIP-Bench: A Benchmark for Long-Horizon Interactive Agents in Real-World Scenarios。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2026-02。年: 2026。ID／URL: https://arxiv.org/abs/2602.01675
- **要約**: TRIP-Bench は長い対話と多数のツール呼び出しを要する旅行タスクを扱う。
- **本研究との関係**: 対話エージェントの計画を扱う点は共通し、本研究は日帰りの地域体験という短い範囲を扱う。
- **出典**: `docs/14_travel_planning_research.md`「A-12 2026年の新しいベンチマーク」、参考文献表 #18

### 1-11　Yuan, D. et al. Decoupled Travel Planning with Behavior Forest

- **書誌**: 著者・題（資料の書誌表記）: Yuan, D. et al. Decoupled Travel Planning with Behavior Forest。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2026-04。年: 2026。ID／URL: https://arxiv.org/abs/2604.21354
- **要約**: Behavior Forest はサブタスクごとの行動木により旅行計画を分解する（改善値の絶対・相対の区別は資料で未確認）。
- **本研究との関係**: 計画処理を分ける点は共通し、本研究は地域の検索・計画コードを用いる。
- **出典**: `docs/14_travel_planning_research.md`「A-12 2026年の新しいベンチマーク」、参考文献表 #20

### 1-12　佐藤京也・大萩雅也・山崎天・水本智也・吉川克正. ロボット対話によるインタラクティブ観光プランニング

- **書誌**: 著者・題（資料の書誌表記）: 佐藤京也・大萩雅也・山崎天・水本智也・吉川克正. ロボット対話によるインタラクティブ観光プランニング。会議／雑誌・媒体: 言語処理学会 第30回年次大会 P5-11, 2024-03。年: 2024。ID／URL: https://anlp.jp/proceedings/annual_meeting/2024/pdf_dir/P5-11.pdf
- **要約**: 13本の作り置きコースを対話ロボットが選び、経路説明に NAVITIME API を使うが、地点の取り違え等も報告する。
- **本研究との関係**: 日本語の対話観光計画は共通し、本研究は鳥海の体験から日帰りプランを組み、汎用 ChatGPT と比較する。
- **出典**: `docs/14_travel_planning_research.md`「A-13 日本語・日本の観光地での研究」、参考文献表 #22

### 1-13　Yoshikawa, K. et al. Developing Interactive Tourism Planning: A Dialogue Robot System Powered by a Large Language Model

- **書誌**: 著者・題（資料の書誌表記）: Yoshikawa, K. et al. Developing Interactive Tourism Planning: A Dialogue Robot System Powered by a Large Language Model。会議／雑誌・媒体: DRC2023 / arXiv 2023-12。年: 2023。ID／URL: https://arxiv.org/abs/2312.13545
- **要約**: DRC2023 の対話ロボットによる観光計画で、資料は上記日本語報告の英語版として紹介する。
- **本研究との関係**: 対話による観光支援は共通し、本研究は現地スマホ利用と体験価値のミスマッチを対象とする。
- **出典**: `docs/14_travel_planning_research.md`「A-13 日本語・日本の観光地での研究」、参考文献表 #23

### 1-14　Chen, J. et al. Trip+: Benchmarking Agents in Personalized Interactive Travel Planning

- **書誌**: 著者・題（資料の書誌表記）: Chen, J. et al. Trip+: Benchmarking Agents in Personalized Interactive Travel Planning。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2026-06。年: 2026。ID／URL: https://arxiv.org/abs/2606.21169
- **要約**: Trip+ は対話が進む際の意図保持・硬い制約・柔らかい嗜好を旅行計画で評価する（書誌と本文要約による確認）。
- **本研究との関係**: 嗜好を保つ対話計画は共通し、本研究はペースを含む過ごし方と現地参加者の評価を扱う。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #8

## 2. 制約充足・実行可能性（LLM＋記号的な計画・検証）

### 2-01　Hao, Y., Chen, Y., Zhang, Y., Fan, C. Large Language Models Can Solve Real-World Planning Rigorously with Formal Verification Tools

- **書誌**: 著者・題（資料の書誌表記）: Hao, Y., Chen, Y., Zhang, Y., Fan, C. Large Language Models Can Solve Real-World Planning Rigorously with Formal Verification Tools。会議／雑誌・媒体: NAACL 2025（arXiv 2024-04、v3 2025-01）。年: 2025／2024。ID／URL: https://aclanthology.org/2025.naacl-long.176 / https://arxiv.org/abs/2404.11891
- **要約**: 自然文を形式化し、Z3 による探索・検証と矛盾理由を用いた対話修復を組み合わせる。
- **本研究との関係**: LLM とコードの分担は共通し、本研究は自由なコード生成ではなく地域の固定された検索・計画処理を用いる。
- **出典**: `docs/14_travel_planning_research.md`「A-2 LLM＋形式的ソルバー（SMT）— Hao ら」、参考文献表 #2

### 2-02　Kambhampati, S. et al. LLMs Can't Plan, But Can Help Planning in LLM-Modulo Frameworks

- **書誌**: 著者・題（資料の書誌表記）: Kambhampati, S. et al. LLMs Can't Plan, But Can Help Planning in LLM-Modulo Frameworks。会議／雑誌・媒体: ICML 2024 Position（arXiv 2024-02）。年: 2024。ID／URL: https://arxiv.org/abs/2402.01817
- **要約**: LLM を単独の計画器・自己検証器とせず、外部検証器と結合する立場論文。
- **本研究との関係**: 外部検証を使う点は共通し、本研究は地域知識と価値の聞き取りを含む実装を利用者間で比較する。
- **出典**: `docs/14_travel_planning_research.md`「A-3 LLM-Modulo（Kambhampati ら）」、参考文献表 #3

### 2-03　Gundawar, A. et al. Robust Planning with LLM-Modulo Framework: Case Study in Travel Planning

- **書誌**: 著者・題（資料の書誌表記）: Gundawar, A. et al. Robust Planning with LLM-Modulo Framework: Case Study in Travel Planning。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2024-05（ワークショップ論文）。年: 2024。ID／URL: https://arxiv.org/abs/2405.20625
- **要約**: 旅程をコードの批評器で検査し、指摘を LLM に返して反復修正する。
- **本研究との関係**: コードで違反を検出する点は共通し、本研究は計画の組み立てもコードに担わせる。
- **出典**: `docs/14_travel_planning_research.md`「A-3 LLM-Modulo（Kambhampati ら）」、参考文献表 #4

### 2-04　（南京大学 LAMDA ほか）ChinaTravel: An Open-Ended Travel Planning Benchmark with Compositional Constraint Validation for Language Agents

- **書誌**: 著者・題（資料の書誌表記）: （南京大学 LAMDA ほか）ChinaTravel: An Open-Ended Travel Planning Benchmark with Compositional Constraint Validation for Language Agents。会議／雑誌・媒体: ICLR 2026（arXiv 2024-12、v4 2025-09）。年: 2026／2024／2025。ID／URL: https://arxiv.org/abs/2412.13682 補遺の著者表記: Shao, J. et al.（19b編 §5 #18；全著者は（資料に記載なし））。
- **要約**: ChinaTravel は実利用者の要求と DSL の制約検証を備え、自然文から制約への翻訳を失敗要因として分析する。
- **本研究との関係**: 要求の構造化と検証は共通し、本研究は自然公園の季節・規則・安全と過ごし方に対象を絞る。
- **出典**: `docs/14_travel_planning_research.md`「A-4 ChinaTravel」、参考文献表 #5；補足: 19b_preference_learning_supplement.md「5. 参考文献」#18

### 2-05　Ju, D. et al. To the Globe (TTG): Towards Language-Driven Guaranteed Travel Planning

- **書誌**: 著者・題（資料の書誌表記）: Ju, D. et al. To the Globe (TTG): Towards Language-Driven Guaranteed Travel Planning。会議／雑誌・媒体: EMNLP 2024 Demo（arXiv 2024-10）。年: 2024。ID／URL: https://arxiv.org/abs/2410.16456
- **要約**: TTG は LLM の要求解釈を記号形式へ写し、MILP ソルバーで旅程を求める。
- **本研究との関係**: 言語解釈と計画計算を分ける点は共通し、本研究は地域内の日帰り体験を固定コードで組む。
- **出典**: `docs/14_travel_planning_research.md`「A-5 TTG（To the Globe）」、参考文献表 #6

### 2-06　Zhai, A., Awasthi, P. Optimizing LLM-based trip planning

- **書誌**: 著者・題（資料の書誌表記）: Zhai, A., Awasthi, P. Optimizing LLM-based trip planning。会議／雑誌・媒体: Google Research Blog 2025-06。年: 2025。ID／URL: https://research.google/blog/optimizing-llm-based-trip-planning/
- **要約**: 【企業技術ブログ】LLM の案を営業時間・移動時間と照合し、日内の動的計画法と日間の局所探索で修正する（定量評価なし）。
- **本研究との関係**: 日帰り計画をコードで検査・調整する点は共通し、本研究は自然公園の地域知識と現地比較評価を加える。
- **出典**: `docs/14_travel_planning_research.md`「A-7 Google「Optimizing LLM-based trip planning」」、参考文献表 #8

### 2-07　de la Rosa, T. et al. TRIP-PAL: Travel Planning with Guarantees by Combining Large Language Models and Automated Planners（LLM が情報を集めて構造化し、自動プランナーが計画する。数値は未確認）

- **書誌**: 著者・題（資料の書誌表記）: de la Rosa, T. et al. TRIP-PAL: Travel Planning with Guarantees by Combining Large Language Models and Automated Planners（LLM が情報を集めて構造化し、自動プランナーが計画する。数値は未確認）。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2024-06。年: 2024。ID／URL: https://arxiv.org/abs/2406.10196
- **要約**: TRIP-PAL は LLM が情報収集・構造化し、自動プランナーが計画する（数値は資料で未確認）。
- **本研究との関係**: LLM と計画器を分ける点は共通し、本研究は鳥海の地域知識と過ごし方の一致を扱う。
- **出典**: `docs/14_travel_planning_research.md`「5. 参考文献」、参考文献表 #21

### 2-08　吉田倖・野末慎之介・阿部香央莉・赤間怜奈・鈴木潤. 旅費制約を考慮したマルチエージェントによる旅行計画生成システムの有効性検証

- **書誌**: 著者・題（資料の書誌表記）: 吉田倖・野末慎之介・阿部香央莉・赤間怜奈・鈴木潤. 旅費制約を考慮したマルチエージェントによる旅行計画生成システムの有効性検証。会議／雑誌・媒体: JSAI2025 4G3-GS-6-01, 2025-05。年: 2025。ID／URL: https://www.jstage.jst.go.jp/article/pjsai/JSAI2025/0/JSAI2025_4G3GS601/_article/-char/ja/
- **要約**: 旅費管理エージェントが修正を依頼する方式だが、旅費制約を満たす計画を生成できなかったと要旨で報告する。
- **本研究との関係**: 制約を守る旅行計画は共通し、本研究は LLM 間の修正ではなくコードで成立を判定する。
- **出典**: `docs/14_travel_planning_research.md`「A-13 日本語・日本の観光地での研究」、参考文献表 #24

### 2-09　Gavalas, D. et al. A survey on algorithmic approaches for solving tourist trip design problems

- **書誌**: 著者・題（資料の書誌表記）: Gavalas, D. et al. A survey on algorithmic approaches for solving tourist trip design problems。会議／雑誌・媒体: Journal of Heuristics 20(3):291–328, 2014（書誌のみ確認）。年: 2014。ID／URL: https://doi.org/10.1007/s10732-014-9242-5
- **要約**: 【書誌のみ】観光旅程設計問題を解くアルゴリズムのサーベイ。
- **本研究との関係**: 時間制約下で体験を選ぶ問題は共通し、本研究は対話による価値の把握と地域知識を組み合わせる。
- **出典**: `docs/14_travel_planning_research.md`「B-1 TTDP と OPTW の定式化」、参考文献表 #27

### 2-10　Vansteenwegen, P., Souffriau, W., Van Oudheusden, D. The orienteering problem: A survey

- **書誌**: 著者・題（資料の書誌表記）: Vansteenwegen, P., Souffriau, W., Van Oudheusden, D. The orienteering problem: A survey。会議／雑誌・媒体: EJOR, 2011（書誌のみ確認）。年: 2011。ID／URL: https://doi.org/10.1016/j.ejor.2010.03.045
- **要約**: 【書誌のみ】オリエンテーリング問題のサーベイ。
- **本研究との関係**: 限られた時間で地点を選ぶ定式化は関係するが、本研究は体験価値の聞き取りと現地利用者評価を含む。
- **出典**: `docs/14_travel_planning_research.md`「B-1 TTDP と OPTW の定式化」、参考文献表 #28

### 2-11　Gunawan, A., Lau, H. C., Vansteenwegen, P. Orienteering Problem: A survey of recent variants, solution approaches and applications

- **書誌**: 著者・題（資料の書誌表記）: Gunawan, A., Lau, H. C., Vansteenwegen, P. Orienteering Problem: A survey of recent variants, solution approaches and applications。会議／雑誌・媒体: EJOR, 2016（書誌のみ確認）。年: 2016。ID／URL: https://doi.org/10.1016/j.ejor.2016.04.059
- **要約**: 【書誌のみ】オリエンテーリング問題の変種・解法・応用のサーベイ。
- **本研究との関係**: 訪問先選択の制約最適化は関係するが、本研究は自然公園の日帰り対話計画を対象とする。
- **出典**: `docs/14_travel_planning_research.md`「B-1 TTDP と OPTW の定式化」、参考文献表 #29

### 2-12　Vansteenwegen, P., Souffriau, W., Vanden Berghe, G., Van Oudheusden, D. Iterated local search for the team orienteering problem with time windows

- **書誌**: 著者・題（資料の書誌表記）: Vansteenwegen, P., Souffriau, W., Vanden Berghe, G., Van Oudheusden, D. Iterated local search for the team orienteering problem with time windows。会議／雑誌・媒体: Computers & Operations Research, 2009（数値は 31 の再実装報告から引用）。年: 2009。ID／URL: https://doi.org/10.1016/j.cor.2009.03.008
- **要約**: 時間窓付きチームオリエンテーリングへの反復局所探索（性能値は Buijs の再実装による二次確認）。
- **本研究との関係**: 営業時間・持ち時間の扱いは共通し、本研究は LLM との役割分担と価値の一致を評価する。
- **出典**: `docs/14_travel_planning_research.md`「B-1 TTDP と OPTW の定式化」、参考文献表 #30

### 2-13　Buijs, R. Implementation of an iterated local search heuristic for the team orienteering problem with time windows

- **書誌**: 著者・題（資料の書誌表記）: Buijs, R. Implementation of an iterated local search heuristic for the team orienteering problem with time windows。会議／雑誌・媒体: Erasmus University Rotterdam 学士論文, 2015-07。年: 2015。ID／URL: https://thesis.eur.nl/pub/30280/Buijs.pdf
- **要約**: 【学士論文】時間窓付きチームオリエンテーリングの反復局所探索を再実装・評価する。
- **本研究との関係**: 時間窓の実装に関係するが、本研究は自然公園の対話計画と参加者間比較を行う。
- **出典**: `docs/14_travel_planning_research.md`「B-1 TTDP と OPTW の定式化」、参考文献表 #31

### 2-14　Chou, X., Gambardella, L. M., Montemanni, R. Monte Carlo sampling for the tourist trip design problem

- **書誌**: 著者・題（資料の書誌表記）: Chou, X., Gambardella, L. M., Montemanni, R. Monte Carlo sampling for the tourist trip design problem。会議／雑誌・媒体: Millenium 2(10):83–90, 2019-09。年: 2019。ID／URL: https://revistas.rcaap.pt/millenium/article/view/18633
- **要約**: 待ち時間や天気予報から利用可能性を確率で表す観光旅程設計。
- **本研究との関係**: 天候を計画に含める点は共通し、本研究は地域の季節・安全規則もコードで扱う。
- **出典**: `docs/14_travel_planning_research.md`「B-1 TTDP と OPTW の定式化」、参考文献表 #32

### 2-15　Dinç Yalçın, G., Malta, H., Saylık, S. A new mathematical model and a heuristic algorithm for the tourist trip design problem under new constraints: a real-world application

- **書誌**: 著者・題（資料の書誌表記）: Dinç Yalçın, G., Malta, H., Saylık, S. A new mathematical model and a heuristic algorithm for the tourist trip design problem under new constraints: a real-world application。会議／雑誌・媒体: OPSEARCH, 2023-07（本文は未読）。年: 2023。ID／URL: https://doi.org/10.1007/s12597-023-00678-5
- **要約**: 天気等の新たな制約を含む観光旅程設計モデルとヒューリスティクス（本文未読・内容は検索抜粋）。
- **本研究との関係**: 天候と実行可能性を扱う点は共通し、本研究は対話と体験価値の一致も評価する。
- **出典**: `docs/14_travel_planning_research.md`「B-1 TTDP と OPTW の定式化」、参考文献表 #33

### 2-16　Kurata, Y., Hara, T. CT-Planner4: Toward a More User-Friendly Interactive Day-Tour Planner

- **書誌**: 著者・題（資料の書誌表記）: Kurata, Y., Hara, T. CT-Planner4: Toward a More User-Friendly Interactive Day-Tour Planner。会議／雑誌・媒体: ENTER 2014。年: 2014。ID／URL: https://doi.org/10.1007/978-3-319-03973-2_6
- **要約**: 【書誌のみ】対話的な日帰り観光計画器 CT-Planner4。
- **本研究との関係**: 日帰り観光を対話で計画する点は近く、本研究は LLM・地域知識・価値軸を組み合わせる。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #26

## 3. 対話型推薦と嗜好の聞き取り（会話型推薦、質問の選び方、価値・体験価値）

### 3-01　Zhang, X. et al. Ask-before-Plan: Proactive Language Agents for Real-World Planning

- **書誌**: 著者・題（資料の書誌表記）: Zhang, X. et al. Ask-before-Plan: Proactive Language Agents for Real-World Planning。会議／雑誌・媒体: Findings of EMNLP 2024（arXiv 2024-06）。年: 2024。ID／URL: https://arxiv.org/abs/2406.12639
- **要約**: Ask-before-Plan は情報不足・過剰指定に応じた聞き返しの要否を旅行計画で評価する。
- **本研究との関係**: 不足を対話で補う点は共通し、本研究は安全上の条件に加えて望む過ごし方を聞く。
- **出典**: `docs/14_travel_planning_research.md`「A-11 対話型・多ターン（聞き返し）」、参考文献表 #13

### 3-02　Zou, J., Aliannejadi, M., Kanoulas, E., Pera, M. S., Liu, Y. Users Meet Clarifying Questions: Toward a Better Understanding of User Interactions for Search Clarification

- **書誌**: 著者・題（資料の書誌表記）: Zou, J., Aliannejadi, M., Kanoulas, E., Pera, M. S., Liu, Y. Users Meet Clarifying Questions: Toward a Better Understanding of User Interactions for Search Clarification。会議／雑誌・媒体: ACM TOIS 41(1), 2023。年: 2023。ID／URL: https://doi.org/10.1145/3524110
- **要約**: 検索の聞き返しでは低・中品質の質問が利用者に害を与えうると資料が報告する。
- **本研究との関係**: 不要な質問を抑える課題は共通し、本研究は回答により日帰りプランが変わるかを質問選択に用いる。
- **出典**: `docs/14_travel_planning_research.md`「A-11 対話型・多ターン（聞き返し）」、参考文献表 #16

### 3-03　Christakopoulou, K., Radlinski, F., Hofmann, K. Towards Conversational Recommender Systems

- **書誌**: 著者・題（資料の書誌表記）: Christakopoulou, K., Radlinski, F., Hofmann, K. Towards Conversational Recommender Systems。会議／雑誌・媒体: KDD 2016（2016-08）。年: 2016。ID／URL: https://www.kdd.org/kdd2016/papers/files/rfp0063-christakopoulouA.pdf
- **要約**: レストラン推薦で質問の選択と初期値を調べ、比較質問と絶対質問の効果を比べる。
- **本研究との関係**: 質問数と推薦品質は共通の課題だが、本研究は知らない地域でも答えられる過ごし方を聞く。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #1

### 3-04　Sun, Y., Zhang, Y. Conversational Recommender System

- **書誌**: 著者・題（資料の書誌表記）: Sun, Y., Zhang, Y. Conversational Recommender System。会議／雑誌・媒体: SIGIR 2018（2018-07）。年: 2018。ID／URL: https://arxiv.org/abs/1806.03277
- **要約**: ファセットを順に尋ねる会話型推薦を模擬利用者で評価する。
- **本研究との関係**: 少数の軸を対話で得る点は共通し、本研究は自然公園の実行可能性と価値を扱う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #2

### 3-05　Lei, W. et al. Estimation-Action-Reflection: Towards Deep Interaction Between Conversational and Recommender Systems

- **書誌**: 著者・題（資料の書誌表記）: Lei, W. et al. Estimation-Action-Reflection: Towards Deep Interaction Between Conversational and Recommender Systems。会議／雑誌・媒体: WSDM 2020（2020-02）。年: 2020。ID／URL: https://arxiv.org/abs/2002.09102
- **要約**: EAR は嗜好推定・質問や推薦の行動・反応の振り返りを組み合わせる。
- **本研究との関係**: 反応を次の提案に使う点は共通し、本研究は固定された地域カタログとコードによる計画を用いる。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #3

### 3-06　Jannach, D., Manzoor, A., Cai, W., Chen, L. A Survey on Conversational Recommender Systems

- **書誌**: 著者・題（資料の書誌表記）: Jannach, D., Manzoor, A., Cai, W., Chen, L. A Survey on Conversational Recommender Systems。会議／雑誌・媒体: ACM CSUR 54(5), 2021。年: 2021。ID／URL: https://arxiv.org/abs/2004.00646
- **要約**: 会話型推薦のサーベイで、自然文がフォームより常に良いとは限らず、併用も紹介する。
- **本研究との関係**: 対話で嗜好を得る点は共通し、本研究は自然文と選択肢で過ごし方を得て日帰り計画へ反映する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #4

### 3-07　Sanner, S., Balog, K., Radlinski, F., Wedin, B., Dixon, L. Large Language Models are Competitive Near Cold-start Recommenders for Language- and Item-based Preferences

- **書誌**: 著者・題（資料の書誌表記）: Sanner, S., Balog, K., Radlinski, F., Wedin, B., Dixon, L. Large Language Models are Competitive Near Cold-start Recommenders for Language- and Item-based Preferences。会議／雑誌・媒体: RecSys 2023（2023-09）。年: 2023。ID／URL: https://arxiv.org/abs/2307.14225
- **要約**: 映画推薦で、自由文の好き嫌いによる LLM 推薦をアイテム選択による推薦と比較する。
- **本研究との関係**: 少ない入力による嗜好把握は共通し、本研究は映画選択ではなく自然公園の体験計画を対象とする。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #5

### 3-08　Radlinski, F., Balog, K., Diaz, F., Dixon, L., Wedin, B. On Natural Language User Profiles for Transparent and Scrutable Recommendation

- **書誌**: 著者・題（資料の書誌表記）: Radlinski, F., Balog, K., Diaz, F., Dixon, L., Wedin, B. On Natural Language User Profiles for Transparent and Scrutable Recommendation。会議／雑誌・媒体: SIGIR 2022（2022-07。arXiv 2022-05）。年: 2022。ID／URL: https://arxiv.org/abs/2205.09403
- **要約**: 【立場論文】利用者が読んで訂正できる自然文プロフィールを提案する。
- **本研究との関係**: 推定した嗜好を確認できる点は共通し、本研究は固定された価値軸と計画コードに接続する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #6

### 3-09　He, Z. et al. Large Language Models as Zero-Shot Conversational Recommenders

- **書誌**: 著者・題（資料の書誌表記）: He, Z. et al. Large Language Models as Zero-Shot Conversational Recommenders。会議／雑誌・媒体: CIKM 2023（2023-10）。年: 2023。ID／URL: https://arxiv.org/abs/2308.10053
- **要約**: ゼロショットの会話型映画推薦を評価し、既出作品への依存・実在しない候補・人気への偏りを分析する。
- **本研究との関係**: 候補の実在性と個人化は共通の課題だが、本研究は地域カタログに候補を限定する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #7

### 3-10　Li, B. Z., Tamkin, A., Goodman, N., Andreas, J. Eliciting Human Preferences with Language Models

- **書誌**: 著者・題（資料の書誌表記）: Li, B. Z., Tamkin, A., Goodman, N., Andreas, J. Eliciting Human Preferences with Language Models。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2023-10（掲載先は未確認）。年: 2023。ID／URL: https://arxiv.org/abs/2310.11589 別の指定資料では ICLR 2025 と記載（15編 §5 [G10]）；資料間の掲載先表記差は原典確認が必要。
- **要約**: GATE は LM による質問で嗜好を引き出し、自由記述との比較や負担を利用者実験で調べる。
- **本研究との関係**: 質問による嗜好把握は共通し、本研究は日帰りの過ごし方を計画に反映する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #8；補足: 15_global_travel_ai_services.md「5. 参考文献」[G10]

### 3-11　Neidhardt, J., Seyfang, L., Schuster, R., Werthner, H. A picture-based approach to recommender systems

- **書誌**: 著者・題（資料の書誌表記）: Neidhardt, J., Seyfang, L., Schuster, R., Werthner, H. A picture-based approach to recommender systems。会議／雑誌・媒体: Information Technology & Tourism 15(1):49–69, 2015-03（要旨のみ）。年: 2015。ID／URL: https://link.springer.com/article/10.1007/s40558-014-0017-5
- **要約**: 【要旨のみ】写真選択から7因子の観光プロフィールを作る方法。
- **本研究との関係**: 観光の感情的な好みを把握する点は近く、本研究は写真からの推測に加え本人の過ごし方の言明を重視する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #9

### 3-12　Sertkan, M., Neidhardt, J., Werthner, H. Eliciting Touristic Profiles: A User Study on Picture Collections

- **書誌**: 著者・題（資料の書誌表記）: Sertkan, M., Neidhardt, J., Werthner, H. Eliciting Touristic Profiles: A User Study on Picture Collections。会議／雑誌・媒体: UMAP 2020（2020-07）。年: 2020。ID／URL: https://ar5iv.arxiv.org/html/2006.05172
- **要約**: 写真コレクションによる観光プロフィールを利用者実験で調べ、多くの参加者が因子を手で修正した。
- **本研究との関係**: 観光嗜好の確認・訂正が必要な点は共通し、本研究は価値軸に沿った日帰りプランの一致を測る。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #10

### 3-13　Rashid, A. M. et al. Getting to Know You: Learning New User Preferences in Recommender Systems

- **書誌**: 著者・題（資料の書誌表記）: Rashid, A. M. et al. Getting to Know You: Learning New User Preferences in Recommender Systems。会議／雑誌・媒体: IUI 2002（2002-01）。年: 2002。ID／URL: https://files.grouplens.org/papers/voi-final.pdf
- **要約**: 新規利用者への映画評価の求め方を比べ、答えにくい候補や負担と離脱の問題を扱う。
- **本研究との関係**: 聞き取り負担は共通の課題だが、本研究は未知の観光地の評価を要求せず過ごし方を聞く。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #11

### 3-14　Zou, J., Kanoulas, E., Liu, Y. An Empirical Study of Clarifying Question-Based Systems

- **書誌**: 著者・題（資料の書誌表記）: Zou, J., Kanoulas, E., Liu, Y. An Empirical Study of Clarifying Question-Based Systems。会議／雑誌・媒体: CIKM 2020（arXiv 2020-08。要旨のみ）。年: 2020。ID／URL: https://arxiv.org/abs/2008.00279
- **要約**: 【要旨のみ】商品検索の確認質問で、回答負担と探している商品の記述に矛盾する回答を報告する。
- **本研究との関係**: 回答を確定的に扱わない必要は共通し、本研究は観光の嗜好と安全条件を区別する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #12

### 3-15　Zou, J., Sun, A., Long, C., Aliannejadi, M., Kanoulas, E. Asking Clarifying Questions: To Benefit or to Disturb Users in Web Search?

- **書誌**: 著者・題（資料の書誌表記）: Zou, J., Sun, A., Long, C., Aliannejadi, M., Kanoulas, E. Asking Clarifying Questions: To Benefit or to Disturb Users in Web Search?。会議／雑誌・媒体: プレプリント（掲載先・年は未確認）。年: （資料に記載なし）。ID／URL: https://irlab.science.uva.nl/wp-content/papercite-data/pdf/zou2022asking.pdf
- **要約**: 検索の質問品質と、その後の利用者の関わりを調べる（資料では掲載先・年は未確認）。
- **本研究との関係**: 質問の質を優先する点は共通し、本研究は答えでプランが変わるかを扱う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #13

### 3-16　Hu, Y., Koren, Y.（, Volinsky, C.） Collaborative Filtering for Implicit Feedback Datasets

- **書誌**: 著者・題（資料の書誌表記）: Hu, Y., Koren, Y.（, Volinsky, C.） Collaborative Filtering for Implicit Feedback Datasets。会議／雑誌・媒体: ICDM 2008（共著者と会場は PDF の範囲では未確認）。年: 2008。ID／URL: http://yifanhu.net/PUB/cf.pdf
- **要約**: 暗黙の反応を明示的な評価と区別して推薦に利用する（資料は共著者・会場の確認に留保）。
- **本研究との関係**: 行動を弱い嗜好信号として扱う点は共通し、本研究は少数の体験選択・削除と自由文を使う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #15

### 3-17　Li, L., Chu, W., Langford, J., Schapire, R. E. A Contextual-Bandit Approach to Personalized News Article Recommendation

- **書誌**: 著者・題（資料の書誌表記）: Li, L., Chu, W., Langford, J., Schapire, R. E. A Contextual-Bandit Approach to Personalized News Article Recommendation。会議／雑誌・媒体: WWW 2010。年: 2010。ID／URL: https://arxiv.org/abs/1003.0146
- **要約**: LinUCB は文脈付きバンディットでニュース推薦を個人化する。
- **本研究との関係**: 特徴を共有して反応から学ぶ点は関係するが、本研究は短い旅行相談で少数の反応を使う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #21

### 3-18　Chapelle, O., Li, L. An Empirical Evaluation of Thompson Sampling

- **書誌**: 著者・題（資料の書誌表記）: Chapelle, O., Li, L. An Empirical Evaluation of Thompson Sampling。会議／雑誌・媒体: NIPS 2011。年: 2011。ID／URL: https://proceedings.nips.cc/paper_files/paper/2011/file/e53a0a2978c28872a4505bdb51db06dc-Paper.pdf
- **要約**: Thompson Sampling を実験的に評価する。
- **本研究との関係**: 不確かさの下で候補を選ぶ点は関係するが、本研究は短時間の地域体験計画である。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #22

### 3-19　Chen, L., Pu, P. Critiquing-based recommenders: survey and emerging trends

- **書誌**: 著者・題（資料の書誌表記）: Chen, L., Pu, P. Critiquing-based recommenders: survey and emerging trends。会議／雑誌・媒体: UMUAI 22(1-2):125–150, 2012-04（要旨のみ）。年: 2012。ID／URL: https://scholars.hkbu.edu.hk/en/publications/critiquing-based-recommenders-survey-and-emerging-trends-2/
- **要約**: 【要旨のみ】批評型推薦の手法と動向のサーベイ。
- **本研究との関係**: 提案を見て好みを直す点は共通し、本研究は日帰り旅程の成立をコードで維持する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #23

### 3-20　Reilly, J., McCarthy, K., McGinty, L., Smyth, B. Dynamic Critiquing

- **書誌**: 著者・題（資料の書誌表記）: Reilly, J., McCarthy, K., McGinty, L., Smyth, B. Dynamic Critiquing。会議／雑誌・媒体: LNCS（ECCBR 2004 と思われるが未確認）。年: 2004。ID／URL: https://static.aminer.org/pdf/PDF/000/200/043/dynamic_critiquing.pdf
- **要約**: Dynamic Critiquing は候補への批評を使い次の推薦を更新する。
- **本研究との関係**: 提案への反応で好みを絞る点は共通し、本研究は地域体験と過ごし方を扱う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #24

### 3-21　Reilly, J., Zhang, J., McGinty, L., Pu, P., Smyth, B. Evaluating Compound Critiquing Recommenders: A Real-User Study

- **書誌**: 著者・題（資料の書誌表記）: Reilly, J., Zhang, J., McGinty, L., Pu, P., Smyth, B. Evaluating Compound Critiquing Recommenders: A Real-User Study。会議／雑誌・媒体: ACM EC 2007（2007-06）。年: 2007。ID／URL: https://www.site.uottawa.ca/~nelkadri/CSI5389/Papers/35-Compound_Critiquing_Recommenders.pdf
- **要約**: 複合批評型推薦を実利用者で評価し、少数往復で目的に届く例を報告する。
- **本研究との関係**: 採用までの対話と反応を扱う点は共通し、本研究は自然公園の1日全体を計画する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #25

### 3-22　Antognini, D., Faltings, B. Fast Multi-Step Critiquing for VAE-based Recommender Systems

- **書誌**: 著者・題（資料の書誌表記）: Antognini, D., Faltings, B. Fast Multi-Step Critiquing for VAE-based Recommender Systems。会議／雑誌・媒体: RecSys 2021。年: 2021。ID／URL: https://arxiv.org/abs/2105.00774
- **要約**: VAE 推薦における複数段の批評を高速に扱う。
- **本研究との関係**: 反復的な推薦修正は共通し、本研究はモデル学習より固定コードと構造化嗜好を用いる。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #26

### 3-23　Bursztyn, V. et al. "It doesn't look good for a date": Transforming Critiques into Preferences for Conversational Recommendation Systems

- **書誌**: 著者・題（資料の書誌表記）: Bursztyn, V. et al. "It doesn't look good for a date": Transforming Critiques into Preferences for Conversational Recommendation Systems。会議／雑誌・媒体: EMNLP 2021（要旨のみ）。年: 2021。ID／URL: https://arxiv.org/abs/2109.07576
- **要約**: 【要旨のみ】「デート向きでない」等の批評を推薦の嗜好へ変換する。
- **本研究との関係**: 自由文の理由を嗜好へ写す点は共通し、本研究は地域体験の固定軸と根拠照合を使う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #27

### 3-24　Ramos, J., Rahmani, H. A., Wang, X., Fu, X., Lipani, A. Transparent and Scrutable Recommendations Using Natural Language User Profiles

- **書誌**: 著者・題（資料の書誌表記）: Ramos, J., Rahmani, H. A., Wang, X., Fu, X., Lipani, A. Transparent and Scrutable Recommendations Using Natural Language User Profiles。会議／雑誌・媒体: ACL 2024（arXiv 2024-02。要旨のみ）。年: 2024。ID／URL: https://arxiv.org/abs/2402.05810
- **要約**: 【要旨のみ】自然言語プロフィールを使って透明で訂正可能な推薦を扱う。
- **本研究との関係**: 嗜好を見て直せる点は共通し、本研究は価値軸と実行可能な日帰り計画を接続する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #28

### 3-25　Hidasi, B., Karatzoglou, A., Baltrunas, L., Tikk, D. Session-based Recommendations with Recurrent Neural Networks

- **書誌**: 著者・題（資料の書誌表記）: Hidasi, B., Karatzoglou, A., Baltrunas, L., Tikk, D. Session-based Recommendations with Recurrent Neural Networks。会議／雑誌・媒体: ICLR 2016。年: 2016。ID／URL: https://arxiv.org/abs/1511.06939
- **要約**: 再帰型ニューラルネットワークによるセッション推薦。
- **本研究との関係**: セッション内の反応を使う点は関係するが、本研究は短い観光対話と明示した価値軸を使う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #32

### 3-26　Elahi, M., Ricci, F., Rubens, N. A survey of active learning in collaborative filtering recommender systems

- **書誌**: 著者・題（資料の書誌表記）: Elahi, M., Ricci, F., Rubens, N. A survey of active learning in collaborative filtering recommender systems。会議／雑誌・媒体: Computer Science Review 20:29–50, 2016-05（要旨のみ）。年: 2016。ID／URL: https://doi.org/10.1016/j.cosrev.2016.05.002
- **要約**: 【要旨のみ】協調フィルタリングにおける能動学習のサーベイ。
- **本研究との関係**: 聞く情報を選ぶ点は共通し、本研究は回答による計画の変化を重視する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #35

### 3-27　Tintarev, N., Masthoff, J. Evaluating the effectiveness of explanations for recommender systems

- **書誌**: 著者・題（資料の書誌表記）: Tintarev, N., Masthoff, J. Evaluating the effectiveness of explanations for recommender systems。会議／雑誌・媒体: UMUAI 22(4-5):399–439, 2012-10。年: 2012。ID／URL: https://aura-test.abdn.ac.uk/handle/2164/2690
- **要約**: 推薦説明の有効性を評価し、説明が意思決定の精度を必ず改善するわけではないことを扱う。
- **本研究との関係**: 説明の質と満足を分ける必要は共通し、本研究は計画への信頼と主観ミスマッチも測る。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #36

### 3-28　Herlocker, J. L., Konstan, J. A., Riedl, J. Explaining Collaborative Filtering Recommendations

- **書誌**: 著者・題（資料の書誌表記）: Herlocker, J. L., Konstan, J. A., Riedl, J. Explaining Collaborative Filtering Recommendations。会議／雑誌・媒体: CSCW 2000（2000-12）。年: 2000。ID／URL: https://files.grouplens.org/papers/explain-CSCW.pdf
- **要約**: 協調フィルタリングの説明表示を利用者で調べ、受け入れ・信頼に関する知見を報告する。
- **本研究との関係**: 推薦理由の提示は共通し、本研究は本人が選んだ価値と地域知識を理由に使う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #37

### 3-29　Pu, P., Chen, L. Trust building with explanation interfaces

- **書誌**: 著者・題（資料の書誌表記）: Pu, P., Chen, L. Trust building with explanation interfaces。会議／雑誌・媒体: IUI 2006（2006-01。要旨のみ）。年: 2006。ID／URL: https://doi.org/10.1145/1111449.1111475
- **要約**: 【要旨のみ】説明インターフェースによる信頼形成を扱う。
- **本研究との関係**: 説明と信頼の関係は共通し、本研究は自然公園の計画の正確さ・実行可能性も測る。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #38

### 3-30　Kunkel, J., Donkers, T., Michael, L., Barbu, C.-M., Ziegler, J. Let Me Explain: Impact of Personal and Impersonal Explanations on Trust in Recommender Systems

- **書誌**: 著者・題（資料の書誌表記）: Kunkel, J., Donkers, T., Michael, L., Barbu, C.-M., Ziegler, J. Let Me Explain: Impact of Personal and Impersonal Explanations on Trust in Recommender Systems。会議／雑誌・媒体: CHI 2019（2019-05。要旨のみ）。年: 2019。ID／URL: https://doi.org/10.1145/3290605.3300717
- **要約**: 【要旨のみ】個人的・非個人的な説明が推薦への信頼に与える影響を扱う。
- **本研究との関係**: 説明の個人化は共通し、本研究は望む過ごし方に基づく日帰りプランの理由を扱う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #39

### 3-31　Balog, K., Radlinski, F., Arakelyan, S. Transparent, Scrutable and Explainable User Models for Personalized Recommendation

- **書誌**: 著者・題（資料の書誌表記）: Balog, K., Radlinski, F., Arakelyan, S. Transparent, Scrutable and Explainable User Models for Personalized Recommendation。会議／雑誌・媒体: SIGIR 2019（2019-07）。年: 2019。ID／URL: https://research.google/pubs/transparent-scrutable-and-explainable-user-models-for-personalized-recommendation/
- **要約**: 推定したユーザーモデルの文への同意が限定的だったことを示し、透明性と訂正可能性を扱う。
- **本研究との関係**: 推測の確認が必要な点は共通し、本研究は価値軸を本人に確認して計画に反映する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #40

### 3-32　Nunes, I., Jannach, D. A systematic review and taxonomy of explanations in decision support and recommender systems

- **書誌**: 著者・題（資料の書誌表記）: Nunes, I., Jannach, D. A systematic review and taxonomy of explanations in decision support and recommender systems。会議／雑誌・媒体: UMUAI 27(3-5):393–444, 2017（arXiv 2020-06）。年: 2017／2020。ID／URL: https://arxiv.org/abs/2006.08672
- **要約**: 意思決定支援・推薦における説明を体系的にレビューし分類する。
- **本研究との関係**: 説明の役割の整理は関係するが、本研究は鳥海の地域体験を対話で計画する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #41

### 3-33　Ziegler, C.-N., McNee, S. M., Konstan, J. A., Lausen, G. Improving Recommendation Lists Through Topic Diversification

- **書誌**: 著者・題（資料の書誌表記）: Ziegler, C.-N., McNee, S. M., Konstan, J. A., Lausen, G. Improving Recommendation Lists Through Topic Diversification。会議／雑誌・媒体: WWW 2005（2005-05）。年: 2005。ID／URL: https://archives.iw3c2.org/www2005/proceedings/docs/p22.pdf
- **要約**: 推薦リストのトピック多様化を利用者で評価し、多様化のしすぎによる満足低下も報告する。
- **本研究との関係**: 多様性と適合の釣り合いは共通し、本研究は1日の体験価値と実行可能性を扱う。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #42

### 3-34　Kaminskas, M., Bridge, D. Diversity, Serendipity, Novelty, and Coverage

- **書誌**: 著者・題（資料の書誌表記）: Kaminskas, M., Bridge, D. Diversity, Serendipity, Novelty, and Coverage。会議／雑誌・媒体: ACM TiiS 7(1), 2016-12（要旨のみ）。年: 2016。ID／URL: https://doi.org/10.1145/2926720
- **要約**: 【要旨のみ】推薦における多様性・意外性・新規性・被覆率を整理する。
- **本研究との関係**: 単なる精度以外の推薦価値は関係するが、本研究は日帰りの過ごし方との一致を主要対象にする。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #43

### 3-35　Harper, F. M. et al. Putting Users in Control of their Recommendations

- **書誌**: 著者・題（資料の書誌表記）: Harper, F. M. et al. Putting Users in Control of their Recommendations。会議／雑誌・媒体: RecSys 2015（2015-09）。年: 2015。ID／URL: http://files.grouplens.org/papers/harper-recsys2015.pdf
- **要約**: 利用者が推薦の調整を制御する仕組みを評価する。
- **本研究との関係**: 本人が好みを直す点は共通し、本研究は修正後も地域の安全・季節制約を維持する。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #48

### 3-36　Jannach, D., Naveed, S., Jugovac, M. User Control in Recommender Systems: Overview and Interaction Challenges

- **書誌**: 著者・題（資料の書誌表記）: Jannach, D., Naveed, S., Jugovac, M. User Control in Recommender Systems: Overview and Interaction Challenges。会議／雑誌・媒体: EC-Web 2016（数値は同グループの章で二次確認）。年: 2016。ID／URL: https://web-ainf.aau.at/pub/jannach/files/BOOK_CHAPTER_PERSONALIZED_HCI_2019.pdf
- **要約**: 推薦のユーザー制御と対話上の課題を整理する（数値は同グループの章による二次確認）。
- **本研究との関係**: 好みを訂正できる設計は共通し、本研究は計画コードと結合して日帰りプランを直す。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #49

### 3-37　Knijnenburg, B. P., Bostandjiev, S., O'Donovan, J., Kobsa, A. Inspectability and Control in Social Recommenders

- **書誌**: 著者・題（資料の書誌表記）: Knijnenburg, B. P., Bostandjiev, S., O'Donovan, J., Kobsa, A. Inspectability and Control in Social Recommenders。会議／雑誌・媒体: RecSys 2012（2012-09）。年: 2012。ID／URL: https://ics.uci.edu/~kobsa/papers/2012-RecSys-Kobsa.pdf
- **要約**: ソーシャル推薦で内部の確認と制御が満足に与える影響を調べる。
- **本研究との関係**: 根拠の可視化と調整は共通し、本研究は自然公園の価値・体験を対象とする。
- **出典**: `docs/17_preference_learning.md`「5. 参考文献」、参考文献表 #50

### 3-38　Hao, Y., Mehri, S., Zhai, C., Hakkani-Tür, D. User Preference Modeling for Conversational LLM Agents: Weak Rewards from Retrieval-Augmented Interaction（VARS）

- **書誌**: 著者・題（資料の書誌表記）: Hao, Y., Mehri, S., Zhai, C., Hakkani-Tür, D. User Preference Modeling for Conversational LLM Agents: Weak Rewards from Retrieval-Augmented Interaction（VARS）。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2026-03。年: 2026。ID／URL: https://arxiv.org/abs/2603.20939
- **要約**: VARS は構造化した嗜好カードと長短期の記憶を扱い、模擬利用者評価では成功率の差は有意でなく言い直し負担に効果が出た。
- **本研究との関係**: 構造化した嗜好を外に持つ点は共通し、本研究は数学・コードの模擬課題ではなく自然公園で人を評価する。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #1

### 3-39　Xiang, X., Pan, X., Wei, W. User Simulator-Guided Multi-Turn Preference Optimization for Reasoning LLM-based Conversational Recommendation（SMTPO）

- **書誌**: 著者・題（資料の書誌表記）: Xiang, X., Pan, X., Wei, W. User Simulator-Guided Multi-Turn Preference Optimization for Reasoning LLM-based Conversational Recommendation（SMTPO）。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2026-04。年: 2026。ID／URL: https://arxiv.org/abs/2604.03671
- **要約**: SMTPO は模擬利用者を使う多ターン強化学習で会話型推薦を訓練する（実利用者との比較なし）。
- **本研究との関係**: 反応を使って推薦を改善する点は共通し、本研究は LLM を固定してコードで嗜好を更新する。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #2

### 3-40　Zhang, W. et al. Toward User Preference Alignment in LLM Recommendation via Explicit Context Feedback

- **書誌**: 著者・題（資料の書誌表記）: Zhang, W. et al. Toward User Preference Alignment in LLM Recommendation via Explicit Context Feedback。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2026-05（CogMI 2025 と記載）。年: 2026／2025。ID／URL: https://arxiv.org/abs/2605.29141
- **要約**: 【要旨のみ・立場論文】文脈豊かな明示的な反応を LLM 推薦に使うべきと主張する（実験なし）。
- **本研究との関係**: 自由文の理由を重視する点は共通し、本研究は地域での実利用者比較を行う。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #3

### 3-41　Zhao, S. et al. Do LLMs Recognize Your Preferences? Evaluating Personalized Preference Following in LLMs（PrefEval）

- **書誌**: 著者・題（資料の書誌表記）: Zhao, S. et al. Do LLMs Recognize Your Preferences? Evaluating Personalized Preference Following in LLMs（PrefEval）。会議／雑誌・媒体: ICLR 2025。年: 2025。ID／URL: https://arxiv.org/abs/2502.09597
- **要約**: PrefEval は会話中の嗜好保持を評価し、嗜好を毎回明示する Reminder による改善を報告する。
- **本研究との関係**: 会話中の価値の保持は共通し、本研究は地域知識と計画コードを組み合わせる。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #4

### 3-42　Xiao, J. et al. AlpsBench: An LLM Personalization Benchmark for Real-Dialogue Memorization and Preference Alignment

- **書誌**: 著者・題（資料の書誌表記）: Xiao, J. et al. AlpsBench: An LLM Personalization Benchmark for Real-Dialogue Memorization and Preference Alignment。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2026-03（v2 2026-05）。年: 2026。ID／URL: https://arxiv.org/abs/2603.26680
- **要約**: AlpsBench は実会話に基づく記憶の抽出・更新・検索・利用を評価し、上位モデルでも誤りが残る。
- **本研究との関係**: 嗜好抽出の不確かさは共通し、本研究は少数の価値軸と本人確認を用いる。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #5

### 3-43　Jiang, B. et al. Know Me, Respond to Me: Benchmarking LLMs for Dynamic User Profiling and Personalized Responses at Scale（PersonaMem）

- **書誌**: 著者・題（資料の書誌表記）: Jiang, B. et al. Know Me, Respond to Me: Benchmarking LLMs for Dynamic User Profiling and Personalized Responses at Scale（PersonaMem）。会議／雑誌・媒体: COLM 2025。年: 2025。ID／URL: https://arxiv.org/abs/2504.14225
- **要約**: 【要旨のみ】PersonaMem は変わるプロフィールと個人化応答を長い模擬履歴で評価する。
- **本研究との関係**: 嗜好の変化を扱う点は共通し、本研究は地域の短い日帰り計画相談を対象とする。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #6

### 3-44　Sun, H., Zhang, Z., Zeng, S. Preference-Aware Memory Update for Long-Term LLM Agents（PAMU）

- **書誌**: 著者・題（資料の書誌表記）: Sun, H., Zhang, Z., Zeng, S. Preference-Aware Memory Update for Long-Term LLM Agents（PAMU）。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-10。年: 2025。ID／URL: https://arxiv.org/abs/2510.09720
- **要約**: PAMU は直近の平均と指数移動平均で嗜好の変化を検出するが、評価条件によって改善と悪化がある。
- **本研究との関係**: 直近の反応と継続する嗜好を分ける点は関係するが、本研究は日帰り体験の固定軸を使う。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #10

### 3-45　Chhikara, P. et al. Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory

- **書誌**: 著者・題（資料の書誌表記）: Chhikara, P. et al. Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-04。年: 2025。ID／URL: https://arxiv.org/abs/2504.19413
- **要約**: 【要旨のみ】Mem0 は会話の重要情報を抽出・統合・検索する記憶層。
- **本研究との関係**: 必要な嗜好情報を選んで使う点は共通し、本研究は地域体験の計画と利用者の一致を測る。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #11

### 3-46　Qiu, L., Sha, F., Allen, K., Kim, Y., Linzen, T., van Steenkiste, S. Bayesian Teaching Enables Probabilistic Reasoning in Large Language Models

- **書誌**: 著者・題（資料の書誌表記）: Qiu, L., Sha, F., Allen, K., Kim, Y., Linzen, T., van Steenkiste, S. Bayesian Teaching Enables Probabilistic Reasoning in Large Language Models。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-03（v3 2026-01。Nature Communications と記載）。年: 2025／2026。ID／URL: https://arxiv.org/abs/2503.17523
- **要約**: 航空便推薦課題で LLM の信念更新とベイズ更新を比較し、LLM の改善の乏しさを報告する。
- **本研究との関係**: 反応からの嗜好更新は共通し、本研究はコード側が固定軸を更新する。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #12

### 3-47　Handa, K. et al. Bayesian Preference Elicitation with Language Models（OPEN）

- **書誌**: 著者・題（資料の書誌表記）: Handa, K. et al. Bayesian Preference Elicitation with Language Models（OPEN）。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2024-03。年: 2024。ID／URL: https://arxiv.org/abs/2403.05534
- **要約**: OPEN はベイズモデルで比較質問を選び、LLM が自然文にし、利用者実験で予測と負担を調べる。
- **本研究との関係**: 質問の選択と自然文生成を分担する点は共通し、本研究は日帰り計画が変わる質問を扱う。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #13

### 3-48　Guo, S., Sanner, S. Real-time Multiattribute Bayesian Preference Elicitation with Pairwise Comparison Queries

- **書誌**: 著者・題（資料の書誌表記）: Guo, S., Sanner, S. Real-time Multiattribute Bayesian Preference Elicitation with Pairwise Comparison Queries。会議／雑誌・媒体: AISTATS 2010（PMLR 9）。年: 2010。ID／URL: https://proceedings.mlr.press/v9/guo10b/guo10b.pdf
- **要約**: 属性の効用重みに分布を置き、情報価値の高いペア比較を選ぶベイズ的嗜好聞き取り。
- **本研究との関係**: 回答の価値により質問を選ぶ点は共通し、本研究は鳥海の計画コードを用いて計画の変化を調べる。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #14

### 3-49　Kalloori, S., Ricci, F., Gennari, R. Eliciting Pairwise Preferences in Recommender Systems

- **書誌**: 著者・題（資料の書誌表記）: Kalloori, S., Ricci, F., Gennari, R. Eliciting Pairwise Preferences in Recommender Systems。会議／雑誌・媒体: RecSys 2018。年: 2018。ID／URL: https://doi.org/10.1145/3240323.3240364
- **要約**: 【要旨のみ】推薦システムでペア比較による嗜好聞き取りを扱う。
- **本研究との関係**: 比較で好みを得る点は関係するが、本研究は地域体験を組み合わせた1日全体を対象にする。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #15

### 3-50　Baltrunas, L., Ludwig, B., Peer, S., Ricci, F. Context relevance assessment and exploitation in mobile recommender systems

- **書誌**: 著者・題（資料の書誌表記）: Baltrunas, L., Ludwig, B., Peer, S., Ricci, F. Context relevance assessment and exploitation in mobile recommender systems。会議／雑誌・媒体: Personal and Ubiquitous Computing, 2012。年: 2012。ID／URL: https://doi.org/10.1007/s00779-011-0417-x
- **要約**: 【書誌のみ】モバイル推薦における文脈の関連性評価と活用を扱う。
- **本研究との関係**: 状況に応じた推薦は共通し、本研究は自然公園の安全条件と過ごし方を区別する。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #27

### 3-51　著者は未確認. REGEN: A Dataset and Benchmarks with Natural Language Critiques and Narratives

- **書誌**: 著者・題（資料の書誌表記）: 著者は未確認. REGEN: A Dataset and Benchmarks with Natural Language Critiques and Narratives。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-03。年: 2025。ID／URL: https://arxiv.org/abs/2503.11924
- **要約**: 【検索結果のみ】REGEN は自然言語の批評とナラティブを含むデータセット（抽出精度は未確認）。
- **本研究との関係**: 自由文の反応は共通の対象だが、本研究は地域体験の価値軸への反映を評価する。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #30

### 3-52　Kiseleva, J., Mueller, M. J. I., Bernardi, L., Davis, C., Kovacek, I., Einarsen, M. S., Kamps, J., Tuzhilin, A., Hiemstra, D. Beyond Movie Recommendations: Solving the Continuous Cold Start Problem in E-commerce Recommendations

- **書誌**: 著者・題（資料の書誌表記）: Kiseleva, J., Mueller, M. J. I., Bernardi, L., Davis, C., Kovacek, I., Einarsen, M. S., Kamps, J., Tuzhilin, A., Hiemstra, D. Beyond Movie Recommendations: Solving the Continuous Cold Start Problem in E-commerce Recommendations。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2016-07。年: 2016。ID／URL: https://arxiv.org/abs/1607.07904
- **要約**: 電子商取引で繰り返す cold start を扱う。
- **本研究との関係**: 履歴の乏しい利用者への推薦は共通し、本研究は一度きりの地域観光相談を主に扱う。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #2

### 3-53　Johnson, R. M., Orme, B. K. How Many Questions Should You Ask in Choice-Based Conjoint Studies?

- **書誌**: 著者・題（資料の書誌表記）: Johnson, R. M., Orme, B. K. How Many Questions Should You Ask in Choice-Based Conjoint Studies?。会議／雑誌・媒体: Sawtooth Software Research Paper Series, 1996（ART Forum）。年: 1996。ID／URL: https://content.sawtoothsoftware.com/assets/a24654f4-0553-4484-9c90-46a5899e8d57
- **要約**: 【研究ペーパー】選択型 conjoint 調査で質問数と回答負担を扱う。
- **本研究との関係**: 質問回数の負担は関係するが、本研究は任意利用の短い旅行相談を対象とする。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #6

### 3-54　Hess, S., Hensher, D. A., Daly, A. Not bored yet – Revisiting respondent fatigue in stated choice experiments

- **書誌**: 著者・題（資料の書誌表記）: Hess, S., Hensher, D. A., Daly, A. Not bored yet – Revisiting respondent fatigue in stated choice experiments。会議／雑誌・媒体: Transportation Research Part A 46(3): 626–644, 2012。年: 2012。ID／URL: https://eprints.whiterose.ac.uk/id/eprint/77188/11/hesss8pdf.pdf
- **要約**: 選択実験での回答疲労を再検討する。
- **本研究との関係**: 聞き取り負担は関係するが、本研究は実際の計画を変えるための対話である。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #7

### 3-55　Bansak, K., Hainmueller, J., Hopkins, D. J., Yamamoto, T. The Number of Choice Tasks and Survey Satisficing in Conjoint Experiments

- **書誌**: 著者・題（資料の書誌表記）: Bansak, K., Hainmueller, J., Hopkins, D. J., Yamamoto, T. The Number of Choice Tasks and Survey Satisficing in Conjoint Experiments。会議／雑誌・媒体: Political Analysis, 2018-01。年: 2018。ID／URL: https://doi.org/10.1017/pan.2017.40
- **要約**: 【要旨のみ】conjoint 実験の選択課題数と省力的な回答の関係を調べる。
- **本研究との関係**: 問いの増加の影響は関係するが、本研究は短い日帰り相談である。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #8

### 3-56　Li, Y., Krefeld-Schwalb, A., Wall, D. G., Johnson, E. J., Toubia, O., Bartels, D. M. The More You Ask, the Less You Get: When Additional Questions Hurt External Validity

- **書誌**: 著者・題（資料の書誌表記）: Li, Y., Krefeld-Schwalb, A., Wall, D. G., Johnson, E. J., Toubia, O., Bartels, D. M. The More You Ask, the Less You Get: When Additional Questions Hurt External Validity。会議／雑誌・媒体: Journal of Marketing Research 59(5): 963–982, 2022。年: 2022。ID／URL: https://doi.org/10.1177/00222437211073581
- **要約**: 【要旨・序論】追加質問が外的妥当性を損なう条件を扱う。
- **本研究との関係**: 質問の限界効用は関係するが、本研究は地域計画の回答価値と利用負担を扱う。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #9

### 3-57　Zou, J., Chen, Y., Kanoulas, E. Towards Question-based Recommender Systems

- **書誌**: 著者・題（資料の書誌表記）: Zou, J., Chen, Y., Kanoulas, E. Towards Question-based Recommender Systems。会議／雑誌・媒体: SIGIR 2020。年: 2020。ID／URL: https://arxiv.org/abs/2005.14255
- **要約**: 質問に基づく推薦の利用者実験を報告する。
- **本研究との関係**: 質問で好みを得る点は共通し、本研究は地域体験の実行可能性も扱う。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #10

### 3-58　Graus, M. P., Willemsen, M. C. Can Trailers Help to Alleviate Popularity Bias in Choice-Based Preference Elicitation?

- **書誌**: 著者・題（資料の書誌表記）: Graus, M. P., Willemsen, M. C. Can Trailers Help to Alleviate Popularity Bias in Choice-Based Preference Elicitation?。会議／雑誌・媒体: RecSys 2016 Workshop（CEUR-WS Vol-1679）。年: 2016。ID／URL: https://ceur-ws.org/Vol-1679/paper4.pdf
- **要約**: 予告編が選択型の嗜好聞き取りにおける人気バイアスを和らげるか調べる。
- **本研究との関係**: 未知の候補を比較する問題は共通し、本研究は観光地を知らなくても答えられる過ごし方を尋ねる。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #12

### 3-59　Li, X., Sun, R., Akella, A., Konstan, J. A. Large Language Models as Conversational Movie Recommenders: A User Study

- **書誌**: 著者・題（資料の書誌表記）: Li, X., Sun, R., Akella, A., Konstan, J. A. Large Language Models as Conversational Movie Recommenders: A User Study。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2024-04。年: 2024。ID／URL: https://arxiv.org/abs/2404.19093
- **要約**: 会話型映画推薦として LLM を利用者実験で評価する。
- **本研究との関係**: LLM 推薦の利用者評価は共通し、本研究は自然公園の日帰り体験を扱う。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #13

### 3-60　Kumar, A., Manshadi, V., Tumu, A. How Much Should a Conversational Recommender System Converse?

- **書誌**: 著者・題（資料の書誌表記）: Kumar, A., Manshadi, V., Tumu, A. How Much Should a Conversational Recommender System Converse?。会議／雑誌・媒体: Cowles Foundation Discussion Paper No. 2545, 2026-07。年: 2026。ID／URL: https://cowles.yale.edu/sites/default/files/2026-07/d2545.pdf
- **要約**: 会話型推薦がどこまで会話すべきかをモデル化する（資料の確認は冒頭まで）。
- **本研究との関係**: 質問を続ける価値は共通の課題だが、本研究は地域の日帰り計画が変わるかに基づく。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #14

### 3-61　Ohashi, A., Hirai, R., Iizuka, S., Higashinaka, R. JMultiWOZ: A Large-Scale Japanese Multi-Domain Task-Oriented Dialogue Dataset

- **書誌**: 著者・題（資料の書誌表記）: Ohashi, A., Hirai, R., Iizuka, S., Higashinaka, R. JMultiWOZ: A Large-Scale Japanese Multi-Domain Task-Oriented Dialogue Dataset。会議／雑誌・媒体: LREC-COLING 2024（arXiv 2024-03）。年: 2024。ID／URL: https://arxiv.org/abs/2403.17319
- **要約**: JMultiWOZ は日本語の多領域タスク指向対話データセットで、スロット抽出等を評価する。
- **本研究との関係**: 日本語の構造化抽出は共通し、本研究は地域体験の少数の価値・条件軸に絞る。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #15

### 3-62　Wang, C., Liu, Z., Tang, P., Zhang, M., Dai, Q., Zhu, Y. Enhancing the Preference Extractor in Multi-turn Dialogues: From Annotating Disasters to Accurate Preference Extraction（IterChat）

- **書誌**: 著者・題（資料の書誌表記）: Wang, C., Liu, Z., Tang, P., Zhang, M., Dai, Q., Zhu, Y. Enhancing the Preference Extractor in Multi-turn Dialogues: From Annotating Disasters to Accurate Preference Extraction（IterChat）。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-08。年: 2025。ID／URL: https://arxiv.org/abs/2508.01739
- **要約**: IterChat は多ターン対話での嗜好抽出を扱い、状態と1発話を使う方式を資料が紹介する。
- **本研究との関係**: 嗜好の差分抽出は共通し、本研究はコードによる更新と本人確認を用いる。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #16

### 3-63　Kim, T. S., Lee, Y., Park, Y., Kim, J., Kim, Y.-H., Kim, J. CUPID: Evaluating Personalized and Contextualized Alignment of LLMs from Interactions

- **書誌**: 著者・題（資料の書誌表記）: Kim, T. S., Lee, Y., Park, Y., Kim, J., Kim, Y.-H., Kim, J. CUPID: Evaluating Personalized and Contextualized Alignment of LLMs from Interactions。会議／雑誌・媒体: COLM 2025（arXiv 2025-08）。年: 2025。ID／URL: https://arxiv.org/abs/2508.01674
- **要約**: CUPID は対話からの個人化・文脈化された整合を評価し、嗜好抽出の適合率の低さを報告する。
- **本研究との関係**: 嗜好推定の誤りは共通の問題だが、本研究は地域の固定軸と根拠照合を用いる。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #17

### 3-64　木俣望, オウシュウケツ, 富田佳紀, 畠山陽喜, 前田英作. 対話内容に基づき動的にプロンプト選択を行う対話システム

- **書誌**: 著者・題（資料の書誌表記）: 木俣望, オウシュウケツ, 富田佳紀, 畠山陽喜, 前田英作. 対話内容に基づき動的にプロンプト選択を行う対話システム。会議／雑誌・媒体: 人工知能学会 言語・音声理解と対話処理研究会 第103回, 2025-03。年: 2025。ID／URL: https://www.jstage.jst.go.jp/article/jsaislud/103/0/103_56/_article/-char/ja
- **要約**: 【要旨のみ】対話内容に応じて動的にプロンプトを選択する日本語対話システム。
- **本研究との関係**: 対話への適応は共通し、本研究は地域体験計画の価値・条件を扱う。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #20

### 3-65　A16. M. Badouch, M. Boutaounte, "Personalized Itinerary Planning with LLM-Guided Interaction", Recent Advances in Computer Science and Communications 19(7), 2026（オンライン 2025-10-20）. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: A16. M. Badouch, M. Boutaounte, "Personalized Itinerary Planning with LLM-Guided Interaction", Recent Advances in Computer Science and Communications 19(7), 2026（オンライン 2025-10-20）. https://www.benthamscience.com/article/151238。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 会話＋フォームの混合 UI による旅行計画を50人で評価し、SUS・NASA-TLX・完了時間を報告する（比較対象の値は資料で未確認）。
- **本研究との関係**: 旅行計画の対話負担は共通し、本研究は UI だけでなく地域知識・計画コードと価値の一致を比較する。
- **出典**: `docs/18_presentation_and_maps.md`「2.5 会話型 UI の研究（根拠の強さつき）」

### 3-66　A17. X. Ma et al., "Beyond ChatBots: ExploreLLM for Structured Thoughts and Personalized Model Responses", arXiv:2312.00763, 2023-12-01. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: A17. X. Ma et al., "Beyond ChatBots: ExploreLLM for Structured Thoughts and Personalized Model Responses", arXiv:2312.00763, 2023-12-01. https://arxiv.org/abs/2312.00763v1。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: ExploreLLM は計画に構造を与える UI と個人化応答を扱う。
- **本研究との関係**: 対話以外の計画構造を見せる点は共通し、本研究は実行可能な地域体験の1日を対象とする。
- **出典**: `docs/18_presentation_and_maps.md`「2.5 会話型 UI の研究（根拠の強さつき）」

### 3-67　A18. Y. Zhang, X. Chen, "Explainable Recommendation: A Survey and New Perspectives", Foundations and Trends in IR 14(1), 2020. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: A18. Y. Zhang, X. Chen, "Explainable Recommendation: A Survey and New Perspectives", Foundations and Trends in IR 14(1), 2020. https://arxiv.org/abs/1804.11192。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 説明可能な推薦の研究と目的を整理するサーベイ。
- **本研究との関係**: 説明・信頼・満足を分ける視点は共通し、本研究は価値に沿う地域体験の理由を扱う。
- **出典**: `docs/18_presentation_and_maps.md`「2.5 会話型 UI の研究（根拠の強さつき）」

### 3-68　[G7] Sun, Cao, Jiang, Li, Xia, "How Constraints and Preferences Shape Travel Planning: Implications for AI Planning Support", arXiv:2609.26968, 2026-09-22. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: [G7] Sun, Cao, Jiang, Li, Xia, "How Constraints and Preferences Shape Travel Planning: Implications for AI Planning Support", arXiv:2609.26968, 2026-09-22. https://arxiv.org/html/2609.26968v1 [学術]。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 旅行計画の制約・嗜好がどのように形成されるかを扱う。
- **本研究との関係**: 価値や制約の聞き取りは共通し、本研究は鳥海の日帰り計画をコードと地域知識で実装・比較する。
- **出典**: `docs/15_global_travel_ai_services.md`「3.4 嗜好の無視・忘却・修正が効かない（課題4）」

## 4. 検索拡張生成（RAG）・地域知識・幻覚の抑制

### 4-01　山本英子・遠藤裕一朗・江﨑郁磨・清田陽司・井佐原均. 生成AIを用いた観光情報提供の試み

- **書誌**: 著者・題（資料の書誌表記）: 山本英子・遠藤裕一朗・江﨑郁磨・清田陽司・井佐原均. 生成AIを用いた観光情報提供の試み。会議／雑誌・媒体: 観光情報学会 第27回研究発表会講演論文集, 2025-03。年: 2025。ID／URL: https://www.jstage.jst.go.jp/article/stisymposium/27/0/27_56/_pdf/-char/ja
- **要約**: 観光情報誌にデータを限定し、Google Maps API で順序を最適化するが、移動時間・営業時間や他地域混入が課題。
- **本研究との関係**: 観光情報への接地は共通し、本研究は鳥海の季節・規則・安全を計画コードと結び付ける。
- **出典**: `docs/14_travel_planning_research.md`「A-13 日本語・日本の観光地での研究」、参考文献表 #25

### 4-02　Weller, Boratko, Naim, Lee, "On the Theoretical Limitations of Embedding-Based Retrieval"（LIMIT）

- **書誌**: 著者・題（資料の書誌表記）: Weller, Boratko, Naim, Lee, "On the Theoretical Limitations of Embedding-Based Retrieval"（LIMIT）。会議／雑誌・媒体: **ICLR 2026 採択**。年: 2025。ID／URL: https://arxiv.org/abs/2508.21038
- **要約**: 埋め込みベース検索の理論的限界を扱う。
- **本研究との関係**: 密検索だけでは拾えない地域知識の扱いに関係し、本研究は検索・計画と利用者評価を接続する。
- **出典**: `docs/11_retrieval_sota_2026.md`「A-1. 密ベクトル単独 — 理論的に上限が確定した（2025-08 / ICLR 2026、2026-08）」、参考文献表 #1

### 4-03　Tateno (hotchpotch), "HAKARI-Bench: A Lightweight Benchmark for Comparing Retrieval Architectures and Efficiency Settings under Unified Conditions"

- **書誌**: 著者・題（資料の書誌表記）: Tateno (hotchpotch), "HAKARI-Bench: A Lightweight Benchmark for Comparing Retrieval Architectures and Efficiency Settings under Unified Conditions"。会議／雑誌・媒体: プレプリント（MIT）。年: 2026。ID／URL: https://arxiv.org/abs/2606.22778
- **要約**: HAKARI-Bench は検索方式と効率設定を統一条件で比較するベンチマーク。
- **本研究との関係**: 地域知識検索の方式選択に関係するが、本研究は1地域の計画とミスマッチ低減を評価する。
- **出典**: `docs/11_retrieval_sota_2026.md`「A-2. ハイブリッド（密＋疎）＋再ランク ← 現構成」、参考文献表 #3

### 4-04　Sciavolino, Zhong, Lee, Chen, "Simple Entity-Centric Questions Challenge Dense Retrievers"（EntityQuestions）

- **書誌**: 著者・題（資料の書誌表記）: Sciavolino, Zhong, Lee, Chen, "Simple Entity-Centric Questions Challenge Dense Retrievers"（EntityQuestions）。会議／雑誌・媒体: **EMNLP 2021**。年: 2021。ID／URL: https://arxiv.org/abs/2109.08535
- **要約**: EntityQuestions は単純な実体中心の質問でも dense 検索器が失敗することを示す。
- **本研究との関係**: 地域固有名詞の検索漏れに直接関係し、本研究は日本語の地域知識と計画コードを組み合わせる。
- **出典**: `docs/11_retrieval_sota_2026.md`「D-3. 固有名詞・数値・レア語の弱点は2026年に解決したか」、参考文献表 #13

### 4-05　Clavié, "JaColBERTv2.5: Optimising Multi-Vector Retrievers to Create State-of-the-Art Japanese Retrievers with Constrained Resources"

- **書誌**: 著者・題（資料の書誌表記）: Clavié, "JaColBERTv2.5: Optimising Multi-Vector Retrievers to Create State-of-the-Art Japanese Retrievers with Constrained Resources"。会議／雑誌・媒体: **『自然言語処理』32巻1号に査読版掲載**。年: 2024。ID／URL: https://arxiv.org/abs/2407.20750 / https://www.jstage.jst.go.jp/article/jnlp/32/1/32_176/_pdf
- **要約**: JaColBERTv2.5 は資源制約下で日本語の複数ベクトル検索器を最適化する。
- **本研究との関係**: 日本語地域知識の検索に関係するが、本研究は検索モデルの開発より計画・利用者評価を対象にする。
- **出典**: `docs/11_retrieval_sota_2026.md`「A-3. 後期相互作用 / multi-vector」、参考文献表 #16

### 4-06　Hsu, Yang, Lin, "Rethinking Agentic Search with Pi-Serini: Is Lexical Retrieval Sufficient?"

- **書誌**: 著者・題（資料の書誌表記）: Hsu, Yang, Lin, "Rethinking Agentic Search with Pi-Serini: Is Lexical Retrieval Sufficient?"。会議／雑誌・媒体: プレプリント。年: 2026。ID／URL: https://arxiv.org/abs/2605.10848
- **要約**: Pi-Serini はエージェント検索で語彙検索が十分かを比較する。
- **本研究との関係**: 地域ナレッジの検索方式に関係するが、本研究は検索のみでなく体験計画の成立と価値の一致を測る。
- **出典**: `docs/11_retrieval_sota_2026.md`「A-6. Agentic retrieval」、参考文献表 #29

### 4-07　Yin, Lu, Qi, Shen, "When Should Queries Be Decomposed? A Stage-Aware Study of Query Decomposition for Multi-Condition Retrieval"

- **書誌**: 著者・題（資料の書誌表記）: Yin, Lu, Qi, Shen, "When Should Queries Be Decomposed? A Stage-Aware Study of Query Decomposition for Multi-Condition Retrieval"。会議／雑誌・媒体: **Findings of EMNLP 2026**。年: 2026。ID／URL: https://arxiv.org/abs/2606.08577
- **要約**: 条件分解を検索段と再ランク段で比較し、検索段の分解による意味的希釈を報告する。
- **本研究との関係**: 複数条件の地域検索は共通し、本研究は安全条件を計画コードにも持たせる。
- **出典**: `docs/11_retrieval_sota_2026.md`「A-6. Agentic retrieval」、参考文献表 #31

### 4-08　Hong, Troynikov, Huber（Chroma Research）, "Context Rot: Evaluating LLM Performance Degradation with Increasing Input Tokens"

- **書誌**: 著者・題（資料の書誌表記）: Hong, Troynikov, Huber（Chroma Research）, "Context Rot: Evaluating LLM Performance Degradation with Increasing Input Tokens"。会議／雑誌・媒体: 企業研究レポート。年: 2025。ID／URL: https://www.trychroma.com/research/context-rot
- **要約**: 【企業研究レポート】Context Rot は入力が長くなる際の性能劣化を評価する。
- **本研究との関係**: 地域資料全体を投入する限界に関係し、本研究は必要知識の検索と計画コードを使う。
- **出典**: `docs/11_retrieval_sota_2026.md`「A-7. 長文脈への丸投げ」、参考文献表 #33

### 4-09　Li, Ohagi, Ri, Fukuchi, Shibata, Kawahara, "JMTEB and JMTEB-lite: Japanese Massive Text Embedding Benchmark and Its Lightweight Version"

- **書誌**: 著者・題（資料の書誌表記）: Li, Ohagi, Ri, Fukuchi, Shibata, Kawahara, "JMTEB and JMTEB-lite: Japanese Massive Text Embedding Benchmark and Its Lightweight Version"。会議／雑誌・媒体: **LREC 2026**（pp. 7423–7434）。年: 2026。ID／URL: https://aclanthology.org/2026.lrec-1.588/
- **要約**: JMTEB／JMTEB-lite は日本語テキスト埋め込みの評価資源。
- **本研究との関係**: 日本語地域検索の評価に関係するが、本研究は実利用者の計画品質も評価する。
- **出典**: `docs/11_retrieval_sota_2026.md`「B-1. ベンチマークの世代交代: MTEB → MMTEB / RTEB、JMTEB → JMTEB v2.0」、参考文献表 #37

### 4-10　塚越駿, 笹野遼平「Ruri：日本語に特化した汎用テキスト埋め込みモデル」

- **書誌**: 著者・題（資料の書誌表記）: 塚越駿, 笹野遼平「Ruri：日本語に特化した汎用テキスト埋め込みモデル」。会議／雑誌・媒体: **『自然言語処理』33巻2号（査読付）**。年: 2026。ID／URL: https://www.jstage.jst.go.jp/article/jnlp/33/2/33_591/_pdf
- **要約**: 日本語に特化した汎用埋め込みモデル Ruri を扱う。
- **本研究との関係**: 日本語の地域知識検索に関係するが、本研究は埋め込み自体の改良を目的としない。
- **出典**: `docs/11_retrieval_sota_2026.md`「B-2. 日本語の現状: ruri-v3-310m はまだ最上位か → **はい。置き換わるものは出ていない。**」、参考文献表 #41

### 4-11　佐々木峻, 山本大輝（Acroquest）「日本語RAG検索における省略由来の曖昧クエリ検知」**NLP2026 P2-8**（JDocQA 106問。**Recall@1 53.8% → 34.0%**。BCCWJ の省略率 主格46.2% / 対格22.7% / 与格27.6%）

- **書誌**: 著者・題（資料の書誌表記）: 佐々木峻, 山本大輝（Acroquest）「日本語RAG検索における省略由来の曖昧クエリ検知」**NLP2026 P2-8**（JDocQA 106問。**Recall@1 53.8% → 34.0%**。BCCWJ の省略率 主格46.2% / 対格22.7% / 与格27.6%）。会議／雑誌・媒体: 年次大会予稿。年: 2026。ID／URL: https://www.anlp.jp/proceedings/annual_meeting/2026/pdf_dir/P2-8.pdf
- **要約**: 日本語 RAG における省略由来の曖昧クエリを検出する。
- **本研究との関係**: 短い日本語発話の曖昧さは共通の課題だが、本研究は対話で条件と価値を確認して計画する。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-4. 日本語固有のRAG評価」、参考文献表 #97

### 4-12　4. **Solr の synonym graph filter を日本語ドメイン文書に適用した定量評価** — **見つからなかった**（機能解説のみ）

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: **Solr の synonym graph filter を日本語ドメイン文書に適用した定量評価** — **見つからなかった**（機能解説のみ）。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 地名辞典と空間的な神経記号索引を組み合わせた LLM 時代の地理検索を扱う。
- **本研究との関係**: 地域の地名と空間制約は共通し、本研究は地域体験の計画と価値の一致を対象とする。
- **出典**: `docs/09_gazetteer_survey.md`「A-1. Gazetteer — 原義は地名辞典、geoparsing の中核資源」

### 4-13　11. LLM-based Query Expansion Fails for Unfamiliar and Ambiguous Queries (2025). SIGIR 2025 short. arXiv:2505.12694. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: LLM-based Query Expansion Fails for Unfamiliar and Ambiguous Queries (2025). SIGIR 2025 short. arXiv:2505.12694. https://arxiv.org/abs/2505.12694 ／ 本文 https://arxiv.org/html/2505.12694v1。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: なじみがなく曖昧なクエリで LLM クエリ拡張が失敗する条件を分析する。
- **本研究との関係**: 地域固有名詞の拡張誤りに関係し、本研究は地域知識と本人への確認を用いる。
- **出典**: `docs/09_gazetteer_survey.md`「B-4. LLM クエリ拡張が効かない条件の定量化（SIGIR 2025）」

### 4-14　14. Granata, F., Mongiovì, M. et al. (2026). Enhancing Retrieval-Augmented Generation with Entity Linking for Educational Platforms (ELERAG). arXiv:2512.05967. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: Granata, F., Mongiovì, M. et al. (2026). Enhancing Retrieval-Augmented Generation with Entity Linking for Educational Platforms (ELERAG). arXiv:2512.05967. https://arxiv.org/abs/2512.05967 ／ 本文 https://arxiv.org/html/2512.05967v1。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: ELERAG は実体リンキングを RAG に組み込み、専門と一般のドメインで効果の違いを報告する。
- **本研究との関係**: 閉じた地域知識への接地は共通し、本研究は日本語の自然公園で計画と利用者評価を行う。
- **出典**: `docs/09_gazetteer_survey.md`「B-3. 閉じたドメインの RAG — シノニム辞書／entity-aware」

### 4-15　24. 柴田健吾ほか（三菱重工業）(2025). 製造業で取り扱う実データを対象とした RAG の改善. 言語処理学会第31回年次大会 C5-3. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: 柴田健吾ほか（三菱重工業）(2025). 製造業で取り扱う実データを対象とした RAG の改善. 言語処理学会第31回年次大会 C5-3. https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/C5-3.pdf。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 製造業の実データで正規化・ハイブリッド検索・再ランクを評価し、LLM クエリ拡張が効かなかったと報告する。
- **本研究との関係**: 専門コーパスで検索を検証する点は共通し、本研究は観光の地域知識と体験計画を扱う。
- **出典**: `docs/09_gazetteer_survey.md`「B-3. 閉じたドメインの RAG — シノニム辞書／entity-aware」

### 4-16　25. 西川荘介ほか（ヤフー）(2023). 検索クエリにおける共起情報を活用した非曖昧ドメイン固有語辞書の構築: ランドマークの事例. 言語処理学会第29回年次大会 Q6-10. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: 西川荘介ほか（ヤフー）(2023). 検索クエリにおける共起情報を活用した非曖昧ドメイン固有語辞書の構築: ランドマークの事例. 言語処理学会第29回年次大会 Q6-10. https://www.anlp.jp/proceedings/annual_meeting/2023/pdf_dir/Q6-10.pdf。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 検索クエリの共起からランドマークのドメイン固有語辞書を構築する。
- **本研究との関係**: 地域の別称・地名検索は共通し、本研究は固定地域の知識を計画支援に使う。
- **出典**: `docs/09_gazetteer_survey.md`「B-2. 日本語 — 形態素解析のユーザー辞書・辞書マッチによる改善」

### 4-17　Introducing Contextual Retrieval

- **書誌**: 著者: （資料に記載なし）。題: Introducing Contextual Retrieval。会議／雑誌・媒体: Anthropic 公式。年／公開日: 2024-09-19。ID／URL: https://www.anthropic.com/engineering/contextual-retrieval。
- **要約**: 【企業技術記事】チャンクに文脈を付け、埋め込みと BM25・再ランクを併用する検索を紹介する。
- **本研究との関係**: 検索・根拠管理または評価の設計指針として関係するが、本研究は自然公園の地域知識と日帰り計画を現地参加者で評価する。
- **出典**: `docs/10_frontier_lab_retrieval.md`「A-1. Introducing Contextual Retrieval」

### 4-18　Effective context engineering for AI agents

- **書誌**: 著者: （資料に記載なし）。題: Effective context engineering for AI agents。会議／雑誌・媒体: Anthropic 公式。年／公開日: 2025-09-29。ID／URL: https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents。
- **要約**: 【企業技術記事】必要な情報を実行時に取得する方針や、検索・文脈管理を扱う。
- **本研究との関係**: 検索・根拠管理または評価の設計指針として関係するが、本研究は自然公園の地域知識と日帰り計画を現地参加者で評価する。
- **出典**: `docs/10_frontier_lab_retrieval.md`「A-2. Effective context engineering for AI agents」

### 4-19　Retrieval

- **書誌**: 著者: （資料に記載なし）。題: Retrieval（ガイド）。会議／雑誌・媒体: OpenAI 公式。年／公開日: （資料に記載なし）；ページ上不可。ID／URL: https://developers.openai.com/api/docs/guides/retrieval。
- **要約**: 【公式ガイド】ベクトルストア検索と検索設定を説明する。
- **本研究との関係**: 検索・根拠管理または評価の設計指針として関係するが、本研究は自然公園の地域知識と日帰り計画を現地参加者で評価する。
- **出典**: `docs/10_frontier_lab_retrieval.md`「B-1. Retrieval ガイド（概念上の正典ページ）」

### 4-20　File search

- **書誌**: 著者: （資料に記載なし）。題: File search（ツールガイド）。会議／雑誌・媒体: OpenAI 公式。年／公開日: （資料に記載なし）；ページ上不可。ID／URL: https://developers.openai.com/api/docs/guides/tools-file-search。
- **要約**: 【公式ガイド】Responses API のファイル検索を説明する。
- **本研究との関係**: 検索・根拠管理または評価の設計指針として関係するが、本研究は自然公園の地域知識と日帰り計画を現地参加者で評価する。
- **出典**: `docs/10_frontier_lab_retrieval.md`「B-2. File search ツールガイド（Responses API）」

## 5. 観光・自然公園・地域観光の情報提供とミスマッチ（体験価値、観光の満足）

### 5-01　Abdollahpouri, H., Mansoury, M., Burke, R., Mobasher, B. The Unfairness of Popularity Bias in Recommendation

- **書誌**: 著者・題（資料の書誌表記）: Abdollahpouri, H., Mansoury, M., Burke, R., Mobasher, B. The Unfairness of Popularity Bias in Recommendation。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2019-07。年: 2019。ID／URL: https://arxiv.org/abs/1907.13286
- **要約**: 人気への推薦の偏りがニッチな利用者に不公平に働くことを映画推薦で調べる。
- **本研究との関係**: 定番偏重と好みのずれは関係するが、本研究は非商業的な自然公園で過ごし方との一致を測る。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #17

### 5-02　Rahmani, H. A., Deldjoo, Y., Tourani, A., Naghiaei, M. The Unfairness of Active Users and Popularity Bias in Point-of-Interest Recommendation

- **書誌**: 著者・題（資料の書誌表記）: Rahmani, H. A., Deldjoo, Y., Tourani, A., Naghiaei, M. The Unfairness of Active Users and Popularity Bias in Point-of-Interest Recommendation。会議／雑誌・媒体: Bias@ECIR 2022。年: 2022。ID／URL: https://arxiv.org/abs/2202.13307
- **要約**: POI 推薦における活発な利用者と人気の偏りの不公平を分析する。
- **本研究との関係**: 場所推薦の偏りは共通の問題だが、本研究は地域知識を用いた日帰り体験計画を扱う。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #18

### 5-03　Bellogín, A., Dietz, L. W., Ricci, F., Sánchez, P. Point of Interest Recommendation: Pitfalls and Viable Solutions

- **書誌**: 著者・題（資料の書誌表記）: Bellogín, A., Dietz, L. W., Ricci, F., Sánchez, P. Point of Interest Recommendation: Pitfalls and Viable Solutions。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2025-07。年: 2025。ID／URL: https://arxiv.org/abs/2507.13725
- **要約**: POI 推薦の評価や実用上の落とし穴と解決策を整理する。
- **本研究との関係**: 地域の場所推薦は共通し、本研究は場所の順位だけでなく日帰りの体験計画を扱う。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #4

### 5-04　Modsching, M., Kramer, R., ten Hagen, K., Gretzel, U. Effectiveness of Mobile Recommender Systems for Tourist Destinations: A User Evaluation

- **書誌**: 著者・題（資料の書誌表記）: Modsching, M., Kramer, R., ten Hagen, K., Gretzel, U. Effectiveness of Mobile Recommender Systems for Tourist Destinations: A User Evaluation。会議／雑誌・媒体: IEEE IDAACS 2007（2007-09）。年: 2007。ID／URL: https://doi.org/10.1109/IDAACS.2007.4488505
- **要約**: 【書誌確認・数値は検索要約】観光地のモバイル推薦を利用者で評価する。
- **本研究との関係**: 現地での推薦支援評価は近く、本研究は LLM と計画コードを組み合わせ汎用 ChatGPT と比較する。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #5

### 5-05　辻本陵, 坪内孝太, 山下達雄, 松田裕貴, 諏訪博彦, 大内啓樹. レビュー情報を用いた LLM による観光地比較表生成

- **書誌**: 著者・題（資料の書誌表記）: 辻本陵, 坪内孝太, 山下達雄, 松田裕貴, 諏訪博彦, 大内啓樹. レビュー情報を用いた LLM による観光地比較表生成。会議／雑誌・媒体: 言語処理学会 第31回年次大会 P5-2, 2025-03。年: 2025。ID／URL: https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/P5-2.pdf
- **要約**: 観光地レビューから LLM で比較表を生成する日本語研究。
- **本研究との関係**: 観光の比較支援と地域データ利用は近く、本研究は日帰り体験の組み合わせと過ごし方を扱う。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #19

### 5-06　Klimashevskaia, A., Jannach, D., Elahi, M., Trattner, C. A survey on popularity bias in recommender systems

- **書誌**: 著者・題（資料の書誌表記）: Klimashevskaia, A., Jannach, D., Elahi, M., Trattner, C. A survey on popularity bias in recommender systems。会議／雑誌・媒体: User Modeling and User-Adapted Interaction, 2024。年: 2024。ID／URL: https://doi.org/10.1007/s11257-024-09406-0（arXiv 2308.01118）
- **要約**: 推薦における人気バイアスと監視・評価指標を整理するサーベイ。
- **本研究との関係**: 人気偏重によるずれは関係するが、本研究は自然公園で本人が望む過ごし方を主に評価する。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #24

### 5-07　Merinov, P., Ricci, F. Positive-Sum Impact of Multistakeholder Recommender Systems for Urban Tourism Promotion and User Utility

- **書誌**: 著者・題（資料の書誌表記）: Merinov, P., Ricci, F. Positive-Sum Impact of Multistakeholder Recommender Systems for Urban Tourism Promotion and User Utility。会議／雑誌・媒体: RecSys 2024（2024-10）, pp. 939–944。年: 2024。ID／URL: https://doi.org/10.1145/3640457.3688173
- **要約**: 【要旨のみ】都市観光の多主体推薦で観光振興と利用者効用の両立を扱う（資料の評価は模擬）。
- **本研究との関係**: 地域側と利用者側の目的は関係するが、本研究は商業化の進んでいない自然公園で本人の価値に注目する。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #26

### 5-08　Drápela, E. The Algorithm Effect: How AI-Driven Travel Planning Fuels Overtourism

- **書誌**: 著者・題（資料の書誌表記）: Drápela, E. The Algorithm Effect: How AI-Driven Travel Planning Fuels Overtourism。会議／雑誌・媒体: Mendel University Press, 2025, pp. 272–276。年: 2025。ID／URL: https://doi.org/10.11118/978-80-7701-025-2-0272
- **要約**: 【書誌・要旨／詳細未確認】AI 旅行計画の定番への偏りとオーバーツーリズムを扱う。
- **本研究との関係**: 定番偏重は関係するが、本研究は鳥海での体験価値のずれを現地で測る。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #28

### 5-09　Visitor Risk Perception and Messaging Influence Final Research Report

- **書誌**: 著者・機関: Land Safety Forum。題: Visitor Risk Perception and Messaging Influence Final Research Report。会議／雑誌・媒体: 調査報告。年／公開日: 2025-06。ID／URL: https://www.doc.govt.nz/globalassets/documents/about-doc/role/land-safety-forum/visitor-risk-perception-messaging-influence-research-field-research.pdf。
- **要約**: 登山前後の聞き取りでリスク認識・準備・情報源を調べ、計画段階からの情報提供を提言する。
- **本研究との関係**: 現地利用者の期待を現実に近づける課題は近く、本研究は対話による日帰り計画と価値のミスマッチを測る。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-10　Managing social norms for persuasive impact

- **書誌**: 著者・機関: Cialdini, R. B., Demaine, L. J., Sagarin, B. J., Barrett, D. W., Rhoads, K., Winter, P. L.。題: Managing social norms for persuasive impact。会議／雑誌・媒体: Social Influence 1(1), 3–15。年／公開日: 2006。ID／URL: https://research.fs.usda.gov/download/treesearch/45277.pdf。
- **要約**: 警告の社会規範の言い方によって、化石を持ち去る行動が逆に増える場合を報告する。
- **本研究との関係**: 自然公園の情報の言い方は共通の課題だが、本研究は計画時の個別条件と体験価値を扱う。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-11　The efficacy of combined educational and site management actions in reducing off-trail hiking in an urban-proximate protected area

- **書誌**: 著者・機関: Hockett, K. S., Marion, J. L., Leung, Y.-F.。題: The efficacy of combined educational and site management actions in reducing off-trail hiking in an urban-proximate protected area。会議／雑誌・媒体: Journal of Environmental Management。年／公開日: 2017。ID／URL: https://www.usgs.gov/publications/efficacy-combined-educational-and-site-management-actions-reducing-trail-hiking-urban。
- **要約**: 保護地域で教育と現地管理を組み合わせ、登山道を外れる行動の低減を調べる。
- **本研究との関係**: 自然公園の情報提供は関係するが、本研究は現地の道管理ではなく出発前の日帰り計画を支援する。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-12　Improving Voluntary Registration Through Location and Design of Trail Registration Stations

- **書誌**: 著者・機関: Petersen, M. E.。題: Improving Voluntary Registration Through Location and Design of Trail Registration Stations。会議／雑誌・媒体: USDA Forest Service Research Paper INT-336。年／公開日: 1985-04。ID／URL: https://www.archive.org/download/improvingvolunta336pete/improvingvolunta336pete.pdf。
- **要約**: 登山者の自主記帳について設置場所とデザインの影響を調べる。
- **本研究との関係**: 情報を出す場面の設計は関係するが、本研究は計画対話の中で条件・警告を提示する。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-13　Visitor Compliance with Bear Spray & Hiking Group Size in Yellowstone National Park

- **書誌**: 著者・機関: Gunther, K. A. ほか。題: Visitor Compliance with Bear Spray & Hiking Group Size in Yellowstone National Park。会議／雑誌・媒体: Yellowstone Science 23(2)。年／公開日: 2015。ID／URL: https://www.nps.gov/yell/learn/visitor-compliance-bear-spray-hiking-group-size.htm。
- **要約**: クマ撃退スプレー携帯や集団規模を調べ、説明の条件による差を資料が紹介する。
- **本研究との関係**: 自然公園の安全情報と行動は関係するが、本研究は警告提示そのものを安全行動の改善と同一視しない。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-14　The persuasive effects of warning messages

- **書誌**: 著者・機関: Lai, F., Xie, C., Zhang, J., Huang, R.。題: The persuasive effects of warning messages。会議／雑誌・媒体: Annals of Tourism Research 109。年／公開日: 2024。ID／URL: https://ideas.repec.org/a/eee/anture/v109y2024ics0160738324001063.html。
- **要約**: 【要旨のみ】レクリエーション場面のオンライン実験で警告文と安全行動の関係を調べる。
- **本研究との関係**: 警告の表現は関係するが、本研究は日帰り計画時の実参加者の期待・ミスマッチを測る。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-15　Into the Woods: Investigating the Effects of Weather Information and Attentiveness on Outdoor Recreational Activities

- **書誌**: 著者・機関: Woods, K.。題: Into the Woods: Investigating the Effects of Weather Information and Attentiveness on Outdoor Recreational Activities。会議／雑誌・媒体: University of Waterloo（学位論文）。年／公開日: 2024-11-22。ID／URL: https://uwspace.uwaterloo.ca/items/b6704816-922d-4950-a782-2cc0928e2763。
- **要約**: 【要旨】仮想登山のオンライン調査で雷雨情報と行動意向・注意の関係を調べる。
- **本研究との関係**: 天気を含む安全情報は共通し、本研究は地域の計画コードと対話を組み合わせる。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-16　資料４ 啓発ゲート設置事業の実施結果について

- **書誌**: 著者・機関: 長野県 観光スポーツ部 山岳高原観光課。題: 資料４ 啓発ゲート設置事業の実施結果について。会議／雑誌・媒体: 行政報告。年／公開日: （資料に記載なし）；PDF作成 2026-09-17。ID／URL: https://www.pref.nagano.lg.jp/kankoki/sangakusounan/documents/05_kentou3_file4.pdf。
- **要約**: 啓発ゲートでの指導と入山中止・行動変化を報告し、計画段階の情報提供の必要を資料が紹介する。
- **本研究との関係**: 力量・期待のずれを扱う点は関係するが、本研究は登山口の対面指導ではなく日帰りの対話計画を対象とする。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-17　資料2-2 登山道におけるヒグマによる危険事案発生時の対応の見直し

- **書誌**: 著者・機関: 知床世界自然遺産地域科学委員会 令和7年度第2回ヒグマWG。題: 資料2-2 登山道におけるヒグマによる危険事案発生時の対応の見直し。会議／雑誌・媒体: 委員会資料。年／公開日: （資料に記載なし）；PDF作成 2026-03-18。ID／URL: https://shiretokodata-center.env.go.jp/data/meeting/higuma_kaigi/r07/higuma_R0702_shiryo2-2.pdf。
- **要約**: クマ情報の基準・表現・行動との結び付きの課題と段階的な対応を扱う。
- **本研究との関係**: 地域安全情報を行動可能な形にする点は共通し、本研究は個別の1日計画に警告を組み込む。
- **出典**: `docs/20b_nature_park_supplement.md`「2.4 安全情報・警告の効果を数値で示した研究」

### 5-18　令和6年度国立公園における先進的な同時音声翻訳技術モデル実証業務 仕様書（骨子）

- **書誌**: 著者・機関: 環境省。題: 令和6年度国立公園における先進的な同時音声翻訳技術モデル実証業務 仕様書（骨子）。会議／雑誌・媒体: 調達仕様書。年／公開日: （資料に記載なし）；履行期限 2025-03-28。ID／URL: https://www.env.go.jp/content/000205658.pdf。
- **要約**: 3公園で専門用語の辞書登録と同時音声翻訳の実証を計画する（結果は資料で未確認）。
- **本研究との関係**: 地域の専門語と通信制約への対応は共通し、本研究は翻訳ではなく日帰り計画を支援する。
- **出典**: `docs/20b_nature_park_supplement.md`「2.1 環境省が主体の国立公園での AI・デジタル実証」

### 5-19　国立公園等多言語解説等整備事業 事業概要

- **書誌**: 著者・機関: 環境省。題: 国立公園等多言語解説等整備事業 事業概要。会議／雑誌・媒体: 行政事業資料。年／公開日: （資料に記載なし）。ID／URL: https://www.env.go.jp/content/000395949.pdf。
- **要約**: 多言語解説・誘導・利用案内と同時音声翻訳の実証・導入を扱う。
- **本研究との関係**: 自然公園の情報提供は共通し、本研究は価値の対話と検索・計画コードを組み合わせる。
- **出典**: `docs/20b_nature_park_supplement.md`「2.1 環境省が主体の国立公園での AI・デジタル実証」

### 5-20　[G19] Çelik, Banerjee, Wörndl, "Sustainable Tourism through Locality-Aware Recommendations", UMAP4GOOD 2026（CEUR Vol-4206）. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: [G19] Çelik, Banerjee, Wörndl, "Sustainable Tourism through Locality-Aware Recommendations", UMAP4GOOD 2026（CEUR Vol-4206）. https://ceur-ws.org/Vol-4206/UMAP4GOOD-5.pdf [学術]。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 地域性を考慮した推薦による持続可能な観光を扱う。
- **本研究との関係**: 地域観光の推薦は共通し、本研究は商業化の進んでいない公園で本人の体験価値との一致を測る。
- **出典**: `docs/15_global_travel_ai_services.md`「5. 参考文献／G. 学術・UX（本文内の区分名）」

### 5-21　[G20] Gong et al., "Does algorithmic filtering lead to filter bubbles in online tourist information searches?", Information Technology & Tourism 26(1), 2024-03. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: [G20] Gong et al., "Does algorithmic filtering lead to filter bubbles in online tourist information searches?", Information Technology & Tourism 26(1), 2024-03. https://pure.psu.edu/en/publications/does-algorithmic-filtering-lead-to-filter-bubbles-in-online-touri/ [学術]。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 観光情報検索のアルゴリズムによるフィルターバブルを扱う。
- **本研究との関係**: 推薦の偏りは関係するが、本研究は本人の過ごし方を明示して地域の体験を計画する。
- **出典**: `docs/15_global_travel_ai_services.md`「5. 参考文献／G. 学術・UX（本文内の区分名）」

### 5-22　Takahashi ほか（SEA 予稿草稿）

- **書誌**: 著者: Junta Takahashi ほか。題: Proposal for a System Using LLM to Increase Satisfaction and Reduce Decision-Making Costs in Outdoor Recreation Activities。会議／雑誌: SEA 予稿草稿。年: 2025。ID／URL: （資料に記載なし）。資料に記載の保存先: docs/research/prior/2025-Takahashi-SEA-preliminary-draft.pdf。
- **要約**: 【研究室内の草稿・README の記載のみ】鳥海で LoRaWAN＋LLM による観光案内を扱い、案内文の言語別評価と、会話提案・満足対意思決定コストの効果を示せなかった点を報告する。
- **本研究との関係**: 同じ鳥海で満足と意思決定支援を扱う直接の先行研究であり、本研究は体験提案・計画コードと過ごし方のミスマッチ評価を加える。
- **出典**: `docs/research/prior/README.md`「先行研究（研究室内）」

### 5-23　4E

- **書誌**: 著者: （資料に記載なし）。題: （資料に記載なし）；資料内の呼称: 4E。会議／雑誌: （資料に記載なし）。年: （資料に記載なし）。ID／URL: （資料に記載なし）。
- **要約**: 設計書は審美・教育・脱日常等を6つの体験価値軸への対応として示す。
- **本研究との関係**: 体験価値で計画を整理する発想は関係するが、本研究の6次元は設計上の対応付けで原尺度そのものではない。
- **出典**: `docs/superpowers/specs/2026-10-25-experience-based-design.md`「1. 体験価値の6次元」

### 5-24　DoVE

- **書誌**: 著者: （資料に記載なし）。題: （資料に記載なし）；資料内の呼称: DoVE。会議／雑誌: （資料に記載なし）。年: （資料に記載なし）。ID／URL: （資料に記載なし）。
- **要約**: 設計書は美的鑑賞・安らぎ・身体活動等を参照する一方、訪問後の測定道具のため直後評価に使わないとする。
- **本研究との関係**: 自然体験の価値の整理は関係するが、本研究は訪問前のプランの一致と期待を測る。
- **出典**: `docs/superpowers/specs/2026-10-25-experience-based-design.md`「1. 体験価値の6次元／8. 研究者が決めること」

### 5-25　TORE

- **書誌**: 著者: Ham（フルネームは（資料に記載なし））。題: （資料に記載なし）；資料内の呼称: TORE。会議／雑誌: （資料に記載なし）。年: （資料に記載なし）。ID／URL: （資料に記載なし）。
- **要約**: 設計書は主題の明確さ・自分との関連・整理・楽しさによる解説の評価を示す。
- **本研究との関係**: 体験のテーマと説明品質は関係するが、本研究は LLM が出す日帰りプランの解説を盲検評価する。
- **出典**: `docs/superpowers/specs/2026-10-25-experience-based-design.md`「4. テーマのある1日の組み立て／6. ChatGPT との比較評価」

### 5-26　環境省 熱中症予防情報サイト

- **書誌**: 著者・機関: 環境省。題: 熱中症予防情報サイト。会議／雑誌: （資料に記載なし；公的情報サイト）。年: （資料に記載なし）；資料の取得日 2026-10-12。ID／URL: https://www.wbgt.env.go.jp/wbgt.php。
- **要約**: 設計書は運動に関する指針の気温参考値を熱中症の注意判定の根拠として引用する。
- **本研究との関係**: 安全判定の公的根拠に関係するが、本研究は日最高気温を使う計画時の判定であり暑さ指数の実測とは区別する。
- **出典**: `docs/21_stage2_design.md`「19.1 決めた値」の表「熱中症の注意（GATE-WX-7）」

## 6. 評価方法（ユーザー評価の尺度・LLM 判定）

### 6-01　Chen, W. et al. TravelEval: A Comprehensive Benchmarking Framework for Evaluating LLM-Powered Travel Planning Agents

- **書誌**: 著者・題（資料の書誌表記）: Chen, W. et al. TravelEval: A Comprehensive Benchmarking Framework for Evaluating LLM-Powered Travel Planning Agents。会議／雑誌・媒体: KDD 2026（arXiv 2026-05）。年: 2026。ID／URL: https://arxiv.org/abs/2606.01046
- **要約**: TravelEval は正確さ・遵守・時間・空間・経済性・効用の6観点で旅行エージェントを評価する。
- **本研究との関係**: 計画の質を複数軸に分ける点は共通し、本研究は主観ミスマッチと満足の参加者間比較を加える。
- **出典**: `docs/14_travel_planning_research.md`「A-12 2026年の新しいベンチマーク」、参考文献表 #19

### 6-02　Yoon, S., He, Z., Echterhoff, J. M., McAuley, J. Evaluating Large Language Models as Generative User Simulators for Conversational Recommendation

- **書誌**: 著者・題（資料の書誌表記）: Yoon, S., He, Z., Echterhoff, J. M., McAuley, J. Evaluating Large Language Models as Generative User Simulators for Conversational Recommendation。会議／雑誌・媒体: NAACL 2024。年: 2024。ID／URL: https://arxiv.org/abs/2403.09738
- **要約**: 会話型推薦の LLM 模擬利用者は実利用者より甘く画一的になりうると分析する。
- **本研究との関係**: 対話評価は関係するが、本研究は現地の実参加者を主な評価対象とする。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #22

### 6-03　Zhang, A., Chen, Y., Sheng, L., Wang, X., Chua, T.-S. On Generative Agents in Recommendation（Agent4Rec）

- **書誌**: 著者・題（資料の書誌表記）: Zhang, A., Chen, Y., Sheng, L., Wang, X., Chua, T.-S. On Generative Agents in Recommendation（Agent4Rec）。会議／雑誌・媒体: SIGIR 2024（立場論文）。年: 2024。ID／URL: https://arxiv.org/abs/2310.10108
- **要約**: 【立場論文】Agent4Rec は推薦に生成エージェントを使う問題を扱い、低評価を出さない模擬の傾向も資料が紹介する。
- **本研究との関係**: 利用者反応の評価は関係するが、本研究は実参加者のミスマッチと満足を測る。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #23

### 6-04　Zhu, L., Huang, X., Sang, J. How Reliable is Your Simulator? An Analysis on the Limitations of Current LLM-based User Simulators for Conversational Recommendation

- **書誌**: 著者・題（資料の書誌表記）: Zhu, L., Huang, X., Sang, J. How Reliable is Your Simulator? An Analysis on the Limitations of Current LLM-based User Simulators for Conversational Recommendation。会議／雑誌: （資料に記載なし）。媒体・版: arXiv 2024-03。年: 2024。ID／URL: https://arxiv.org/abs/2403.16416
- **要約**: 【要旨のみ】会話型推薦の LLM 模擬利用者の限界を分析する。
- **本研究との関係**: 模擬の妥当性は関係するが、本研究は現地参加者間の比較を主とする。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #24

### 6-05　Knijnenburg, B. P., Willemsen, M. C. Evaluating Recommender Systems with User Experiments

- **書誌**: 著者・題（資料の書誌表記）: Knijnenburg, B. P., Willemsen, M. C. Evaluating Recommender Systems with User Experiments。会議／雑誌・媒体: Recommender Systems Handbook, 2015。年: 2015。ID／URL: https://doi.org/10.1007/978-1-4899-7637-6_9
- **要約**: 【書誌のみ】推薦システムを利用者実験で評価する方法を扱う。
- **本研究との関係**: 利用者評価は共通し、本研究はログインなしの汎用 ChatGPT との現地参加者間比較を行う。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #28

### 6-06　Pu, P., Chen, L., Hu, R. A user-centric evaluation framework for recommender systems（ResQue）

- **書誌**: 著者・題（資料の書誌表記）: Pu, P., Chen, L., Hu, R. A user-centric evaluation framework for recommender systems（ResQue）。会議／雑誌・媒体: RecSys 2011。年: 2011。ID／URL: https://doi.org/10.1145/2043932.2043962
- **要約**: 【書誌のみ】ResQue は推薦の品質・利用者体験を扱う利用者中心の評価枠組み。
- **本研究との関係**: 推薦の適合・説明・信頼・満足の評価に関係し、本研究は過ごし方の主観ミスマッチも分けて測る。
- **出典**: `docs/19_preference_learning_deep.md`「6. 参考文献」、参考文献表 #29

### 6-07　Peska, L., Vojtas, P. Off-line vs. On-line Evaluation of Recommender Systems in Small E-commerce

- **書誌**: 著者・題（資料の書誌表記）: Peska, L., Vojtas, P. Off-line vs. On-line Evaluation of Recommender Systems in Small E-commerce。会議／雑誌・媒体: ACM Hypertext 2020（arXiv v3 2020-06）。年: 2020。ID／URL: https://arxiv.org/abs/1809.03186
- **要約**: 小規模電子商取引の推薦をオフラインとオンラインで評価し、両者の差を扱う。
- **本研究との関係**: ログ上の精度と実利用者の効果を分ける点は共通し、本研究は現地参加者のミスマッチと満足を測る。
- **出典**: `docs/19b_preference_learning_supplement.md`「5. 参考文献」、参考文献表 #3

### 6-08　Dallaire, "Practical RAG Evaluation: A Rarity-Aware Set-Based Metric and Cost-Latency-Quality Trade-offs"（RA-nWG@K / PROC）

- **書誌**: 著者・題（資料の書誌表記）: Dallaire, "Practical RAG Evaluation: A Rarity-Aware Set-Based Metric and Cost-Latency-Quality Trade-offs"（RA-nWG@K / PROC）。会議／雑誌・媒体: プレプリント。年: 2025。ID／URL: https://arxiv.org/abs/2511.09545
- **要約**: RAG の検索を集合単位・希少性を考慮して評価し、費用・遅延・品質の関係も扱う。
- **本研究との関係**: 地域知識の根拠回収の評価に関係するが、本研究は計画と価値の一致も測る。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-1. recall@k / nDCG を超える指標 — 2026年に実際に使われているもの」、参考文献表 #80

### 6-09　Saad-Falcon ほか, "ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems"（PPI。約150件の人間注釈で校正）

- **書誌**: 著者・題（資料の書誌表記）: Saad-Falcon ほか, "ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems"（PPI。約150件の人間注釈で校正）。会議／雑誌・媒体: **NAACL 2024**。年: 2024。ID／URL: https://aclanthology.org/2024.naacl-long.20.pdf
- **要約**: ARES は検索文脈・回答の関連性と根拠への忠実性を人間注釈で校正する自動評価枠組み。
- **本研究との関係**: 自動評価と人の判定を接続する点は関係するが、本研究は現地参加者の主観ミスマッチを本人に尋ねる。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-2. RAGAS の現状と後継」、参考文献表 #82

### 6-10　Ru ほか, "RAGChecker: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation"（**PDF未読。相関の主張はアブストラクト由来**）

- **書誌**: 著者・題（資料の書誌表記）: Ru ほか, "RAGChecker: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation"（**PDF未読。相関の主張はアブストラクト由来**）。会議／雑誌・媒体: **NeurIPS 2024 D&B**。年: 2024。ID／URL: https://proceedings.neurips.cc/paper_files/paper/2024/file/27245589131d17368cccdfa990cbf16e-Paper-Datasets_and_Benchmarks_Track.pdf
- **要約**: 【要旨のみ】RAGChecker は主張単位で検索器と生成器の誤りを分けて診断する。
- **本研究との関係**: 検索不足と生成誤りを分ける点は関係するが、本研究は計画の実行可能性も評価する。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-2. RAGAS の現状と後継」、参考文献表 #83

### 6-11　Friel ほか, "RAGBench / TRACe"（10万例、5産業ドメイン）

- **書誌**: 著者・題（資料の書誌表記）: Friel ほか, "RAGBench / TRACe"（10万例、5産業ドメイン）。会議／雑誌・媒体: プレプリント。年: 2024。ID／URL: https://arxiv.org/abs/2407.11005
- **要約**: RAGBench／TRACe は複数産業ドメインで根拠の利用・関連性・遵守・完全性を評価する。
- **本研究との関係**: 根拠に基づく応答評価は共通し、本研究は地域観光の計画と価値を対象にする。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-2. RAGAS の現状と後継」、参考文献表 #84

### 6-12　Norman, Rivera, Hughes（UC Berkeley）, "Reliability without Validity: A Systematic, Large-Scale Evaluation of LLM-as-a-Judge Models Across Agreement, Consistency, and Bias"（21判定モデル / 約541,000判定。**MVVP**）

- **書誌**: 著者・題（資料の書誌表記）: Norman, Rivera, Hughes（UC Berkeley）, "Reliability without Validity: A Systematic, Large-Scale Evaluation of LLM-as-a-Judge Models Across Agreement, Consistency, and Bias"（21判定モデル / 約541,000判定。**MVVP**）。会議／雑誌・媒体: プレプリント。年: 2026。ID／URL: https://arxiv.org/abs/2606.19544
- **要約**: LLM 判定の一致・再現性・バイアスを大規模に調べ、再現性と妥当性の違いを示す。
- **本研究との関係**: LLM 判定を利用する際の検証に関係し、本研究では参加者の主観と事実・成立の判定を分ける。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-3. LLM-as-judge の信頼性 — 2026年の定量的実態」、参考文献表 #86

### 6-13　Kohli（Apple）, "Nine Judges, Two Effective Votes: Correlated Errors Undermine LLM Evaluation Panels"（**9判定者 → 実効2.18票**。PoLL の独立性前提を定量的に反証）

- **書誌**: 著者・題（資料の書誌表記）: Kohli（Apple）, "Nine Judges, Two Effective Votes: Correlated Errors Undermine LLM Evaluation Panels"（**9判定者 → 実効2.18票**。PoLL の独立性前提を定量的に反証）。会議／雑誌・媒体: プレプリント。年: 2026。ID／URL: https://arxiv.org/abs/2605.29800
- **要約**: 複数 LLM 判定者の誤りが相関し、多数決の独立な情報量が小さくなることを報告する。
- **本研究との関係**: 自動評価の信頼性に関係するが、本研究の利用者満足は実参加者から得る。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-3. LLM-as-judge の信頼性 — 2026年の定量的実態」、参考文献表 #87

### 6-14　Mukherjee, Hamna, Bali, Sitaram, "The Geometry of LLM-as-Judge: Why Inter-LLM Consensus Is Not Human Alignment"（主観ルーブリックで人間一致の58〜66%。**検証可能タスクでは差が縮む**）

- **書誌**: 著者・題（資料の書誌表記）: Mukherjee, Hamna, Bali, Sitaram, "The Geometry of LLM-as-Judge: Why Inter-LLM Consensus Is Not Human Alignment"（主観ルーブリックで人間一致の58〜66%。**検証可能タスクでは差が縮む**）。会議／雑誌・媒体: プレプリント。年: 2026。ID／URL: https://arxiv.org/abs/2606.03043
- **要約**: LLM 判定者間の合意が人間との整合を意味しないことを主観ルーブリック等で示す。
- **本研究との関係**: 価値や満足を LLM 判定で代替する限界に関係し、本研究は本人のミスマッチを直接測る。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-3. LLM-as-judge の信頼性 — 2026年の定量的実態」、参考文献表 #88

### 6-15　Selvam, Ghosh, "Eval-Pair Matrix: Answer-Paired Meta-Evaluation of LLM Judges for Grounded RAG"（**grounded RAG では自己優先バイアスがほぼゼロ: −0.5pt, CI [−2.7,+1.7]**）

- **書誌**: 著者・題（資料の書誌表記）: Selvam, Ghosh, "Eval-Pair Matrix: Answer-Paired Meta-Evaluation of LLM Judges for Grounded RAG"（**grounded RAG では自己優先バイアスがほぼゼロ: −0.5pt, CI [−2.7,+1.7]**）。会議／雑誌・媒体: プレプリント。年: 2026。ID／URL: https://arxiv.org/abs/2607.10626
- **要約**: 根拠付き RAG の回答対を用いて判定者をメタ評価し、自己優先バイアスを検討する。
- **本研究との関係**: 根拠付き回答の自動評価は関係するが、本研究は計画の成立と利用者の主観を別に評価する。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-3. LLM-as-judge の信頼性 — 2026年の定量的実態」、参考文献表 #89

### 6-16　Kotawala（プリンストン大）, "Resolution Diagnostics for Paired LLM Evaluation"（**MDE / N\* / 解像度比 q**。Cohen 1988・G\*Power・R `pwr` が対応つき N\* を約2倍過小評価）

- **書誌**: 著者・題（資料の書誌表記）: Kotawala（プリンストン大）, "Resolution Diagnostics for Paired LLM Evaluation"（**MDE / N\* / 解像度比 q**。Cohen 1988・G\*Power・R `pwr` が対応つき N\* を約2倍過小評価）。会議／雑誌・媒体: プレプリント。年: 2026。ID／URL: https://arxiv.org/abs/2605.30315
- **要約**: LLM の対応付き比較における検出可能な差・必要標本数・解像度を診断する。
- **本研究との関係**: 小標本の差の解釈には関係するが、本研究の現地実験は参加者間比較であり、そのまま同じ標本数式は適用できない。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-5. 2026年標準の閉じたドメインRAG評価手順 — および44問の誤差棒」、参考文献表 #91

### 6-17　Arawjo, "How to Run Statistics over LLM Judges and Trust the Results: Calibrated Inference for Small-Sample AI Evaluation with `evalstats`"（**N<100 でブートストラップCIを推奨しない**。PPI 校正は25〜30件以上）

- **書誌**: 著者・題（資料の書誌表記）: Arawjo, "How to Run Statistics over LLM Judges and Trust the Results: Calibrated Inference for Small-Sample AI Evaluation with `evalstats`"（**N<100 でブートストラップCIを推奨しない**。PPI 校正は25〜30件以上）。会議／雑誌・媒体: プレプリント。年: 2026。ID／URL: https://arxiv.org/abs/2609.35815
- **要約**: 小標本の LLM 判定を校正して統計的推論する方法を扱う。
- **本研究との関係**: 自動評価の誤差を考慮する点は関係するが、本研究は現地の人による満足・ミスマッチも測る。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-5. 2026年標準の閉じたドメインRAG評価手順 — および44問の誤差棒」、参考文献表 #92

### 6-18　亀井遼平, 坂田将樹, 邊土名朝飛, 栗原健太郎, 乾健太郎「JHARS: RAG 設定における日本語 Hallucination 評価ベンチマークの構築と分析」**NLP2025 Q2-17**（450応答・文単位3注釈者。3/3一致 90.37%。**GPT-4o 検出器の F1 は 10.08〜17.07%**）

- **書誌**: 著者・題（資料の書誌表記）: 亀井遼平, 坂田将樹, 邊土名朝飛, 栗原健太郎, 乾健太郎「JHARS: RAG 設定における日本語 Hallucination 評価ベンチマークの構築と分析」**NLP2025 Q2-17**（450応答・文単位3注釈者。3/3一致 90.37%。**GPT-4o 検出器の F1 は 10.08〜17.07%**）。会議／雑誌・媒体: 年次大会予稿。データは CC BY 4.0。年: 2025。ID／URL: https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/Q2-17.pdf / https://github.com/cl-tohoku/JHARS
- **要約**: JHARS は日本語 RAG 応答を文単位で注釈し、幻覚検出器の限界を評価する。
- **本研究との関係**: 日本語の事実誤り評価は共通し、本研究は地域の正本とコード検証・人手確認を用いる。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-4. 日本語固有のRAG評価」、参考文献表 #94

### 6-19　Shams, "LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic RAG"（**groundedness のみの評価は古い証拠・誤セッション証拠の下で偽陽性を生む**）

- **書誌**: 著者・題（資料の書誌表記）: Shams, "LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic RAG"（**groundedness のみの評価は古い証拠・誤セッション証拠の下で偽陽性を生む**）。会議／雑誌・媒体: **単著プレプリント**。年: 2026。ID／URL: https://arxiv.org/abs/2607.27353
- **要約**: LayerRAG-Bench は古い証拠・異なるセッションの証拠などに対するエージェント RAG の信頼性を扱う。
- **本研究との関係**: 地域情報の時点と会話条件を守る必要は共通し、本研究は実行可能な日帰り計画に結び付ける。
- **出典**: `docs/11_retrieval_sota_2026.md`「E-6. Agentic / 多ターン検索ループの評価」、参考文献表 #99

### 6-20　Demystifying evals for AI agents

- **書誌**: 著者: （資料に記載なし）。題: Demystifying evals for AI agents。会議／雑誌・媒体: Anthropic 公式。年／公開日: 2026-01-09。ID／URL: https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents。
- **要約**: 【企業技術記事】エージェント評価で結果・過程・複数試行を扱う。
- **本研究との関係**: 検索・根拠管理または評価の設計指針として関係するが、本研究は自然公園の地域知識と日帰り計画を現地参加者で評価する。
- **出典**: `docs/10_frontier_lab_retrieval.md`「A-9. Demystifying evals for AI agents」

### 6-21　A19. N. Tintarev, J. Masthoff, "Explaining Recommendations: Design and Evaluation", Recommender Systems Handbook 2nd ed., 2015, pp.353–382. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: A19. N. Tintarev, J. Masthoff, "Explaining Recommendations: Design and Evaluation", Recommender Systems Handbook 2nd ed., 2015, pp.353–382. https://abdn.elsevierpure.com/en/publications/explaining-recommendations-design-and-evaluation/。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 推薦説明の設計と評価を整理する章。
- **本研究との関係**: 推薦理由の評価に関係するが、本研究は日帰り計画の主観ミスマッチと正確さも分けて測る。
- **出典**: `docs/18_presentation_and_maps.md`「2.5 会話型 UI の研究（根拠の強さつき）」

### 6-22　[G16] González-Sanz, Cantador, Bellogín, "LLM-based Generation of Personalized, Context-aware City Tourist Itineraries: A User Study with GPT Trip Planner", RecTour 2025（CEUR Vol-4052）, 2025-09-22. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: [G16] González-Sanz, Cantador, Bellogín, "LLM-based Generation of Personalized, Context-aware City Tourist Itineraries: A User Study with GPT Trip Planner", RecTour 2025（CEUR Vol-4052）, 2025-09-22. https://ceur-ws.org/Vol-4052/paper6.pdf [学術]。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: 都市の個人化・文脈付き旅程を30人・60旅程で評価し、時間の一貫性や人気地点への依存を課題として挙げる。
- **本研究との関係**: 実利用者による旅程評価は近く、本研究は自然公園と過ごし方の主観ミスマッチを扱う。
- **出典**: `docs/15_global_travel_ai_services.md`「5. 参考文献／G. 学術・UX（本文内の区分名）」

### 6-23　[G25] Jirpongopas et al., "Persuasive or Neutral? A Field Experiment on Generative AI in Online Travel Planning", arXiv:2509.14259, 2025-09-12. 

- **書誌**: 著者・題・会議／雑誌・年・ID／URL（資料の記載）: [G25] Jirpongopas et al., "Persuasive or Neutral? A Field Experiment on Generative AI in Online Travel Planning", arXiv:2509.14259, 2025-09-12. https://arxiv.org/abs/2509.14259 [学術]。この表記に無い書誌項目は（資料に記載なし）。
- **要約**: オンライン旅行計画で説得的・中立的な生成 AI をフィールド実験で比較する。
- **本研究との関係**: 旅行 AI の実利用者比較は共通し、本研究は地域特化エージェントとログインなしの汎用 ChatGPT を比較する。
- **出典**: `docs/15_global_travel_ai_services.md`「5. 参考文献／G. 学術・UX（本文内の区分名）」

### 6-24　MTE

- **書誌**: 著者: （資料に記載なし）。題: （資料に記載なし）；資料内の呼称: MTE。会議／雑誌: （資料に記載なし）。年: （資料に記載なし）。ID／URL: （資料に記載なし）。
- **要約**: 設計書は知識・リフレッシュ・地元文化・新奇性等に言及し、予期の形への変更は妥当性未検証とする。
- **本研究との関係**: 体験の質の観点は関係するが、本研究の利用直後の期待評価を訪問後尺度の妥当性で正当化はできない。
- **出典**: `docs/superpowers/specs/2026-10-25-experience-based-design.md`「6. ChatGPT との比較評価」

### 6-25　Voutsa ら 2025

- **書誌**: 著者: Voutsa ら。題: （資料に記載なし）；資料内の呼称: Voutsa ら 2025。会議／雑誌: （資料に記載なし）。年: 2025。ID／URL: （資料に記載なし）。
- **要約**: 設計書は体験タグの LLM 下書きを1件ずつ行う根拠として引用する。
- **本研究との関係**: LLM 支援のタグ付けは関係するが、本研究では人が確認した体験タグで両群のプランを評価する。
- **出典**: `docs/superpowers/specs/2026-10-25-experience-based-design.md`「3. 76件へのタグ付け」

### 6-26　Törnberg 2024

- **書誌**: 著者: Törnberg。題: （資料に記載なし）；資料内の呼称: Törnberg 2024。会議／雑誌: （資料に記載なし）。年: 2024。ID／URL: （資料に記載なし）。
- **要約**: 設計書はプロンプト固定後の LLM と人の一致の報告の根拠として引用する。
- **本研究との関係**: LLM 注釈の妥当性確認は関係するが、本研究では盲検の人手タグ付けと一致を報告する。
- **出典**: `docs/superpowers/specs/2026-10-25-experience-based-design.md`「3. 76件へのタグ付け」

## 7. 実在のサービス（学術文献と区別）

### 7-01　ChatGPT（素の対話）

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: ChatGPT（素の対話）。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.qatar-tribune.com/article/187899/opinion/will-ai-help-or-wreck-your-summer-vacation/amp。紹介資料の書誌（資料表記）: - [A17] Qatar Tribune（Bloomberg Opinion 転載, C. Thorbecke）, "Will AI help or wreck your summer vacation?", 2025-08-03. https://www.qatar-tribune.com/article/187899/opinion/will-ai-help-or-wreck-your-summer-vacation/amp [実地]
- **要約**: 汎用の自由文対話で旅行相談に応じる一方、資料は閉業施設・定番偏重・嗜好のずれ等の実地報告を紹介する。
- **本研究との関係**: 本研究の比較相手だが、資料中の記憶・アプリ連携の事例をログインなし条件の機能と同一視しない。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-02　ChatGPT agent／Operator

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: ChatGPT agent／Operator。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://triptease.com/resources/agentic-ai-operator-test。紹介資料の書誌（資料表記）: - [A15] Triptease, Operator test, 2025-04-25. https://triptease.com/resources/agentic-ai-operator-test [実地・業者]
- **要約**: 複数サイトの検索・予約操作を代行するが、資料は日付選択や認証等での失敗・人への差し戻しを紹介する。
- **本研究との関係**: 旅行対話は共通し、本研究は予約代行ではなく地域の日帰り体験計画を支援する。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-03　Microsoft Copilot Actions

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Microsoft Copilot Actions。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://tech.yahoo.com/ai/articles/let-microsoft-copilot-book-dinner-132703543.html。紹介資料の書誌（資料表記）: - [A18] Yahoo Tech（PCMag 転載, M. Muchmore）, "Let Microsoft Copilot book dinner", 2025-08-12 更新. https://tech.yahoo.com/ai/articles/let-microsoft-copilot-book-dinner-132703543.html [実地]
- **要約**: 提携サイトで旅行関連操作を代行する方式で、資料は位置の誤認や手入力への差し戻しを紹介する。
- **本研究との関係**: 対話支援は共通し、本研究は地域カタログと計画コードで1日を組む。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-04　Perplexity（旅行・ホテル予約）

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Perplexity（旅行・ホテル予約）。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.triptease.com/resources/perplexity-ai-hotel-search-agent。紹介資料の書誌（資料表記）: - [A20] Triptease, Perplexity AI hotel search agent, 2025-03-27. https://www.triptease.com/resources/perplexity-ai-hotel-search-agent [業者]
- **要約**: 旅行回答と Selfbook を介した予約・Tripadvisor の口コミを扱う（実地記事の詳細は未確認）。
- **本研究との関係**: 検索に基づく旅行相談は共通し、本研究は地域体験の実行可能性と価値の一致を扱う。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-05　Amazon Alexa+（Expedia 連携）

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Amazon Alexa+（Expedia 連携）。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.travolution.com/news/technology/amazon-expands-alexa-with-four-partners-including-expedia/。紹介資料の書誌（資料表記）: - [A21] Travolution, "Amazon expands Alexa+ with four partners, including Expedia", 2026-01-06. https://www.travolution.com/news/technology/amazon-expands-alexa-with-four-partners-including-expedia/ [公式の報道]
- **要約**: 音声会話で比較・予約・変更を支援すると公式説明（実地評価なし）。
- **本研究との関係**: 会話による旅行支援は共通し、本研究は音声予約より日帰りの体験計画を対象にする。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-06　Kayak（AI Mode／Ask AI）

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Kayak（AI Mode／Ask AI）。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.kayak.com/ai/。紹介資料の書誌（資料表記）: - [B27] KAYAK, AI ページ（kayak.ai の転送先）, 日付なし. https://www.kayak.com/ai/ [公式]
- **要約**: 自由文で予算や行き先を相談し、実在の価格と予約可能性を示す。
- **本研究との関係**: 確かなデータで答える点は共通し、本研究は自然公園の非商業的な体験も扱う。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-07　Trip.com（TripGenie／Trip.Planner）

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Trip.com（TripGenie／Trip.Planner）。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.altexsoft.com/travel-industry-news/trip-com-launches-ai-trip-planner-for-custom-itineraries/。紹介資料の書誌（資料表記）: - [B33] AltexSoft, "Trip.com Launches AI Trip.Planner for Custom Itineraries", 2025-08-29. https://www.altexsoft.com/travel-industry-news/trip-com-launches-ai-trip-planner-for-custom-itineraries/
- **要約**: 行き先・日数・旅のスタイルや画像から、予約リンク付き行程・経路編集を提供すると説明する。
- **本研究との関係**: 個人化した計画は共通し、本研究は自社予約在庫より地域の体験・規則・安全を軸にする。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-08　Priceline Penny

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Priceline Penny。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.hoteldive.com/news/priceline-travel-booking-agentic-ai-penny/822647/。紹介資料の書誌（資料表記）: - [B35] Hotel Dive, "Where Priceline wants to take travel booking with agentic AI", 2026-06-05. https://www.hoteldive.com/news/priceline-travel-booking-agentic-ai-penny/822647/
- **要約**: 今回の目的と普段の好みを分け、予約履歴や管理できる参照データを使うと公式説明する。
- **本研究との関係**: 今回の価値と長期嗜好の区別は共通し、本研究はログインなし比較下の地域日帰り計画を扱う。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-09　Hopper HTS Assist

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Hopper HTS Assist。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://venturebeat.com/ai/hoppers-ai-agent-can-book-flights-and-cancel-trips-without-human-help。紹介資料の書誌（資料表記）: - [B40] VentureBeat, "Hopper's AI agent can book flights and cancel trips without human help", 2025-10-01. https://venturebeat.com/ai/hoppers-ai-agent-can-book-flights-and-cancel-trips-without-human-help
- **要約**: 旅行変更・払い戻し等の窓口を音声・チャットで自動化する。
- **本研究との関係**: 旅行の会話支援は関係するが、本研究は予約後の窓口より体験計画を対象にする。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-10　MakeMyTrip Myra

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: MakeMyTrip Myra。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.altexsoft.com/travel-industry-news/makemytrip-beta-tests-conversational-ai-agent。紹介資料の書誌（資料表記）: - [B43] AltexSoft, "MakeMyTrip Beta-Tests Conversational AI Agent", 2025-08-08. https://www.altexsoft.com/travel-industry-news/makemytrip-beta-tests-conversational-ai-agent
- **要約**: 音声・文字で月・予算・避けたい交通手段等を聞き、価格・行程・予約を会話で扱うと説明する。
- **本研究との関係**: 条件の対話取得は共通し、本研究は地域の過ごし方と日帰りの成立に焦点を置く。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-11　Skyscanner Savvy Search

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Skyscanner Savvy Search。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.ttgasia.com/2024/05/17/skyscanner-unveils-new-generative-ai-travel-planning-tool/。紹介資料の書誌（資料表記）: - [B47] TTG Asia, "Skyscanner unveils new generative AI travel planning tool", 2024-05-17. https://www.ttgasia.com/2024/05/17/skyscanner-unveils-new-generative-ai-travel-planning-tool/
- **要約**: 自由文から行き先候補を最大3件提示し航空券検索につなぐ。
- **本研究との関係**: 対話で候補を得る点は共通し、本研究は目的地選択ではなく地域内の体験を組み合わせる。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-12　Layla

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Layla。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.endlesstravelplans.com/guides/planning-tools/layla-ai-review。紹介資料の書誌（資料表記）: - [C9] Endless Travel Plans, "Layla AI review", 2026-08 更新. https://www.endlesstravelplans.com/guides/planning-tools/layla-ai-review
- **要約**: 会話から日ごとの下書きと価格を提示する一方、資料は地点誤り・条件忘却等のレビューを紹介する。
- **本研究との関係**: 対話で旅程を作る点は共通し、本研究は地域知識とコードによる検証を明示する。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-13　Roam Around

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Roam Around。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://justasklayla.substack.com/p/roam-around-is-becoming-layla。紹介資料の書誌（資料表記）: - [C34] Layla Substack, "Roam Around is becoming Layla", 2024-03-07. https://justasklayla.substack.com/p/roam-around-is-becoming-layla [公式]
- **要約**: 旅行の自由文から旅程を作るサービスで、資料では Layla への統合・ブランド廃止を紹介する。
- **本研究との関係**: LLM による旅程生成は共通し、本研究は自然公園の固定知識と計画コードを用いる。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-14　iPlan.ai

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: iPlan.ai。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://justuseapp.com/en/app/1611716564/iplan-ai-ai-travel-planner/reviews。紹介資料の書誌（資料表記）: - [C20] Justuseapp, iplan.ai reviews（App Store の評価の集約）, 2025-11-12. https://justuseapp.com/en/app/1611716564/iplan-ai-ai-travel-planner/reviews [声]
- **要約**: 選択した行き先・日付から時間枠付きの行程を生成し、資料は嗜好無視や編集制限の利用者レビューを紹介する。
- **本研究との関係**: 時間付きの計画は共通し、本研究は対話による価値の確認と修正を重視する。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-15　Wonderplan

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Wonderplan。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://sevencorners.com/blog/travel-tips/should-you-use-ai-to-plan-your-vacation。紹介資料の書誌（資料表記）: - [C3] Seven Corners（B. Hart）, "How to Use AI for Planning a Trip + Reviews of Best Free AI", 2025-08-01. https://sevencorners.com/blog/travel-tips/should-you-use-ai-to-plan-your-vacation [実地]
- **要約**: フォームで日付・同行者・活動を指定し、並べ替え・追加・削除や PDF を提供する。
- **本研究との関係**: 旅程作成は共通し、本研究は価値を対話で確認して地域内の実行可能性を検証する。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-16　Trip Planner AI

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Trip Planner AI。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://tripplanner.ai/。紹介資料の書誌（資料表記）: - [C23] Trip Planner AI 公式, 日付なし. https://tripplanner.ai/ [公式]
- **要約**: スタイル・予算・時間から、時刻・経路・予算と差し替え操作を提供すると説明する（独立評価なし）。
- **本研究との関係**: 計画の構造と修正は共通し、本研究は鳥海の体験・安全・季節に特化する。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-17　Vacay

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Vacay。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.vacay.io/。紹介資料の書誌（資料表記）: - [C29] vacay.io（GoDaddy の売り物ページへ転送）, 2026-10-11 観察. https://www.vacay.io/
- **要約**: 自由文の旅行相談で、資料は結果が出ない実地例とドメイン売却表示を紹介する（終了発表は未確認）。
- **本研究との関係**: 旅行相談は共通し、本研究は地域に限定した知識と計画コードを用いる。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-18　GuideGeek

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: GuideGeek。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://en.wikipedia.org/wiki/GuideGeek。紹介資料の書誌（資料表記）: - [C27] Wikipedia, "GuideGeek", 日付なし. https://en.wikipedia.org/wiki/GuideGeek
- **要約**: WhatsApp 等で旅行相談を提供し、観光局向け専用版を収益源とする。
- **本研究との関係**: 地域観光の対話案内は共通し、本研究は日帰り計画の成立と本人の価値の一致を測る。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-19　Airial

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Airial。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://techcrunch.com/2025/06/30/former-meta-engineers-airial-travel-tool-helps-travelers-solve-logistics-planning-with-ai。紹介資料の書誌（資料表記）: - [C24] TechCrunch, "Former Meta engineers' Airial travel tool…", 2025-06-30. https://techcrunch.com/2025/06/30/former-meta-engineers-airial-travel-tool-helps-travelers-solve-logistics-planning-with-ai
- **要約**: 食事制限で候補を絞り、行程・乗り換え・待ち時間を地図で示すと説明する（独立評価なし）。
- **本研究との関係**: 条件を満たす計画は共通し、本研究は自然公園の安全・季節と体験価値を扱う。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-20　Wanderboat

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Wanderboat。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://globetrender.com/2024/07/17/wanderboat-adventures-ai/。紹介資料の書誌（資料表記）: - [C25] GlobeTrender, "Wanderboat designs adventures using AI", 2024-07-17. https://globetrender.com/2024/07/17/wanderboat-adventures-ai/
- **要約**: 利用から嗜好を学ぶと宣伝し、会話とコミュニティを提供する（学習の仕組み不明）。
- **本研究との関係**: 反応による個人化は関係するが、本研究は固定された価値軸とコードの更新を用いる。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-21　Stippl

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Stippl。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.stippl.io/ai-travel-planner。紹介資料の書誌（資料表記）: - [C32] Stippl, AI Travel Planner, 日付なし（© 2026）. https://www.stippl.io/ai-travel-planner [公式]
- **要約**: 行き先・日付・予算・食事と旅のスタイルから、編集・差し替えできる日程を提供すると説明する。
- **本研究との関係**: 条件とスタイルによる計画は共通し、本研究は自然公園での過ごし方を対話で確認する。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-22　Roameo

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Roameo。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.producthunt.com/p/roameo。紹介資料の書誌（資料表記）: - [C33] Product Hunt, Roameo, 公開から約7か月. https://www.producthunt.com/p/roameo
- **要約**: グループの賛否スワイプから経路を最適化した行程を作る（効果の根拠は資料で未確認）。
- **本研究との関係**: 選好反応からの計画は共通し、本研究は地域の日帰り体験と個人の価値を主に扱う。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-23　Navan（Ava／Navan Edge）

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Navan（Ava／Navan Edge）。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.altexsoft.com/travel-industry-news/navan-launches-ai-travel-agent-with-in-chat-bookings/。紹介資料の書誌（資料表記）: - [D4] AltexSoft, "Navan Launches AI Travel Agent with In-Chat Bookings", 2026-03-05 更新. https://www.altexsoft.com/travel-industry-news/navan-launches-ai-travel-agent-with-in-chat-bookings/
- **要約**: 部屋・座席・会員番号等を保存して出張予約に適用すると説明する。
- **本研究との関係**: 嗜好を反映する旅行支援は共通し、本研究は出張ではなく自然公園の体験価値を扱う。
- **出典**: `docs/15_global_travel_ai_services.md`「2. サービス一覧表」

### 7-24　Google 検索 AI Mode Canvas

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Google 検索 AI Mode Canvas。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://blog.google/products/search/agentic-plans-booking-travel-canvas-ai-mode/。紹介資料の書誌（資料表記）: 1. Google, "New ways to plan travel with AI in Search"（AI Mode Canvas）, 2025-11-17. https://blog.google/products/search/agentic-plans-booking-travel-canvas-ai-mode/
- **要約**: 自由文から日ごとの行程をサイドパネルと地図に示し、会話で修正する。
- **本研究との関係**: 対話と地図による計画は共通し、本研究は鳥海の地域知識と価値のミスマッチを対象にする。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-25　Google マップ Ask Maps

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Google マップ Ask Maps。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://blog.google/products-and-platforms/products/maps/ask-maps-immersive-navigation/。紹介資料の書誌（資料表記）: 3. Google, "Ask Maps and Immersive Navigation: New AI features in Google Maps", 2026-03-12. https://blog.google/products-and-platforms/products/maps/ask-maps-immersive-navigation/
- **要約**: 自由文の質問に場所・経路・到着予想時刻・口コミ等を地図で返す。
- **本研究との関係**: 場所検索と経路表示は共通し、本研究は1日の体験価値と季節・規則を含む計画を扱う。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-26　Gemini アプリ

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Gemini アプリ。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://blog.google/products-and-platforms/products/gemini/how-gemini-plans-trips/。紹介資料の書誌（資料表記）: 4. Google, "How Gemini plans custom trips with detailed itineraries", 2026-08-06. https://blog.google/products-and-platforms/products/gemini/how-gemini-plans-trips/
- **要約**: 地区ごとの行程を会話で調整し、写真を含むレイアウトや個人の情報の利用を説明する。
- **本研究との関係**: 汎用対話で旅行計画を作る点は近く、本研究は鳥海の知識と計画コードを明示的に組み合わせる。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-27　ChatGPT の Expedia／Booking.com アプリ

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: ChatGPT の Expedia／Booking.com アプリ。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://skift.com/2025/10/06/expedia-booking-chatgpt-apps-openai/。紹介資料の書誌（資料表記）: 9. Skift, "ChatGPT Travel Apps Are Now a Thing – Starting with Booking.com and Expedia", 2025-10-06. https://skift.com/2025/10/06/expedia-booking-chatgpt-apps-openai/
- **要約**: 会話内で価格・写真・空室等の候補を示し、予約は各社サイトで行う。
- **本研究との関係**: 対話内の旅行候補提示は共通し、本研究のログインなし汎用 ChatGPT 比較とは別機能である。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-28　Expedia Romie

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Expedia Romie。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://bgr.com/tech/expedias-romie-wants-to-be-your-ai-travel-agent/。紹介資料の書誌（資料表記）: 12. BGR, "Expedia's Romie wants to be your AI travel agent", 2024-05-14. https://bgr.com/tech/expedias-romie-wants-to-be-your-ai-travel-agent/
- **要約**: グループ会話・メールから好みを拾い、天候に応じた代替を提案すると発表したアルファ版（実際の挙動未確認）。
- **本研究との関係**: 会話から条件を得る点は共通し、本研究は明示的な価値の確認と地域の成立判定を用いる。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-29　Booking.com AI Trip Planner

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Booking.com AI Trip Planner。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://news.booking.com/how-bookingcoms-ai-trip-planner-can-inspire-travelers-to-plan-that-last-minute-summer-vacation/。紹介資料の書誌（資料表記）: 13. Booking.com, "How Booking.com's AI Trip Planner Can Inspire Travelers…", 2023-08-25. https://news.booking.com/how-bookingcoms-ai-trip-planner-can-inspire-travelers-to-plan-that-last-minute-summer-vacation/
- **要約**: 自由文で行き先・宿・行程の相談をし、会話で調整する。
- **本研究との関係**: 旅行対話は共通し、本研究は宿予約より自然公園の日帰り体験を対象にする。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-30　Tripadvisor AI 旅程

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Tripadvisor AI 旅程。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://tripadvisor.mediaroom.com/Tripadvisor-launches-AI-powered-travel-planning-product。紹介資料の書誌（資料表記）: 14. Tripadvisor, "Tripadvisor launches AI-powered travel planning product", 2023-07-19. https://tripadvisor.mediaroom.com/Tripadvisor-launches-AI-powered-travel-planning-product
- **要約**: 行き先・日付・同行者・活動の4項目から日ごとの行程を作り、保存・編集・共有できる。
- **本研究との関係**: 条件付き旅程生成は共通し、本研究は価値の聞き取りと地域規則の検証を組み合わせる。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-31　Mindtrip

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Mindtrip。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://mindtrip.ai/。紹介資料の書誌（資料表記）: 15. Mindtrip 公式トップ, 日付なし. https://mindtrip.ai/
- **要約**: 自由文と好みの初期質問からテーマ付き行程・地図・リンクを示し、会話や日単位で変更する。
- **本研究との関係**: テーマと対話修正は近く、本研究は地域の確かな知識とコードによる成立判定を評価する。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-32　Wanderlog

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Wanderlog。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://wanderlog.com/plan-a-trip。紹介資料の書誌（資料表記）: 21. Wanderlog, "Plan a trip", 日付なし. https://wanderlog.com/plan-a-trip
- **要約**: 手作業の行程表と地図を中心に、区間所要時間や順序最適化と AI 相談を提供する。
- **本研究との関係**: 計画構造と移動時間の表示は共通し、本研究は地域体験の選択を価値の対話と結び付ける。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-33　Airbnb

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Airbnb。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.analyticsinsight.net/news/airbnb-adds-ai-search-travel-sharing-features-for-easier-planning。紹介資料の書誌（資料表記）: 22. Analytics Insight, "Airbnb Adds AI Search, Travel-Sharing Features for Easier Planning", 2026-10-01. https://www.analyticsinsight.net/news/airbnb-adds-ai-search-travel-sharing-features-for-easier-planning
- **要約**: 自由文・音声の物件検索や比較を扱い、行程生成は資料では確認できなかった。
- **本研究との関係**: 嗜好に合う旅行候補の提示は関係するが、本研究は宿や自社在庫以外の地域体験も組み合わせる。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-34　NAVITIME Travel

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: NAVITIME Travel。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.travelvoice.jp/20260916-160522。紹介資料の書誌（資料表記）: 29. トラベルボイス, NAVITIME Travel「AI会話インポート」, 2026-09-16. https://www.travelvoice.jp/20260916-160522
- **要約**: 選択式・チャット・他 AI の会話取込から旅程を作り、地点照合と時刻表等の経路技術を用いる。
- **本研究との関係**: LLM の言語処理と経路計算を分ける点は近く、本研究は自然公園の体験価値と安全・季節を扱う。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-35　Japan Travel by NAVITIME

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Japan Travel by NAVITIME。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.travelvoice.jp/20240926-156387。紹介資料の書誌（資料表記）: 25. トラベルボイス, Japan Travel by NAVITIME 生成AIプラン提案, 2024-09-26. https://www.travelvoice.jp/20240926-156387
- **要約**: 対話で出発地・目的地・滞在日数を得て、移動を考慮した日ごとの計画を提示する。
- **本研究との関係**: 対話から計画を作る点は共通し、本研究は地域内の日帰り体験と過ごし方に絞る。
- **出典**: `docs/13_travel_service_survey.md`「2.1 一覧表／2.2 要点（海外）／2.3 要点（日本）」

### 7-36　一休 AIコンシェルジュ

- **書誌**: 著者・運営主体: 一休。題・サービス名: 一休 AIコンシェルジュ。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://qiita.com/Hirata-Masato/items/bc0105dabfa5048475bd。紹介資料の書誌（資料表記）: 8. Qiita（一休社員）, 一休 AIコンシェルジュの開発記事, 2025-12-16. https://qiita.com/Hirata-Masato/items/bc0105dabfa5048475bd ［報（技術記事）］
- **要約**: 個人向け質問例と自由文で宿を提案し、開発記事は自由文入力率の低さと応答時間の課題を報告する。
- **本研究との関係**: 入力負担と対話推薦は共通し、本研究は宿泊より自然公園の1日の過ごし方を扱う。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.1 旅行会社・OTA」

### 7-37　Rakuten AI（楽天トラベル）

- **書誌**: 著者・運営主体: 楽天トラベル。題・サービス名: Rakuten AI（楽天トラベル）。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.travelvoice.jp/20260501-159736。紹介資料の書誌（資料表記）: 13. トラベルボイス, 楽天トラベル「Rakuten AI」予約機能, 2026-05-01. https://www.travelvoice.jp/20260501-159736 ［主］
- **要約**: 自由文から最大30軒の宿を一覧・地図で提示し、予約機能を提供する。
- **本研究との関係**: 自由文の条件取得は共通し、本研究は日帰りの地域体験を扱う。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.1 旅行会社・OTA」

### 7-38　じゃらんnet 対話型 UI

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: じゃらんnet 対話型 UI。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.ai-souken.com/case/366。紹介資料の書誌（資料表記）: 16. AI総研, じゃらんnet の生成AI活用事例, 2024-12-17. https://www.ai-souken.com/case/366 ［主（二次）］
- **要約**: 移動手段や目的を質問して行き先を提案する試験実装（成果数値は二次記事の主張）。
- **本研究との関係**: 目的を聞く対話は共通し、本研究は地域内の日帰りプランと価値を扱う。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.1 旅行会社・OTA」

### 7-39　るるぶ＋AIチャット

- **書誌**: 著者・運営主体: JTBパブリッシング。題・サービス名: るるぶ＋AIチャット。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://jtbpublishing.co.jp/attachment/082a1918-24c3-4d04-8336-1cd8e1e3fae5/250207_るるぶ＋AIチャットリリース文案.pdf。紹介資料の書誌（資料表記）: 17. JTBパブリッシング, るるぶ＋AIチャット 報道発表, 2025-02-07. https://jtbpublishing.co.jp/attachment/082a1918-24c3-4d04-8336-1cd8e1e3fae5/250207_るるぶ＋AIチャットリリース文案.pdf ［主］
- **要約**: LINE の曖昧な相談と過去の会話から案内し、るるぶの情報を使うと説明する。
- **本研究との関係**: 確かな観光データと対話は共通し、本研究は自然公園の成立判定と価値軸を組み合わせる。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.1 旅行会社・OTA」

### 7-40　HIS AIアバター

- **書誌**: 著者・運営主体: HIS。題・サービス名: HIS AIアバター。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.travelvoice.jp/20260827-160406。紹介資料の書誌（資料表記）: 20. トラベルボイス, HIS AIアバター, 2026-08-27. https://www.travelvoice.jp/20260827-160406 ［主］
- **要約**: 韓国旅行を店頭スタッフに相談するように案内し、社員の経験知を使うと説明する。
- **本研究との関係**: 旅行の経験知を使う点は関係するが、本研究は鳥海の知識と計画コードを使う。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.1 旅行会社・OTA」

### 7-41　LINEヤフー おでかけAIアシスタント

- **書誌**: 著者・運営主体: LINEヤフー。題・サービス名: LINEヤフー おでかけAIアシスタント。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.lycorp.co.jp/ja/news/release/019565/。紹介資料の書誌（資料表記）: 29. LINEヤフー, おでかけAIアシスタント, 2025-09-11. https://www.lycorp.co.jp/ja/news/release/019565/ ［主］
- **要約**: 自由文と質問・写真・移動時間等を使ってコースを提示し、会話で調整する。
- **本研究との関係**: 対話と交通情報による計画は共通し、本研究は地域知識と過ごし方のずれを評価する。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.2 地図・交通・メディア・鉄道・航空」

### 7-42　ジョルダン AIコンシェルジュ

- **書誌**: 著者・運営主体: ジョルダン。題・サービス名: ジョルダン AIコンシェルジュ。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://about.jorudan.co.jp/company/data/pdf_pr/20250306_AIconcierge.pdf。紹介資料の書誌（資料表記）: 27. ジョルダン, 西新宿モード AIコンシェルジュ, 2025-03-06. https://about.jorudan.co.jp/company/data/pdf_pr/20250306_AIconcierge.pdf ［主］
- **要約**: 属性を対話で得て、車いす・ベビーカーなら段差を避ける経路を優先する。
- **本研究との関係**: 同行者の条件を計画に反映する点は共通し、本研究は体験価値と自然公園の規則も扱う。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.2 地図・交通・メディア・鉄道・航空」

### 7-43　ことりっぷAI

- **書誌**: 著者・運営主体: 昭文社。題・サービス名: ことりっぷAI。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.mapple.co.jp/wp/wp-content/uploads/2025/04/f04d5fa1686fc771aebe7124a8d4bace.pdf。紹介資料の書誌（資料表記）: 31. 昭文社, ことりっぷAI, 2025-04-18. https://www.mapple.co.jp/wp/wp-content/uploads/2025/04/f04d5fa1686fc771aebe7124a8d4bace.pdf ［主］
- **要約**: 閲覧写真から好みを推定し、写真を推薦する（旅程生成ではない）。
- **本研究との関係**: 反応からの嗜好把握は共通し、本研究は本人の確認を通じて1日の計画へ反映する。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.2 地図・交通・メディア・鉄道・航空」

### 7-44　JR EAST Travel Concierge

- **書誌**: 著者・運営主体: JR東日本。題・サービス名: JR EAST Travel Concierge。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://dxmagazine.jp/news/2535ko10/。紹介資料の書誌（資料表記）: 34. DXマガジン, JR EAST Travel Concierge 第2弾, 2025-08-31. https://dxmagazine.jp/news/2535ko10/ ［主］
- **要約**: 対話でスポットを絞り込み旅程を作り、第2弾は短時間プラン等を扱う実証。
- **本研究との関係**: 地域の体験を対話で計画する点は近く、本研究は鳥海の日帰りと価値のミスマッチを測る。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.2 地図・交通・メディア・鉄道・航空」

### 7-45　AVA Travel

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: AVA Travel。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://apps.apple.com/jp/app/id6470335943。紹介資料の書誌（資料表記）: 38. App Store, AVA Travel, 閲覧 2026-10-11. https://apps.apple.com/jp/app/id6470335943 ［声］
- **要約**: スワイプ等で好みを得る旅行計画アプリで、資料は犬連れ・一人旅の条件に合わない提案のレビューを紹介する。
- **本研究との関係**: 嗜好と条件の適合は共通の課題だが、本研究は地域知識とコード検証を用いる。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.2 地図・交通・メディア・鉄道・航空」

### 7-46　My広島観光プラン+AI

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: My広島観光プラン+AI。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://kanko-dx.go.jp/wp-content/uploads/2025/10/kankodx_jirei_Hiroshima_2026.pdf。紹介資料の書誌（資料表記）: 43. 観光庁 R7 成果報告書「My広島観光プラン+AI」, 2026-03-09. https://kanko-dx.go.jp/wp-content/uploads/2025/10/kankodx_jirei_Hiroshima_2026.pdf ［報］
- **要約**: 候補選定をルールに変え、生成 AI は意図解釈・文章化を担う実証で、反応とファネルも記録する。
- **本研究との関係**: 地域 DB・規則と LLM を分担する点は近く、本研究は自然公園の過ごし方の主観ミスマッチを主に測る。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.3 自治体・DMO・観光庁の実証」

### 7-47　やつしろ観光DX実証事業

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: やつしろ観光DX実証事業。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://kanko-dx.go.jp/wp-content/uploads/2025/10/kankodx_jirei_Yatsushiro_2026.pdf。紹介資料の書誌（資料表記）: 44. 同「やつしろ観光DX実証事業」, 2026-02-02. https://kanko-dx.go.jp/wp-content/uploads/2025/10/kankodx_jirei_Yatsushiro_2026.pdf ［報］
- **要約**: 属性・好みを選び地域の行程を作る実証で、遠すぎる地点や元データの不足が課題として報告される。
- **本研究との関係**: 地域のデータ品質と移動の成立は共通し、本研究は価値の対話と自然公園の安全規則も扱う。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.3 自治体・DMO・観光庁の実証」

### 7-48　門司港・関門海峡の観光案内実証

- **書誌**: 著者・運営主体: 関門海峡港湾観光連絡協議会。題・サービス名: 門司港・関門海峡の観光案内実証。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://kanko-dx.go.jp/wp-content/uploads/2025/10/kankodx_jirei_Kanmon_2026.pdf。紹介資料の書誌（資料表記）: 45. 同「関門海峡港湾観光連絡協議会」, 2026-01-16. https://kanko-dx.go.jp/wp-content/uploads/2025/10/kankodx_jirei_Kanmon_2026.pdf ［報］
- **要約**: RAG の参照元を限定し、交通意図では NAVITIME API に切り替え、根拠を表示する。
- **本研究との関係**: 地域知識と経路 API の分担は近く、本研究は1日の体験価値のずれも評価する。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.3 自治体・DMO・観光庁の実証」

### 7-49　志賀高原 おこみんAI

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: 志賀高原 おこみんAI。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://kanko-dx.go.jp/wp-content/uploads/2026/03/kankodx_jirei_Shigakogen_2026.pdf。紹介資料の書誌（資料表記）: 48. 同「志賀高原」, 2026-03-02. https://kanko-dx.go.jp/wp-content/uploads/2026/03/kankodx_jirei_Shigakogen_2026.pdf ［報］
- **要約**: 観光協会の蓄積 FAQ が回答品質を左右すると報告される地域案内。
- **本研究との関係**: 自然地域の知識の質は共通し、本研究は知識案内と日帰り計画コードを組み合わせる。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.3 自治体・DMO・観光庁の実証」

### 7-50　青森 オールインクルーシブAI観光コンシェルジュ

- **書誌**: 著者・運営主体: 青森県。題・サービス名: 青森 オールインクルーシブAI観光コンシェルジュ。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.pref.aomori.lg.jp/soshiki/kanko/kanko/ai_kanko_concierge.html。紹介資料の書誌（資料表記）: 72. 青森県, オールインクルーシブAI観光コンシェルジュ 企画提案募集, 2026-04-30 更新. https://www.pref.aomori.lg.jp/soshiki/kanko/kanko/ai_kanko_concierge.html ［報］
- **要約**: 興味関心に応じた提案を県観光サイトへ実装する構築公募で、KPI は目標値である。
- **本研究との関係**: 地域に特化した提案は共通し、本研究は実装の利用者比較を行い公募の目標値を成果と扱わない。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.4 東北・自然公園」

### 7-51　TOHOKU MaaS

- **書誌**: 著者・運営主体: JR東日本。題・サービス名: TOHOKU MaaS。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.tohokukanko.jp/lsc/upfile/info/0000/0296/296_101_file.pdf。紹介資料の書誌（資料表記）: 79. 東北DC推進協議会・JR東日本, 東北DC 実績, 2022-01-26. https://www.tohokukanko.jp/lsc/upfile/info/0000/0296/296_101_file.pdf ［報］
- **要約**: モデルコースの編集で移動時間を再計算し、チケットやオンデマンド交通を扱う。
- **本研究との関係**: 東北の移動と計画は関係するが、資料の対象地域に鳥海・象潟は記載されず、本研究は鳥海の体験価値を扱う。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.4 東北・自然公園」

### 7-52　VISIT YAMAGATA AI女将

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: VISIT YAMAGATA AI女将。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://aismiley.co.jp/ai_news/recommend-plan-yamagata/。紹介資料の書誌（資料表記）: 86. AISmiley, VISIT YAMAGATA AI女将, 2024-04-10 更新. https://aismiley.co.jp/ai_news/recommend-plan-yamagata/ ［主］
- **要約**: 目的・関心・重視点・同行者・来訪歴等を聞く会話案内（成果未記載）。
- **本研究との関係**: 地域の価値・条件を聞く点は近く、本研究は日帰り計画の成立とミスマッチを実参加者で評価する。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.4 東北・自然公園」

### 7-53　AI秋田犬 mofuu

- **書誌**: 著者・運営主体: 秋田犬ツーリズム。題・サービス名: AI秋田犬 mofuu。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://newswitch.jp/p/15659。紹介資料の書誌（資料表記）: 83. ニュースイッチ, 秋田犬ツーリズム AI秋田犬 mofuu, 2018-12-14. https://newswitch.jp/p/15659 ［主］
- **要約**: 滞在日数・人数等を聞き、英語でプランを生成すると紹介される（成果未記載）。
- **本研究との関係**: 秋田の対話観光支援は近く、本研究は鳥海の体験・規則・安全の知識と計画コードを用いる。
- **出典**: `docs/16_japan_travel_ai_services.md`「2.4 東北・自然公園」

### 7-54　NPS App

- **書誌**: 著者・運営主体: NPS。題・サービス名: NPS App。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.nps.gov/subjects/digital/nps-apps.htm。紹介資料の書誌（資料表記）: - R9. NPS「NPS App」更新 2026-05-14. https://www.nps.gov/subjects/digital/nps-apps.htm
- **要約**: 米国の公園情報・地図・現地案内等を提供する公式アプリ。
- **本研究との関係**: 公園の公式情報を使う点は共通し、本研究は対話で価値に沿った日帰り体験を組む。
- **出典**: `docs/20_nature_park_and_hiking_apps.md`「2.3 米国国立公園局（NPS）」

### 7-55　Parks Canada App

- **書誌**: 著者・運営主体: Parks Canada。題・サービス名: Parks Canada App。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://parks.canada.ca/voyage-travel/app。紹介資料の書誌（資料表記）: - R12. Parks Canada「Parks Canada App」更新 2026-09-23. https://parks.canada.ca/voyage-travel/app
- **要約**: 公園の訪問情報を提供する公式アプリ。
- **本研究との関係**: 公園の情報提供は共通し、本研究は地域体験計画と価値の対話を扱う。
- **出典**: `docs/20_nature_park_and_hiking_apps.md`「2.4 Parks Canada」

### 7-56　Plan My Walk

- **書誌**: 著者・運営主体: NZ Mountain Safety Council。題・サービス名: Plan My Walk。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.mountainsafety.org.nz/plan-my-walk。紹介資料の書誌（資料表記）: - R13. NZ Mountain Safety Council「Plan My Walk」アプリ更新 2025-12、ページ編集 2026-10. https://www.mountainsafety.org.nz/plan-my-walk
- **要約**: 難易度・時間等で絞り込み、公式の閉鎖・警報・天気・装備リストと計画共有を集める（AI 記載なし）。
- **本研究との関係**: 安全情報を計画画面にまとめる点は近く、本研究は体験価値の聞き取りと日帰り計画コードを加える。
- **出典**: `docs/20_nature_park_and_hiking_apps.md`「2.5 ニュージーランド（DOC と山岳安全協議会）」

### 7-57　YAMAP

- **書誌**: 著者・運営主体: ヤマップ。題・サービス名: YAMAP。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://prtimes.jp/main/html/rd/p/000000272.000011352.html。紹介資料の書誌（資料表記）: - S16. ヤマップ（PR TIMES）「クマ目撃アラート」提供開始, 2026-08-06. https://prtimes.jp/main/html/rd/p/000000272.000011352.html
- **要約**: 登山計画・位置共有・フィールドメモ等に加え、補遺は AI が投稿からクマ本体の目撃を選ぶアラートを紹介する。
- **本研究との関係**: 地域の安全情報と計画は共通し、本研究は登山中の通知より計画時の体験価値の一致を扱う。
- **出典**: `docs/20b_nature_park_supplement.md`「2.2 登山・アウトドアアプリの AI」

### 7-58　ヤマレコ

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: ヤマレコ。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.yamareco.com/guide/faq/pace/ ／ https://www.yamareco.com/guide/faq/recalculation/。紹介資料の書誌（資料表記）: - R23. ヤマレコ FAQ「歩くペースが表示されません」https://www.yamareco.com/guide/faq/pace/ 、「コースタイムが正しく表示されません」https://www.yamareco.com/guide/faq/recalculation/
- **要約**: らくルートや山行記録から計画を作り、コースタイム・歩行ペースを扱う。
- **本研究との関係**: 行程と体力の整合は共通し、本研究は登山以外を含む地域体験と価値の対話を扱う。
- **出典**: `docs/20_nature_park_and_hiking_apps.md`「3.1 機能の比較（2026-10-11 時点、ストアの説明文とヘルプで確認）」

### 7-59　AllTrails（Peak を含む）

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: AllTrails（Peak を含む）。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://globetrender.com/2026/01/26/alltrails-james-graham-algorithmic-outdoors/。紹介資料の書誌（資料表記）: - S9. Robbie Hodges「AllTrails' CTO James Graham on the algorithmic outdoors」Globetrender, 2026-01-26. https://globetrender.com/2026/01/26/alltrails-james-graham-algorithmic-outdoors/
- **要約**: 既存の登山道網に基づくカスタムルートと条件予報等を提供し、CTO は生成 AI で新しい道やナビを作らないと説明する（報道インタビュー）。
- **本研究との関係**: 確認済みデータを利用する点は近く、本研究は地域の多様な日帰り体験を対話で計画する。
- **出典**: `docs/20b_nature_park_supplement.md`「2.2 登山・アウトドアアプリの AI」

### 7-60　komoot

- **書誌**: 著者・運営主体: komoot。題・サービス名: komoot。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://newsroom.komoot.com/261872-komoot-makes-outdoor-adventures-accessible-with-ai-powered-route-discovery-on-chatgpt/。紹介資料の書誌（資料表記）: - S14. komoot「komoot makes outdoor adventures accessible with AI-powered route discovery on ChatGPT」2026-02-10（ページ表示 2026-02-18）. https://newsroom.komoot.com/261872-komoot-makes-outdoor-adventures-accessible-with-ai-powered-route-discovery-on-chatgpt/
- **要約**: ChatGPT 連携で既存ルート・見どころを距離・地域・時間・種目で探すと公式発表する。
- **本研究との関係**: 対話で既存の地域候補を探す点は共通し、本研究は規則・安全と体験価値を計画コードで結び付ける。
- **出典**: `docs/20b_nature_park_supplement.md`「2.2 登山・アウトドアアプリの AI」

### 7-61　Gaia GPS

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Gaia GPS。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://apps.apple.com/us/app/gaia-gps-hiking-trail-maps/id1201979492。紹介資料の書誌（資料表記）: - R25. Gaia GPS（App Store、バージョン 2026.6・2026-09-14）. https://apps.apple.com/us/app/gaia-gps-hiking-trail-maps/id1201979492
- **要約**: 経路作成や天気・雪崩危険地域・積雪レイヤーを扱う（説明・レビューでの確認）。
- **本研究との関係**: 地図と安全情報は関係するが、本研究は地図ナビより価値に合う日帰り計画を対象とする。
- **出典**: `docs/20_nature_park_and_hiking_apps.md`「3.1 機能の比較（2026-10-11 時点、ストアの説明文とヘルプで確認）」

### 7-62　Strava AI ルート

- **書誌**: 著者・運営主体: （資料に記載なし）。題・サービス名: Strava AI ルート。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし；下記は紹介資料の年・日付）。ID／URL: https://www.bike-magazin.de/en/training/fitness/news-from-strava-takeover-of-training-app-and-new-features/。紹介資料の書誌（資料表記）: - S13. Sandra Schuberth「News from Strava: Takeover of training app and new features」BIKE magazin, 2025-05-24. https://www.bike-magazin.de/en/training/fitness/news-from-strava-takeover-of-training-app-and-new-features/
- **要約**: AI とヒートマップによるルートを提供し、試用記事は市街地へ偏った例を紹介する。
- **本研究との関係**: 行動データの偏りは関係するが、本研究は人気より本人の過ごし方と地域条件を優先する。
- **出典**: `docs/20b_nature_park_supplement.md`「2.2 登山・アウトドアアプリの AI」

### 7-63　クマダス

- **書誌**: 著者・運営主体: 秋田県。題・サービス名: ツキノワグマ等情報マップシステム「クマダス」。会議／雑誌: （資料に記載なし；サービス）。年: （資料に記載なし）。ID／URL: https://kumadas.net/。
- **要約**: 秋田県のクマ出没情報を日付・市町村・種類・半径等で絞り込める地図（API 等の可否は資料で未確認）。
- **本研究との関係**: 地域安全情報の参照先として関係するが、本研究は日帰り計画と体験価値の対話を提供する。
- **出典**: `docs/18_presentation_and_maps.md`「2.4 入れなかった候補・注意事項の見せ方」

## 論文で特に引くべき 10 件

以下は研究設定に対する引用優先度の判断。書誌不詳の枠組みや未検証の尺度変更を、確認済みの主要文献として優先しない。

| 順位 | 項目 | 理由 |
| ---: | --- | --- |
| 1 | 1-01 | LLM 単独の旅行計画における制約違反と、計画単位の実行可能性評価を導入する基準になる。 |
| 2 | 2-01 | 言語解釈と探索・検証の分担を直接支える。ソルバーを使う先行法との差も説明できる。 |
| 3 | 1-08 | 国立公園という近い対象で、制約充足と嗜好最適化の隔たりを扱い、本研究のミスマッチ問題に最も近い。ただし題の版差・本文は要確認。 |
| 4 | 2-16 | LLM 以前からある対話的な日帰り観光計画との比較に必要。本文確認後に、LLM・地域知識・価値軸の追加点を述べる。 |
| 5 | 3-03 | 質問の選択・少数質問・初期値の効果を位置付ける。ただし最適質問数を自然公園へ直接一般化しない。 |
| 6 | 3-48 | 情報価値に基づく質問選択の方法的背景。計画が変わる質問を選ぶ設計との共通点と近似の違いを述べられる。 |
| 7 | 3-41 | 会話で嗜好を保持する課題と、外部の明示的状態を使う根拠を説明する。 |
| 8 | 4-04 | 固有名詞を含む地域知識検索の難しさを位置付け、汎用モデルの知識だけに依存しない理由になる。 |
| 9 | 6-06 | 推薦品質・説明・信頼・満足を評価する枠組みの中心。ただし資料は書誌のみなので、採用項目は原典で確認する。 |
| 10 | 5-22 | 同じ鳥海での研究室内の直接の先行研究。対話での提案の課題を引き継ぐことを明確にできる（公開状況は要確認）。 |

## 資料に書誌が足りず、論文に載せる前に原典で確かめるべきもの

この節は追加調査の宿題であり、欠落を推測で埋めた参考文献ではない。本文未確認・二次引用という根拠の弱さは、書誌欠落と別に各項目の要約にも残した。

### 題・著者・掲載先を特に特定する必要があるもの

| 対象 | 不足・資料間の差 |
| --- | --- |
| 4E・DoVE・MTE | 設計書には枠組みと次元への言及があるが、原典の著者・正式題・掲載先・年・ID／URLがない。未指定の体験サーベイの書誌を転記して補わない。 |
| TORE／Ham | Ham という姓と枠組みへの言及のみ。原典の正式題・著者表記・年・掲載先・ID／URLを特定する。 |
| Voutsa ら 2025／Törnberg 2024 | 姓と年しかなく、どの研究を指すか確定できない。タグ付け手順・一致評価の根拠となる原文を特定する。 |
| COMPASS | 14編と19編で同一 arXiv:2510.07043 の題が異なる。引用する版・正式題・全著者・会場、要旨以外の結果を確認する。 |
| ChinaTravel | 14編の著者未確認を19b編の Shao, J. et al. まで補足できるが、全著者・引用版を確かめる。版による数値の違いもある。 |
| GATE | 17編は2023年 arXiv・掲載先未確認、15編は ICLR 2025 と記載。同一 ID の正式会議版を確認する。 |
| TravelEval | 14編の公開月表記は2026-05、arXiv ID は2606.01046。投稿月を ID から推測で修正しない。会議版と公開日を確認する。 |
| Dynamic Critiquing | 17編の ECCBR 2004 は「と思われるが未確認」。正式会場・出版年を確定する。 |
| Collaborative Filtering for Implicit Feedback Datasets | 17編が共著者・会場の確認に留保を付けている。著者順と正式掲載先を確認する。 |
| Asking Clarifying Questions: To Benefit or to Disturb Users in Web Search? | 17編の参考文献表では年・掲載先未確認。URL の文字列から年を補わない。 |
| REGEN | 19編は著者未確認。著者・正式掲載先を特定する。 |
| AlpsBench | SIGIR 2026 の検索結果への言及はあるが会場を確認できていないため、確定書誌にしない。 |
| SEA 予稿草稿（Takahashi ほか） | 全著者・正式会議名・出版状況・ページ・公開 URL／IDが不足。保存草稿と出版物を区別する。 |
| ResQue／CT-Planner4／利用者実験評価の章 | 書誌はあるが資料で本文を確認していない。尺度の項目、使う版、利用条件と本研究への変更範囲を原典で確認する。 |
| 19b編 §5 #29 の一括二次引用 | Cremonesi ら2014、Klimashevskaia ら2023、Hofschen・Massimo・Ricci（UMAP 2023）、Lee & Lee 2015、Ferwerda ら・Lesota ら2023 は原題・URL等が不足し、個別の確定書誌として分割できない。 |
| 20b編の Johnson 1985／DANGER! NO HIKING! | 前者は1993年の紹介記事経由、後者は検索要約のみ。元報告・著者・出版年・掲載先を特定する。 |

### 書誌の一部だけがある収録項目

以下の各IDは上の分類の項目を指す。`et al.`／「ほか」「ら」は資料の省略表記であり、全著者がそろった意味ではない。プレプリントしか掲載先のないものには、会議・雑誌を付け足さない。

| 項目 | 原典で補う書誌項目 |
| --- | --- |
| 1-01 | 資料で省略された著者情報 |
| 2-02 | 資料で省略された著者情報 |
| 2-03 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 2-04 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 2-05 | 資料で省略された著者情報 |
| 1-02 | 資料で省略された著者情報 |
| 1-03 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 1-04 | 資料で省略された著者情報 |
| 1-06 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 3-01 | 資料で省略された著者情報 |
| 1-07 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 1-08 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 1-09 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 1-10 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 6-01 | 資料で省略された著者情報 |
| 1-11 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 2-07 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報、掲載先・版・原典確認の留保 |
| 1-13 | 資料で省略された著者情報 |
| 2-09 | 資料で省略された著者情報 |
| 2-15 | 掲載先・版・原典確認の留保 |
| 3-05 | 資料で省略された著者情報 |
| 3-09 | 資料で省略された著者情報 |
| 3-10 | 書誌欄で「（資料に記載なし）」とした項目、掲載先・版・原典確認の留保 |
| 3-13 | 資料で省略された著者情報 |
| 3-15 | 書誌欄で「（資料に記載なし）」とした項目、掲載先・版・原典確認の留保 |
| 3-16 | 掲載先・版・原典確認の留保 |
| 3-20 | 掲載先・版・原典確認の留保 |
| 3-23 | 資料で省略された著者情報 |
| 3-35 | 資料で省略された著者情報 |
| 3-38 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-39 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-40 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 3-41 | 資料で省略された著者情報 |
| 3-42 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 3-43 | 資料で省略された著者情報 |
| 1-14 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 3-44 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-45 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 3-46 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-47 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 5-01 | 書誌欄で「（資料に記載なし）」とした項目 |
| 6-04 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-51 | 書誌欄で「（資料に記載なし）」とした項目、掲載先・版・原典確認の留保 |
| 3-52 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-03 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-59 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-62 | 書誌欄で「（資料に記載なし）」とした項目 |
| 6-09 | 資料で省略された著者情報 |
| 6-10 | 資料で省略された著者情報、掲載先・版・原典確認の留保 |
| 6-11 | 資料で省略された著者情報 |
| 4-12 | 書誌欄で「（資料に記載なし）」とした項目 |
| 4-13 | 書誌欄で「（資料に記載なし）」とした項目 |
| 4-14 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 4-15 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 4-16 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 4-17 | 書誌欄で「（資料に記載なし）」とした項目 |
| 4-18 | 書誌欄で「（資料に記載なし）」とした項目 |
| 6-20 | 書誌欄で「（資料に記載なし）」とした項目 |
| 4-19 | 書誌欄で「（資料に記載なし）」とした項目 |
| 4-20 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-13 | 資料で省略された著者情報 |
| 5-16 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-17 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-18 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-19 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-65 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-66 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 3-67 | 書誌欄で「（資料に記載なし）」とした項目 |
| 6-21 | 書誌欄で「（資料に記載なし）」とした項目 |
| 3-68 | 書誌欄で「（資料に記載なし）」とした項目 |
| 6-22 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-20 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-21 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 6-23 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 5-22 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 5-23 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-24 | 書誌欄で「（資料に記載なし）」とした項目 |
| 6-24 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-25 | 書誌欄で「（資料に記載なし）」とした項目 |
| 6-25 | 書誌欄で「（資料に記載なし）」とした項目、資料で省略された著者情報 |
| 6-26 | 書誌欄で「（資料に記載なし）」とした項目 |
| 5-26 | 書誌欄で「（資料に記載なし）」とした項目 |

### サービスを書誌として引用する際の確認

サービス名には論文の著者・会議・出版年が対応しないため、7の「年」は原則として未記載とし、紹介記事・公式発表の日付を別記した。論文ではサービス名だけでなく、実際に依拠する公式説明・報告書・紹介記事を引用する。特に次を確認する。

- ログインなし ChatGPT: 比較実施日の画面・利用条件・モデル表示・利用できる機能。記憶・外部アプリ連携・agent の報告とは分ける。
- 7の全項目: 書誌欄で未記載とした運営主体・紹介資料の正式題・著者・公開日。閲覧日や PDF 作成日を公開年にしない。
- AllTrails・komoot・YAMAP: 20編の「AI 未確認」を補遺20b編の確認範囲と区別し、機能・発表日・紹介記事の一次性を確かめる。
- Romie・Roam Around・Vacay・るるぶ・TOHOKU MaaS: アルファ版・統合・終了未確認・継続未確認を現行提供と読み替えない。
- My広島・門司港・八代等: 発表上の目標と実績、利用件数と訪問・予約行動、公式事業報告と利用者レビューを区別する。

### 引用時の制限

- DoVE・MTE の訪問後尺度を、予期形に書き換えた利用直後尺度の妥当性の証拠にしない。6次元の価値軸は本プロジェクトの設計上の対応付けである。
- 17編等の「最初は0〜2問」といった設計上の要約を、観光・自然公園で実証された最適質問数として引用しない。
- 異なるベンチマーク・モデル・条件の成功率を並べて方式の因果的優劣としない。
- 20b編の「先例が無い」「どこにも無い」といった総括は、指定資料の探索で確認できなかった範囲に限定する。
- 本研究の模擬評価・実装テストやプロジェクト内の仮説は、外部先行研究の成果とは数えない。
