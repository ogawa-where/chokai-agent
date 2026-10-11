# LLM による旅行計画の先行研究調査 — Stage 2（体験の提案と1日の行程）に向けて

- 作成日: 2026-10-11
- 目的: Stage 2（`docs/12_stage2_requirements.md`）で「来訪者の条件に合う体験を提案し、1日の行程を示す」機能を作るにあたり、先行研究の結論と手法を整理し、最小構成の設計案と評価指標を示す
- 前提: Qwen3.8-27B（vLLM、24GB GPU 1枚）、LangGraph の tool-calling ループ、体験76件・1地域。原則「成立可否の判定はコードで行い、LLM に委ねない」
- 調査方法: Web 検索で候補を探し、論文本文（arXiv HTML／PDF、J-STAGE、言語処理学会予稿）を開いて手法と数値を確認した。**本文で確かめられなかった点は「確認できなかった」と明記**している

---

## 1. 要約

1. **LLM 単独で計画させると制約違反が非常に多い。**TravelPlanner（ICML 2024）では GPT-4-Turbo の全制約充足率（Final Pass Rate）が 0.6%、必要な情報を全部渡しても 4.4%。2026年7月の TREK でも、最も強い GPT-5.6 で 46.2%、15モデルの中央値は 6.6%。
2. **対策として最も効果が大きいのは、LLM に「条件を形式化させるだけ」にして、探索と検証をコードに任せる分業である。**SMT ソルバーと組み合わせた Hao ら（NAACL 2025）は 4.4%→93.9%、MILP を使った TTG（EMNLP 2024 Demo）は「LLM が要求を正しく読めれば」実行可能性と最適性を保証する。LLM の案をコードが批評して作り直させる LLM-Modulo の伸びは 4.4%→20.6% にとどまる。
3. **残る失敗の主な原因は、LLM が条件を形式に写すときの誤りである**（ChinaTravel、ICLR 2026）。写し先の形式を小さく固定すれば、この誤りを減らせると考えられる（本調査の推論）。
4. **候補が少ない規模では、ソルバーは要らない。**Google の旅行計画（2025年6月）は、1日分の候補を全探索（動的計画法）している。本プロジェクトは「全探索か貪欲法＋コードによる全件検証」で十分である。
5. **多ターンで計画を直すと、LLM は先に満たしていた全体制約を壊す**（Flex-TravelPlanner）。修正のたびに、コードで最初から判定し直すべきである。

---

## 2. 調査結果

### 2.A ベンチマークと主要論文

#### A-1 TravelPlanner（ベンチマーク）

- **書誌**: Xie, Zhang, Chen, Zhu, Lou, Tian, Xiao, Su. *TravelPlanner: A Benchmark for Real-World Planning with Language Agents*. ICML 2024（Spotlight）。arXiv:2402.01622（2024-02, v4 2024-10）
- **設定**: 約400万件のレコードを持つサンドボックス、1,225件の計画要求。**常識制約8種**（サンドボックス内のデータだけを使う、情報の欠落がない、都市の巡回順が妥当、飲食店や観光地を重複させない、交通手段が矛盾しない、最低宿泊数を守る など）と、**ハード制約5種**（予算、部屋の規則、部屋の種類、料理、交通手段）
- **指標**: Delivery Rate（30ステップ以内に計画を出せたか）、制約ごとの Micro 通過率、計画単位の Macro 通過率、**Final Pass Rate（全制約を満たす計画の割合）**
- **数値**（テスト1,000件）

| 設定 | モデル | Delivery | 常識 Micro/Macro | ハード Micro/Macro | **Final** |
| --- | --- | --- | --- | --- | --- |
| 2段階（ツールで情報収集→計画） | GPT-4-Turbo | 93.1 | 63.3 / 2.0 | 10.5 / 5.5 | **0.6** |
| 2段階 | GPT-3.5-Turbo | 91.8 | 57.9 / 0 | 0.5 / 0.6 | 0 |
| 計画のみ（必要な情報を人が渡す） | GPT-4-Turbo | 100 | 80.6 / 15.2 | 44.3 / 23.1 | **4.4** |

- **失敗の内訳**（GPT-4-Turbo）: 不正なツール呼び出しが誤りの 37.3%、同じ行動の繰り返しが 6.0%。必要な情報を集めきらずに計画を書き、欠けた部分を捏造する。2022年のデータなのに日付を取り違える。往復に同じ便を使う。「費用を抑える」と推論しながら高い選択肢を選ぶ。ハード制約の数が増えるほど通過率が下がる。予算制約の通過率は、計画のみの設定でも 25〜37%
- **本プロジェクトへの含意**: 情報を全部渡しても、LLM が全制約を同時に守れる割合は1桁%台である。**「成立可否の判定を LLM に委ねない」という原則は、先行研究と一致する。**指標は Final Pass Rate（＝違反ゼロの計画の割合）と、制約ごとの Micro 通過率の2段で測るのが標準である

#### A-2 LLM＋形式的ソルバー（SMT）— Hao ら

- **書誌**: Hao, Chen, Zhang, Fan（MIT）. *Large Language Models Can Solve Real-World Planning Rigorously with Formal Verification Tools*. NAACL 2025 Main（Oral）, pp.3434–3483。arXiv:2404.11891（初版 2024-04 の題は "...Can Plan Your Travels Rigorously..."、v3 2025-01）
- **手法**: LLM は次の3段だけを担う。
  1. 自然文の要求を、制約を組み立てる手順に変換する
  2. 旅行 API と **Z3（SMT ソルバー）** を呼ぶ Python コードを生成する
  3. ソルバーの解を計画の文に戻す

  解がないときは、Z3 の unsat core（矛盾する制約の組）を LLM に渡し、理由の説明と条件の緩め方の提案をさせる（対話的な修復）
- **数値**（TravelPlanner、Final Pass Rate）

| 方式 | 検証180件 | テスト1,000件 |
| --- | --- | --- |
| 本手法（Claude 3 Opus） | 93.3 | **93.9** |
| 本手法（GPT-4） | 93.3 | 90.2 |
| 本手法（Mistral-Large） | 66.7 | 67.8 |
| 本手法＋JSON 中間表現（GPT-4） | 98.9 | **97.0** |
| 直接生成（GPT-4） | 4.4 | 4.4 |
| 直接生成（o1-preview） | 10.0 | — |
| 貪欲探索（TravelPlanner 論文のベースライン） | 0 | 0 |

- **解がない要求への対応**: UnsatChristmas（39件）で 78.6%（20回反復で 81.6%）、TravelPlanner を改変した12件で 85.0%（同 91.7%）を修復できた。ソルバーを外すと 25.2%、理由を渡さないと 63.7% に落ちる
- **限界**: プロンプトの作り込みに手間がかかる。1.3% のクエリがソルバーの30分上限を超えた。データベース内の情報が危険か誤りかは見分けられない
- **本プロジェクトへの含意**:
  - **「LLM は形式化、コードは探索と検証」で、制約の充足が1桁%から9割台に上がる**。最も強い根拠である
  - **JSON の中間表現を挟むと、さらに伸びる**（90.2→97.0）。本プロジェクトでは、ツール引数の JSON スキーマがこれにあたる
  - モデルの言語能力が弱いと、形式化で落ちる（Mistral-Large で 67.8%）。27B のローカルモデルでは、**LLM にコードを書かせず、固定スキーマの引数を埋めさせるだけ**にとどめるのが安全である
  - 「矛盾の理由を返して緩め方を提案する」流れは、12編 3.11 の「理由と代替を必ず添える」と同じ考え方である

#### A-3 LLM-Modulo（Kambhampati ら）

- **書誌（立場表明）**: Kambhampati ほか. *LLMs Can't Plan, But Can Help Planning in LLM-Modulo Frameworks*. ICML 2024（Position）。arXiv:2402.01817
  - 主張: 自己回帰型の LLM は、単独では計画も自己検証もできない。外部の検証器と双方向で組み合わせるべきだ
- **書誌（旅行計画での事例）**: Gundawar, Verma, Guan, Valmeekam, Bhambri, Kambhampati. *Robust Planning with LLM-Modulo Framework: Case Study in Travel Planning*. arXiv:2405.20625（2024-05、ワークショップ論文）
- **手法**: LLM が計画を生成し、JSON に整形する。**コードで書いた批評器**（形式、予算、部屋の種類、料理、交通手段、情報の完全性、重複など）が違反を指摘し、その指摘をつなげて次のプロンプトに戻す。最大10回まで繰り返す。批評器のコードは GPT-4-Turbo に書かせ、人が最小限だけ直した
- **数値**（検証180件、Final Pass Rate）: GPT-4-Turbo は直接生成 4.4% → LLM-Modulo 20.6%（4.6倍）。GPT-3.5-Turbo は 0% → 5.0%
- **本プロジェクトへの含意**: 「LLM が案を出し、コードが落とし、作り直させる」方式は改善するが、2割止まりである。**検証器を置くだけでは足りず、探索自体をコードに持たせる方が効く**（A-2 の 9割台と比べて）。ただし「最後は必ずコードで全件検証する」という部分は、どの構成でも採るべきである

#### A-4 ChinaTravel

- **書誌**: 南京大学 LAMDA グループ・Huawei Noah's Ark Lab（著者名は今回確認していない）. *ChinaTravel: An Open-Ended Travel Planning Benchmark with Compositional Constraint Validation for Language Agents*. ICLR 2026。arXiv:2412.13682（初版 2024-12、v4 2025-09）
- **設定**: 中国の10都市、観光地3,413件、飲食店4,655件、宿泊4,124件。1,154人から集めた実際の要求。DSL（ドメイン固有言語）で制約を書き、自動で検証する
- **手法**（NeSy Planning）: (1) LLM が要求を DSL の制約に翻訳する。構文チェッカーと Reflexion で最大5回直す。(2) 記号的な探索器が活動を1つずつ並べる。並べるたびに DSL で検証し、違反すれば戻ってやり直す。LLM は、探索の中で候補の観光地に優先順位をつけるだけを担う
- **数値**: 純粋な LLM は、環境制約の通過率がほぼ0（例外は DeepSeek で、Easy の約6%）。NeSy（DeepSeek-V3）の Final Pass Rate は Easy 52.6%、人手作成の検証セット 37.0%、人手作成のテストセット 23.3%。版によって数値が異なり、v1 の要旨は「NeSy 27.9% 対 純粋 LLM 2.6%」だった（v4 本文でも、要旨と序論の数値が一致していない）
- **誤りの分析**: 主な原因は**自然文から DSL への翻訳**である。正しい翻訳を与えると成績が大きく上がる。具体的には、構文の誤り、修正を重ねるうちに制約が落ちる（GPT-4o は1回の修正で、DeepSeek-V3 より約2個多く落とす）、意味的な観光地参照（「有名な寺」など）の解釈、見たことのない制約の組み合わせ
- **本プロジェクトへの含意**: 分業の弱点は「LLM が条件を写すところ」である。**写し先の項目を少なく、値を列挙型に絞る**（訪問日、子どもの有無、車の有無、関心のタグ など）。自由記述の制約は受け付けないのがよい。抽出した条件は**利用者に復唱して確かめる**と、翻訳の誤りを利用者が直せる

#### A-5 TTG（To the Globe）

- **書誌**: Ju ほか（Meta FAIR）. *To the Globe (TTG): Towards Language-Driven Guaranteed Travel Planning*. EMNLP 2024 System Demonstrations。arXiv:2410.16456（2024-10）
- **手法**: ファインチューニングした LLM が要求を記号形式に変換し、**MILP（混合整数線形計画）ソルバー**が最適な行程を計算する。学習データは合成で作った
- **数値**: 逆翻訳で見た自然文→記号の完全一致が約91%。最適費用に対する比は 0.979。応答は約5秒。航空の制約6個・宿泊の制約4個までなら、要求を正しく読める割合が 90% を超え、その場合は実行可能かつ最適であることが保証される
- **本プロジェクトへの含意**: 「LLM が読み違えなければ、保証はコード側で取れる」という同じ結論である。本プロジェクトの規模なら MILP は過剰である

#### A-6 ITINERA（ItiNera）

- **書誌**: Tang ほか. *ITINERA: Integrating Spatial Optimization with Large Language Models for Open-domain Urban Itinerary Planning*. EMNLP 2024 Industry Track。arXiv:2402.07204（v5 2025-01）
- **手法**: LLM（GPT-3.5）が要求を分解する（肯定と否定、必ず行く場所、種類）。埋め込み検索で候補を絞る。**空間最適化**（近接グラフでクラスタを作り、クラスタの順序を焼きなまし法の TSP、クラスタ内の順序を線形計画の TSP で決める）で順番を決め、最後に GPT-4 が行程の文章を書く。滞在時間と移動時間は将来課題とされている。営業時間や天気の扱いは、本文を読んだ範囲では確認できなかった
- **数値**（上海）: 要求の再現率 31.4%（GPT-4 直接生成は 18.0%）。最短経路に対する1か所あたりの余分な距離 86.0m（同 267.2m）。LLM 判定による要求との一致の勝率 72.0%。旅行会社経由で一部の利用者に提供し、利用者464人・専門家33人の評価で GPT-4 CoT より好まれた
- **本プロジェクトへの含意**: **LLM は「何を選ぶか」の解釈、コードは「どの順で回るか」**という分担で、都市スケールでも LLM 単独より大きく良くなる

#### A-7 Google「Optimizing LLM-based trip planning」

- **書誌**: Zhai, Awasthi. Google Research Blog, 2025-06-06。論文の公開は確認できなかった
- **手法**: Gemini が日ごとの案を出し、各活動に推奨の滞在時間と重要度を付ける。最新の営業時間と移動時間で案を照合し、並行して検索で差し替え候補も集める。
  1. **1日の中**: 小さい部分集合ごとに、最適なスケジュールを**全探索（動的計画法）**で求める。評価は「元の案との近さ」と「営業時間・移動時間のもとでの実行可能性」で、実行不能なら0点
  2. **日をまたいだ調整**: 重み付き集合パッキング（NP 完全）を厳密には解かず、日どうしで活動を入れ替える局所探索で近似する
- **数値**: 定量評価は載っていない（例を2件示すだけ）。Google 検索の「AI trip ideas」機能の裏側で使われている
- **本プロジェクトへの含意**: 商用の大規模サービスでも、**1日分は全探索で足りる**と判断している。LLM の案を「好みの手がかり」として残しつつ、実行可能性をコードで保証する設計である

#### A-8 TravelAgent

- **書誌**: Chen, Ge, Fu, Xiao, Chen（復旦大学ほか）. *TravelAgent: An AI Assistant for Personalized Travel Planning*. arXiv:2409.08069（2024-09、査読付きの会議名は確認できなかった）
- **手法**: ツール利用・推薦・計画・記憶の4モジュール。行程（Route Planner）は**アルゴリズムで組む**。1日の開始地点・開始時刻・終了時刻を決め、食事などの定型イベントを差し込んでから、残り時間と候補がある限り、帰着時刻の余裕、希望の時間帯との合致、残り時間の使い方の3つを足したスコアで、次の観光地を貪欲に選ぶ。距離は直線距離、移動時間は距離÷速度で出す
- **数値**: 20件の人手評価（10点満点）で、合理性 9.56（GPT-4＋エージェントは 8.16）、網羅性 8.87（同 6.25）、個人化 8.44（同 4.31）
- **本プロジェクトへの含意**: **貪欲法による行程組み立てでも、LLM 単独より合理性が上がる。**12編 4.5 の擬似コード（スコア順に詰め、バッファ係数をかける）は、この系統と同じである

#### A-9 TripTailor

- **書誌**: Shen, Wang, Lv, Zheng, Huang（復旦大学）. *TripTailor: A Real-World Benchmark for Personalized Travel Planning*. Findings of ACL 2025。arXiv:2508.01432（2025-08）
- **設定**: 中国の40都市、観光地5,622件など合計50万件超。実際の旅行記約4,000件を正解とする。モデルには検索済みの情報を渡し、計画の能力だけを測る
- **指標**: 実行可能性（サンドボックス外の捏造がない、情報が完全）と合理性（飲食・観光地の重複、食事の価格、滞在時間、予算）は**ルールで判定**する。個人化は LLM 判定と報酬モデルで「実際の旅程に勝つ割合」を測る
- **数値**（703件）: 実行可能性と合理性をすべて満たす割合は、**段階的な手作業ワークフロー（交通→好みで観光地を並べる→上位を選ぶ→行程の下書き→近くの飲食店と宿を足す。GPT-4o-mini）が 63.3%**、GPT-4o 21.5%、o1-mini 18.3%、DeepSeek-V3 14.4%。適切な価格の食事を選んだ割合は、ワークフロー 98.6% に対し GPT-4o 44.0%。連続する地点間の平均距離は、LLM が約17km、実際の旅程が7.3km。ReAct や Reflexion は直接生成より良くならなかった
- **本プロジェクトへの含意**: **決め打ちの段階的ワークフローが、最新の LLM を自由に動かすより3倍良い。**「シンプルな構成」は、先行研究でも有利と出ている。LLM は空間の感覚が弱く、遠い地点を同じ日に入れがちである。**同じエリアで完結させる規則（12編 4.5）は、コードで強制すべき**である

#### A-10 Flex-TravelPlanner（多ターンでの修正）

- **書誌**: Oh, Kim, Oh（KAIST）. *Flex-TravelPlanner: A Benchmark for Flexible Planning with Language Agents*. ICLR 2025 Workshop on Reasoning and Planning for LLMs。arXiv:2506.04649（2025-06）
- **設定**: TravelPlanner の検証セットから120件。制約を複数ターンに分けて与える。全体に効く制約（予算）と局所の制約（料理、部屋など）を分け、競合する好みも与える（134シナリオ）
- **数値**（GPT-4o、Llama 3.1 70B）:
  - 単一ターンの成績から、多ターンの成績は予測できない
  - 予算（全体制約）を後から与えると通過率が高い（GPT-4o 0.47→0.63、Llama 0.52→0.67）。先に満たしていた予算が、局所の制約を足すと壊れる例が、直る例より多い
  - 予算と競合する好みを足すと、**予算を破って好みを優先した割合が GPT-4o 59.0%、Llama 61.9%**
- **後続**: ATLAS（Choi ほか、Google、arXiv:2509.25586、2025-09）は、制約の管理と批評を分けた複数エージェント構成で、TravelPlanner を 23.3%→44.4% に上げた。ライブ検索と多ターンの設定では 84%（ReAct 59%）
- **本プロジェクトへの含意**: 利用者が「やっぱり子どもも一緒に」と言ったとき、LLM に前の計画を手直しさせると、先に満たしていた条件（入山時刻、予約締切など）を壊す。**修正のたびに、条件全体をコードで最初から判定し直し、計画も組み直す**

#### A-11 対話型・多ターン（聞き返し）

- **Ask-before-Plan**: Zhang, Deng, Ren, Ng, Chua. *Ask-before-Plan: Proactive Language Agents for Real-World Planning*. Findings of EMNLP 2024, pp.10836–10863。arXiv:2406.12639
  - 設定: TravelPlanner の指示から出発地・目的地・日付・日数・人数・予算を0〜3個抜く（情報不足）か、環境で満たせない値にする（過剰な指定）。
  - 結果: 聞き返しの要否判定の正解率は、専用の3エージェント構成（LLaMA-3-8B を学習）が 99.4%、GPT-3.5 の素朴な方式は 33.7〜65.7%。積極的に聞く方式は聞きすぎ、直接答える方式は聞かなすぎに偏った。聞き返しを外すと Delivery Rate が 98.8→93.3 に下がる。ただし最終通過率はどの方式でもほぼ0（1,000件中1件以下）
- **TravelBench**: Cheng ほか（中国人民大学、Alibaba AMAP、NUS ほか）. *Beyond Itinerary Planning: A Real-World Benchmark for Multi-Turn and Tool-Using Travel Tasks*. arXiv:2512.22673（v3 2026-04。ACL 2026 Long として ACL Anthology の準備用ページに載っている）
  - 設定: 実際の要求から、単一ターン500件、聞き返しが必要な500件、**解けない要求100件**。ツール10種の中に**天気予報ツール**がある。評価の観点に「足りない情報があるときだけ、価値の高い質問をし、利用者の負担を抑えたか」がある
  - 結果: 解けない要求を正しく断る力と、多ターンでの力は、モデルによって大きく食い違う（Kimi-K2 は解けない要求 94.0 だが多ターン約50。DeepSeek-V3.2 はその逆）
- **COMPASS**: Qin ほか（Apple ほか）. arXiv:2510.07043（2025-10、v2 2026-04）。米国の国立公園20か所。多くのモデルが制約は 70〜90% 満たすが、好みの最適化は 20〜60% にとどまる
- **聞き返しと満足度**: Zou, Aliannejadi, Kanoulas, Pera, Liu. *Users Meet Clarifying Questions*. ACM TOIS 41(1), 2023。検索の文脈での大規模な利用者実験で、質の高い聞き返しは成績も満足度も上げるが、**質の低い・中程度の聞き返しは害になり、聞かない方がよい場合がある**。旅行計画の文脈で「聞き返しの回数と満足度」を定量化した研究は、確認できなかった
- **本プロジェクトへの含意**: 必須の項目（訪問日）だけを聞き、それ以外は既定値で埋めて先に計画を出す（Stage 2 の S3 推奨）。この方針は「質の低い聞き返しは害」という知見と合う。**聞き返すかどうかも、コードで決められる**（判定結果が「その情報がないと要確認になる候補」を含むときだけ聞く）。LLM の自己判断に任せると、聞きすぎか聞かなすぎに偏る（Ask-before-Plan）

#### A-12 2026年の新しいベンチマーク

- **TREK**: Qi ほか. *TREK: A Travel Reasoning and Evaluation Kit for LLM Agents in Complex Trip Planning*. arXiv:2607.26977（2026-07、v2 2026-08）
  - 設定: 800課題のうち、**267件は「解けないことが証明されている」課題**で、原因（経路・存在しない場所・予算）の型が付いている。**LLM 判定を使わない、決定的なルールベースの評価器**で採点する
  - 結果: 15エージェントの中で最も良い GPT-5.6 でも、解ける課題で完全に実行可能な計画を出せたのは 46.2%、中央値は 6.6%。利用者が口にしない要求を満たすのが共通の難所
- **TRIP-Bench**: Shen ほか. arXiv:2602.01675（2026-02）。最大15ターン・150回超のツール呼び出し。最新のモデルでも易しい分割で最大50%、難しい分割で10%未満
- **TravelEval**: Chen ほか. KDD 2026 採択。arXiv:2606.01046（2026-05）。正確さ・遵守・時間・空間・経済性・効用の6観点で評価する。エージェント的な推論戦略は、一貫しては効かない
- **Behavior Forest**: Yuan ほか. arXiv:2604.21354（2026-04）。サブタスクごとに行動木を作って分解する。TravelPlanner で +6.67、ChinaTravel で +11.82（絶対値か相対値かは要旨から確認できなかった）
- **含意**: 2026年の最新モデルでも、LLM 単独では制約の完全充足は半分に届かない。2024年からの結論は変わっていない

#### A-13 日本語・日本の観光地での研究

| 研究 | 書誌 | 内容と本プロジェクトへの含意 |
| --- | --- | --- |
| ロボット対話による観光プランニング | 佐藤・大萩・山崎・水本・吉川（SB Intuitions）、言語処理学会 第30回年次大会 P5-11（2024-03）／英語版 arXiv:2312.13545 | 対話ロボットコンペティション 2023 の最優秀賞。5つのフェーズで遷移する。**13本の作り置きコースから、LLM が上位2本を選ぶ**。経路の説明は NAVITIME API から取得する（LLM に生成させるとハルシネーションが起きるため）。課題として、観光地の取り違え、**存在しないモデルコースの案内**、フェーズが進まない例が報告されている。→ **作り置きのコース（12編5章の M1〜M10）を LLM に選ばせる方式は、日本での実例がある** |
| 旅費制約を考慮したマルチエージェントによる旅行計画生成 | 吉田・野末・阿部・赤間・鈴木（東北大学ほか）、JSAI2025 4G3-GS-6-01（2025-05） | TravelPlanner で、旅費管理エージェントが修正を依頼する方式。**旅費制約を満たす計画は生成できなかった**（要旨による）。→ LLM 同士で直し合っても、ハード制約は満たせない |
| 生成 AI を用いた観光情報提供の試み | 山本・遠藤・江﨑・清田・井佐原、観光情報学会 第27回研究発表会 pp.56–（2025-03） | Dify と GPT-4o で、観光情報誌のデータに限定して提示する。経路は Google Maps API の optimizeWaypoints で並べ替える。課題として、**移動時間を考慮していない、営業時間や訪れるべき時間帯が入っていない、他地域の観光地が混ざる**ことを挙げている |
| NEWT「Travel Planner」 | 令和トラベル 技術ブログ（2025-07、学術論文ではない） | Gemini 2.5 Flash が日ごとの行程を生成し、Zod スキーマで JSON に固定する。社内約25人が4観点を5段階で採点し、平均 0.80 以上（正規化）でリリースする |

- 日本語の旅行計画ベンチマークや、LLM と組合せ最適化を組み合わせた日本の観光地の研究（情報処理学会を含む）は、**今回の検索では確認できなかった**

### 2.B 推薦・行程最適化の古典

#### B-1 TTDP と OPTW の定式化

- **サーベイ**: Gavalas, Konstantopoulos, Mastakas, Pantziou. *A survey on algorithmic approaches for solving tourist trip design problems*. Journal of Heuristics 20(3):291–328, 2014（書誌は OpenAlex で確認。本文は未読）。Vansteenwegen, Souffriau, Van Oudheusden. *The orienteering problem: A survey*. EJOR, 2011（オンライン公開 2010-04）。Gunawan, Lau, Vansteenwegen. *Orienteering Problem: A survey of recent variants, solution approaches and applications*. EJOR, 2016（いずれも書誌のみ確認）
- **標準の定式化**（TOPTW。Buijs 2015 の解説で確認）: 各地点に**得点**（満足度）、**滞在時間**、**時間窓**（営業時間）がある。1日を1本のルートとみなし、旅行者の持ち時間（時間予算）と各地点の時間窓を守りながら、得点の合計を最大にする
- **解法の規模感**: Vansteenwegen, Souffriau, Vanden Berghe, Van Oudheusden. *Iterated local search for the team orienteering problem with time windows*. Computers & Operations Research, 2009。電子観光ガイドで「数秒で高品質な解」を出すために作られた反復局所探索（挿入と揺さぶり）。**候補100地点・1日の問題で、平均 0.2 秒**（Buijs 2015 の表7。Solomon の100地点インスタンス、m=1）
- **天気の扱い**:
  - Chou, Gambardella, Montemanni. *Monte Carlo sampling for the tourist trip design problem*. Millenium 2(10):83–90, 2019。待ち時間や天気予報から地点の利用可能性を確率で表し、確率的オリエンテーリング問題として解く
  - Dinç Yalçın, Malta, Saylık. *A new mathematical model and a heuristic algorithm for the tourist trip design problem under new constraints*. OPSEARCH, 2023（書誌は OpenAlex で確認）。天気の制約を入れ、夏は11〜15時に屋内の地点を優先するなど（本文は未読で、内容は検索結果の抜粋による）
- **本プロジェクトへの含意**: 1日分の候補が10〜20件なら、厳密な全探索でも計算量は問題にならない。4件の組を全部並べても C(20,4)×4! ≈ 11.6万通りで、各通りの時刻検査は一瞬で終わる。**ソルバーも ILS も要らない。**営業時間は「時間窓」、所要時間は「滞在時間」、日没と入山時刻は「時間予算」として扱える

#### B-2 天気を計画に入れる LLM 研究

- **LLM による旅行計画で、天気予報による差し替えを定量的に評価した研究は、確認できなかった。**TravelBench はツールの中に天気予報を持つが、天気についての分析は本文の読んだ範囲では見当たらなかった
- 実務の資料（MCP サーバーの実例、OpenWeather の記事、Berkeley の学生プロジェクト）は、「予報からの危険度判定はコードで、差し替えた後の説明は LLM で」「屋外の地点ごとに屋内の代わりを先に持つ」という作り方をしている。いずれも学術的な評価ではない

---

## 3. 本プロジェクトへの適用提案

### 3.1 分担（先行研究との対応）

| 役割 | 担当 | 根拠 |
| --- | --- | --- |
| 利用者の発話から条件を取り出す（固定スキーマの引数を埋める） | **LLM** | Hao ら、TTG、ChinaTravel。JSON の中間表現で精度が上がる |
| 取り出した条件を復唱し、不足を聞き返すかどうかを決める | 判断は**コード**、文面は **LLM** | Ask-before-Plan（LLM の自己判断は偏る）、Zou ら（質の低い聞き返しは害） |
| 候補ごとの成立可否（期間、予約締切、年齢、日没・入山時刻、単独行） | **コード**（既存のゲーティング規則） | TravelPlanner（LLM 単独では1桁%） |
| 好みによる並べ替え | **コード**（タグの一致による単純なスコア）。LLM は関心タグの抽出だけ | ChinaTravel（LLM は優先順位づけだけ）、TripTailor（段階的ワークフロー） |
| 1日の行程を組む（順序と時刻） | **コード**（全探索または貪欲法） | Google（1日は全探索）、TravelAgent（貪欲法）、TTDP／OPTW |
| 組んだ行程の全件検証 | **コード**（判定をもう一度通す） | LLM-Modulo（コードの批評器）、TREK（決定的な評価器） |
| 判定結果・理由・代替を文章にする | **LLM**（体験 ID と判定結果を受け取って説明するだけ。時刻も体験名もコードが返したものだけを使う） | ITINERA や Google（最後の文章化だけが LLM） |
| 修正要求への対応 | 条件を更新し、**判定と組み立てを最初からやり直す** | Flex-TravelPlanner（LLM の手直しは全体制約を壊す） |

**ソルバー（SMT や MILP）は要らない。**先行研究がソルバーを使うのは、都市数・日数・費用が組み合わさって探索空間が大きいからである。本プロジェクトは1日・1地域で、ゲーティングと同じエリアの制約を通すと、候補は10〜20件程度に減る見込みである。全探索で厳密解が出せるので、ソルバーを足すと依存が増えるだけになる。

### 3.2 処理の流れ（最小構成）

既存の LangGraph ループに、ツール `suggest_plan`（S6 の `suggest_activities` を拡張したもの）を1つ足すだけで実現できる。

```
利用者「来週の土曜、小学生の子どもと車で行きたい。自然が好き」
  │
  ▼ ① 条件抽出（LLM がツール引数を埋める。固定スキーマ・列挙値のみ）
  {visit_date: "2026-10-17", party: {children: true, child_min_age: null},
   car: true, interests: ["nature"], start_time: null, area: null}
  │
  ▼ ② 既定値で埋める（コード）
     start_time=09:00, end_time=min(17:00, 日没−バッファ), area=未指定なら全エリアで試す,
     現在日時=システム時刻
  │
  ▼ ③ 聞き返しの要否（コード）
     必須の visit_date が欠けている → その1点だけ聞く（それ以外では止めない）
     child_min_age が null で、年齢条件のある候補が上位に入る → 計画は出し、該当候補に「要確認」を付ける
  │
  ▼ ④ 候補の判定（コード：既存のゲーティング規則）
     76件 → BLOCK / WARN / REQUIRE / OK。BLOCK には理由と代替（alternatives）を付ける
  │
  ▼ ⑤ 行程の組み立て（コード）
     エリアごとに OK・WARN の候補（例：10〜20件）から、
     所要時間 ≤ 持ち時間×0.8 かつ 営業時間・入山時刻・二次交通のダイヤを満たす2〜4件の組を全探索し、
     「関心タグの一致数＋季節タグ」の合計が最大の組を採る。
     移動時間は transport.json にある区間だけを使い、ない区間は「移動時間未確認」として時刻を出さない
     雨天時の版も組む（weather_dependency が W0〜W1 の候補だけで同じ処理を回す。曜日による休館もこの判定に通す）
  │
  ▼ ⑥ 全件検証（コード）：組んだ行程を④の判定にもう一度通し、違反があれば捨てる
  │
  ▼ ⑦ 提示（LLM）
     「条件の復唱」＋「行程（晴天版と雨天版）」＋「成立しない体験とその理由・代わり」
     ＋「当日に確認すること（火山・天気・クマ・道路の確認先）」
  │
  ▼ ⑧ 修正（「やっぱり車なしで」）
     LLM は条件の差分だけを引数に反映し、①→⑥を最初から実行する（前の行程を LLM が手直ししない）
```

### 3.3 データの不足への対処（段階的に）

12編の S4 では、所要時間が 45/76 件にしかなく、移動時間のデータもないため、1日の行程（S4-d）を後回しにしている。先行研究からは次の順が妥当である。

| 段階 | 内容 | 先行研究の対応 |
| --- | --- | --- |
| **2a** | 候補の判定と、成立するものの一覧（理由・代替つき）。S4 (a)〜(c) | TravelPlanner の制約評価、TREK の解けない課題 |
| **2b** | **作り置き行程（12編5章の M1〜M10）を、条件で選んで判定に通す**。各行程の構成要素を④で判定し、成立しない要素は alternatives で差し替える。LLM は選ばない（条件からコードで絞り、残った候補を LLM が説明する） | DRC2023 の作り置きコース、TripTailor の段階的ワークフロー（63.3% 対 21.5%） |
| **2c** | 所要時間区分（duration_band は 65/76 件にある）と、エリア内の移動時間の目安が揃ってから、⑤の全探索による組み立てに広げる | Google、TravelAgent、OPTW |

2b は、所要時間と移動時間を新しく作らなくても「1日のプラン」を出せる。データ整備の手間がいちばん少ない。

### 3.4 入力負担を減らす工夫

- **必須は訪問日だけ**（S3 推奨のまま）。それ以外は既定値か「要確認」で進め、計画を先に出す。「お子さんの年齢がわかれば、○○も候補になります」と、**計画の後に一言添える**形で聞く
- **聞き返しはコードの条件で1回まで**: 訪問日がないとき、または候補が0件で、変えると候補が出る条件が1つに絞れるとき（例：「車がないと成立する候補がありません。車はありますか？」）だけ聞く
- **条件の復唱**を毎回出す（「10月17日（土）・お子さま連れ・車あり・自然、で探しました」）。抽出の誤り（ChinaTravel の主な失敗）を、利用者が一目で直せる

### 3.5 天気の扱い

- 01編 D2 のとおり、予報の値は取得しない。代わりに、**晴天版と雨天版の2本を常に出す**（weather_dependency が W0〜W1 の候補だけで組んだ版）
- 雨天版も曜日と季節の判定に通す。12編 5.4 が指摘するとおり「雨なら屋内」の単純な置き換えはこの地域では成り立たない（天寿酒造は平日のみ、歴史民俗学習館は土日のみ など）
- 先行研究で天気を扱っているのは、OR 系の確率モデル（Chou ら 2019）や時間帯の規則（Yalçın ら 2023）程度である。LLM 系の評価研究は見つからなかった。本プロジェクトの方式（予報は持たず、代わりの案を先に組んでおく）が、先行研究と食い違うことはない

---

## 4. 評価の提案

| 本プロジェクトの指標 | 定義 | 先行研究の対応する指標 |
| --- | --- | --- |
| **禁止提案件数（合格条件＝0件）** | BLOCK と判定されるべき体験が、提示した行程や候補に入った件数 | TravelPlanner の Final Pass Rate の裏返し。TREK の決定的評価器 |
| 違反ゼロ率（Final Pass Rate 相当） | 全シナリオのうち、提示内容に違反が1件もないシナリオの割合（目標 100%） | TravelPlanner／ChinaTravel の Final Pass Rate |
| 規則ごとの通過率（Micro） | ルールIDごとに、正しく BLOCK / WARN / REQUIRE になった割合。単体テストで測る | TravelPlanner の制約別 Micro 通過率 |
| **捏造ゼロ**（サンドボックス内） | 応答に出た体験名・時刻・料金が、ツールの戻り値にあるものだけか（文字列照合で自動判定） | TravelPlanner の Within Sandbox、TripTailor の実行可能性 |
| 条件抽出の正解率 | シナリオごとに、正解の引数 JSON と LLM が埋めた引数が一致した割合（項目別） | TTG の完全一致 91%、ChinaTravel の翻訳誤りの分析 |
| 成立しない要求への対応率 | 成立しない条件（例：冬に山頂、締切を過ぎたツアー）で、断り、理由と代替を出した割合 | TREK の解けない課題267件、TravelBench の解けない要求100件、Hao らの unsat 修復 |
| 聞き返しの適否 | 聞くべきシナリオで聞いた割合と、聞かなくてよいシナリオで聞かなかった割合 | Ask-before-Plan の Clarification Accuracy、Clearness／Vagueness Recall |
| 修正後の制約の維持 | 2〜3ターンで条件を変えたシナリオで、最終ターンの違反がゼロか | Flex-TravelPlanner の多ターン通過率 |
| 行程の妥当性（2c 以降） | 同じエリアで完結しているか、所要時間の合計が持ち時間の8割以下か | TripTailor の距離比・滞在時間の妥当性 |
| 満足度（副指標） | 職員数人が、シナリオ20本前後を「条件との合致・わかりやすさ・代替の有用さ」で5段階採点する | NEWT（25人・4観点・0.80基準）、TravelAgent（10点満点の人手評価）、ITINERA（LLM 判定の勝率） |

- **シナリオの作り方**: S8 の20〜30本に、次の3種を加える。(1) **成立しないシナリオ**を全体の2〜3割（TREK は 267/800、TravelBench は 100/1,100）、(2) 条件を途中で変える多ターンのシナリオを数本、(3) 訪問日がないシナリオ（聞き返しの評価用）
- **採点は、LLM 判定ではなくコードで行う**（TREK、TripTailor の実行可能性と合理性の判定と同じ）。満足度だけを人手で測る

---

## 5. 参考文献

| # | 書誌 | 出版年月・会議 | URL |
| --- | --- | --- | --- |
| 1 | Xie, J. et al. TravelPlanner: A Benchmark for Real-World Planning with Language Agents | ICML 2024（arXiv 2024-02） | https://arxiv.org/abs/2402.01622 |
| 2 | Hao, Y., Chen, Y., Zhang, Y., Fan, C. Large Language Models Can Solve Real-World Planning Rigorously with Formal Verification Tools | NAACL 2025（arXiv 2024-04、v3 2025-01） | https://aclanthology.org/2025.naacl-long.176 / https://arxiv.org/abs/2404.11891 |
| 3 | Kambhampati, S. et al. LLMs Can't Plan, But Can Help Planning in LLM-Modulo Frameworks | ICML 2024 Position（arXiv 2024-02） | https://arxiv.org/abs/2402.01817 |
| 4 | Gundawar, A. et al. Robust Planning with LLM-Modulo Framework: Case Study in Travel Planning | arXiv 2024-05（ワークショップ論文） | https://arxiv.org/abs/2405.20625 |
| 5 | （南京大学 LAMDA ほか）ChinaTravel: An Open-Ended Travel Planning Benchmark with Compositional Constraint Validation for Language Agents | ICLR 2026（arXiv 2024-12、v4 2025-09） | https://arxiv.org/abs/2412.13682 |
| 6 | Ju, D. et al. To the Globe (TTG): Towards Language-Driven Guaranteed Travel Planning | EMNLP 2024 Demo（arXiv 2024-10） | https://arxiv.org/abs/2410.16456 |
| 7 | Tang, Y. et al. ITINERA: Integrating Spatial Optimization with Large Language Models for Open-domain Urban Itinerary Planning | EMNLP 2024 Industry（arXiv 2024-02、v5 2025-01） | https://arxiv.org/abs/2402.07204 |
| 8 | Zhai, A., Awasthi, P. Optimizing LLM-based trip planning | Google Research Blog 2025-06 | https://research.google/blog/optimizing-llm-based-trip-planning/ |
| 9 | Chen, A. et al. TravelAgent: An AI Assistant for Personalized Travel Planning | arXiv 2024-09 | https://arxiv.org/abs/2409.08069 |
| 10 | Shen, Y. et al. TripTailor: A Real-World Benchmark for Personalized Travel Planning | Findings of ACL 2025（arXiv 2025-08） | https://arxiv.org/abs/2508.01432 |
| 11 | Oh, J., Kim, E., Oh, A. Flex-TravelPlanner: A Benchmark for Flexible Planning with Language Agents | ICLR 2025 Workshop（arXiv 2025-06） | https://arxiv.org/abs/2506.04649 |
| 12 | Choi, J. et al. ATLAS: Constraints-Aware Multi-Agent Collaboration for Real-World Travel Planning | arXiv 2025-09 | https://arxiv.org/abs/2509.25586 |
| 13 | Zhang, X. et al. Ask-before-Plan: Proactive Language Agents for Real-World Planning | Findings of EMNLP 2024（arXiv 2024-06） | https://arxiv.org/abs/2406.12639 |
| 14 | Cheng, X. et al. Beyond Itinerary Planning: A Real-World Benchmark for Multi-Turn and Tool-Using Travel Tasks（TravelBench） | arXiv 2025-12（v3 2026-04） | https://arxiv.org/abs/2512.22673 |
| 15 | Qin, T. et al. COMPASS: Benchmarking Constrained Optimization in LLM Agents | arXiv 2025-10（v2 2026-04） | https://arxiv.org/abs/2510.07043 |
| 16 | Zou, J., Aliannejadi, M., Kanoulas, E., Pera, M. S., Liu, Y. Users Meet Clarifying Questions: Toward a Better Understanding of User Interactions for Search Clarification | ACM TOIS 41(1), 2023 | https://doi.org/10.1145/3524110 |
| 17 | Qi, J. et al. TREK: A Travel Reasoning and Evaluation Kit for LLM Agents in Complex Trip Planning | arXiv 2026-07（v2 2026-08） | https://arxiv.org/abs/2607.26977 |
| 18 | Shen, Y. et al. TRIP-Bench: A Benchmark for Long-Horizon Interactive Agents in Real-World Scenarios | arXiv 2026-02 | https://arxiv.org/abs/2602.01675 |
| 19 | Chen, W. et al. TravelEval: A Comprehensive Benchmarking Framework for Evaluating LLM-Powered Travel Planning Agents | KDD 2026（arXiv 2026-05） | https://arxiv.org/abs/2606.01046 |
| 20 | Yuan, D. et al. Decoupled Travel Planning with Behavior Forest | arXiv 2026-04 | https://arxiv.org/abs/2604.21354 |
| 21 | de la Rosa, T. et al. TRIP-PAL: Travel Planning with Guarantees by Combining Large Language Models and Automated Planners（LLM が情報を集めて構造化し、自動プランナーが計画する。数値は未確認） | arXiv 2024-06 | https://arxiv.org/abs/2406.10196 |
| 22 | 佐藤京也・大萩雅也・山崎天・水本智也・吉川克正. ロボット対話によるインタラクティブ観光プランニング | 言語処理学会 第30回年次大会 P5-11, 2024-03 | https://anlp.jp/proceedings/annual_meeting/2024/pdf_dir/P5-11.pdf |
| 23 | Yoshikawa, K. et al. Developing Interactive Tourism Planning: A Dialogue Robot System Powered by a Large Language Model | DRC2023 / arXiv 2023-12 | https://arxiv.org/abs/2312.13545 |
| 24 | 吉田倖・野末慎之介・阿部香央莉・赤間怜奈・鈴木潤. 旅費制約を考慮したマルチエージェントによる旅行計画生成システムの有効性検証 | JSAI2025 4G3-GS-6-01, 2025-05 | https://www.jstage.jst.go.jp/article/pjsai/JSAI2025/0/JSAI2025_4G3GS601/_article/-char/ja/ |
| 25 | 山本英子・遠藤裕一朗・江﨑郁磨・清田陽司・井佐原均. 生成AIを用いた観光情報提供の試み | 観光情報学会 第27回研究発表会講演論文集, 2025-03 | https://www.jstage.jst.go.jp/article/stisymposium/27/0/27_56/_pdf/-char/ja |
| 26 | 令和トラベル（しらはま）. 旅程生成AIの開発とリリースで直面した、技術・評価・体制のリアルな課題 | Zenn 技術ブログ 2025-07（学術論文ではない） | https://zenn.dev/reiwatravel/articles/f10ec566415088 |
| 27 | Gavalas, D. et al. A survey on algorithmic approaches for solving tourist trip design problems | Journal of Heuristics 20(3):291–328, 2014（書誌のみ確認） | https://doi.org/10.1007/s10732-014-9242-5 |
| 28 | Vansteenwegen, P., Souffriau, W., Van Oudheusden, D. The orienteering problem: A survey | EJOR, 2011（書誌のみ確認） | https://doi.org/10.1016/j.ejor.2010.03.045 |
| 29 | Gunawan, A., Lau, H. C., Vansteenwegen, P. Orienteering Problem: A survey of recent variants, solution approaches and applications | EJOR, 2016（書誌のみ確認） | https://doi.org/10.1016/j.ejor.2016.04.059 |
| 30 | Vansteenwegen, P., Souffriau, W., Vanden Berghe, G., Van Oudheusden, D. Iterated local search for the team orienteering problem with time windows | Computers & Operations Research, 2009（数値は 31 の再実装報告から引用） | https://doi.org/10.1016/j.cor.2009.03.008 |
| 31 | Buijs, R. Implementation of an iterated local search heuristic for the team orienteering problem with time windows | Erasmus University Rotterdam 学士論文, 2015-07 | https://thesis.eur.nl/pub/30280/Buijs.pdf |
| 32 | Chou, X., Gambardella, L. M., Montemanni, R. Monte Carlo sampling for the tourist trip design problem | Millenium 2(10):83–90, 2019-09 | https://revistas.rcaap.pt/millenium/article/view/18633 |
| 33 | Dinç Yalçın, G., Malta, H., Saylık, S. A new mathematical model and a heuristic algorithm for the tourist trip design problem under new constraints: a real-world application | OPSEARCH, 2023-07（本文は未読） | https://doi.org/10.1007/s12597-023-00678-5 |

### 確認できなかった事項

- TravelPlanner における o3・DeepSeek-R1 など推論モデルの最新の Final Pass Rate（公式リーダーボードの最新値）
- ITINERA の営業時間・天気の扱い（読んだ範囲には記載がなかった）
- TRIP-PAL の数値、COMPASS の「計画の協調ギャップ」の数値
- 旅行計画の文脈で「聞き返しの回数と満足度」の関係を定量化した研究
- LLM による旅行計画で、天気予報による差し替えを定量的に評価した研究
- 日本語の旅行計画ベンチマーク、および情報処理学会での LLM＋組合せ最適化による観光行程の研究
