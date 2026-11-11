# 嗜好学習の補足調査 — 19編で未確認だった5項目

- 作成日: 2026-10-11
- 目的: 19編（反応からの嗜好学習の深掘り）と 12編 §7.8 で「未調査」とした研究項目を調べ、12編 §7.1・§7.2 の判断と［仮説］を補強・修正・格上げできるかを確かめる
- 前提: 12編 §7（改訂3）、17編、19編。Qwen3.8-27B（ローカル）、ログインなし、来訪者の多くは1回きり、体験76件
- 調査方法と限界:
  - WebSearch は **18回**使った。19回目で**セッション全体の Web 検索の上限（200回、他の調査と共有）に達し**、以後は検索していない。上限に達した時点で調べ終えていなかった点は 4章に書いた
  - 論文の本文は、arXiv・出版社・著者のサイトの PDF を直接取得して読んだ（`pdftotext`）。書誌の確認には arXiv の API と Crossref の API を使った（上限に達する前に限る）
  - 「本文確認」＝PDF または HTML の本文から数値を読んだもの。「要旨のみ」＝要旨・書誌ページだけ。「検索結果の要約のみ」＝検索結果に出た説明だけで、原典を開けていないもの（数値は参考扱い）
  - **未確認**＝調べようとしたが確かめられなかったこと。**該当なし（検索語：…）**＝検索したが該当する文献が出てこなかったこと。両者を区別して書く
  - 本調査で行った計算や推論は「（本調査の計算）」「（推論）」と明示した

---

## 1. 要約

### 1.1 12編 §7.1・§7.2 への影響（一覧）

| 12編の判断・［仮説］ | 今回の結果 | 扱い |
| --- | --- | --- |
| §7.1 LLM に嗜好を書き換えさせない。差分の提案だけ | 会話の履歴から嗜好を推す課題で、最上位のモデルでも適合率 50% 未満・再現率 65% 未満（CUPID, COLM 2025）。日本語の旅行対話（JMultiWOZ）では GPT-4 の対話状態の完全一致が 0.31〜0.36 | **補強** |
| §7.1 LLM には「直前の発話と現在の嗜好」だけを渡し、差分を出させる（19編 4.1(2)） | 「これまでの嗜好の状態＋今回の1発話」の形にすると、微調整したモデルの完全一致が 0.33→0.82（Llama-2-13B、食の嗜好）、0.47→0.82（ホテル）に上がった（IterChat, 2025）。ただし GPT-4 の少数例提示では一貫した改善はなかった | **一部格上げ**（形の妥当性に根拠。少数例提示だけでの効果は根拠なし） |
| §7.1 軸は列挙値に固定する | 自由文を DSL に写す課題で、学習時に見た構文の型は 93% 一致、見ていない組み合わせは 12%（ChinaTravel, ICLR 2026） | **補強** |
| §7.1 比較は1会話で2回まで［仮説：回数］ | 調査票の選択型 conjoint では、**20問までは回答の質が落ちない**（Johnson & Orme 1996、21件の商用調査）、30問まで満足化（手抜き）の増加はわずか（Bansak ら 2018）。一方、**外部妥当性は約7問で頭打ち**（Li ら 2022）。いずれも謝礼つきの調査で、任意で使う観光アプリではない | **修正**：上限2回の根拠は「負担」ではなく「情報の価値」（比較は2問目までは絶対質問と同程度で、3問目以降は劣る（5問目以降は有意）。17編・19編の Christakopoulou）。負担の面からは2回は十分に安全側 |
| §7.1 確からしさの初期値［仮説］ | 事前分布の強さを「想定される観測数」と比べて決める実例（NAVER WEBTOON：事前の重み κ/(κ+n)、κ=40 を表示回数の上位4分の1に合わせる）。一様な事前分布は楽観的すぎて探索しすぎる（Deezer、Roblox） | **決め方に根拠あり、値そのものは仮説のまま**（3.1） |
| §7.2 観光での運用例は見つからなかった | **体験（アクティビティ）の並べ替えで、段階的に学習を入れて予約数の改善を数値で示した例**（Airbnb Experiences：無作為の並べ替え→ +13%→ 個人化 +7.9%→ +5.1%）、**旅行代理店の小規模サイトで1セッションの利用者に推薦した A/B テスト**（チェコ、CTR 0.56〜1.12%）、**旅行先の推薦で他の利用者の文脈から作った分類で CTR +20%（相対）**（Booking.com）を確認 | **修正**：「見つからなかった」→「体験・旅行の大規模な運用例はある。1回きりの利用者は個人の履歴でなく、体験の属性と文脈で扱っている」。地方の観光地・日本での例は今回も該当なし |
| §7.2 段階を上げる基準［仮説］ | Airbnb は「データが少ない間は毎日無作為に並べ替えて記録を集め、5万件の学習例で最初の学習モデル」。NAVER WEBTOON では、事前分布の効果が有意になったのは**表示 10〜49回の帯から**（0〜9回では有意差なし） | **基準の作り方に根拠あり**（3.3） |
| §7.2 補正の幅 ±0.1［仮説］ | 人気でない場所の推し出しは「少なすぎても多すぎても観光地と観光客の双方に悪い」（Merinov & Ricci, RecSys 2024、模擬実験、数値は未確認）。初めての利用者ほど新規性が高すぎる推薦を嫌う（Peska & Vojtas 2020）。人気の推薦が低い季節には最も満足度が高かった（ホテルの利用者実験、382人） | **幅の値に根拠なし（仮説のまま）。上限を設け、両側（採用率と集中度）を監視する方針は補強** |
| §7.7 偏りの監視：特定の体験への集中度 | 文献で最も多い指標は Gini 係数と平均推薦人気度（ARP）、次いでカタログ被覆率・APLT。ただし計算上の指標と利用者の感じ方は一致しないことが多い（Klimashevskaia ら 2024 の調査） | **補強**（指標の選び方に根拠） |

### 1.2 要点

- **LLM の取り出しは、閉じた語彙・状態＋1発話・検査つきなら使える**。これは 12編 §7.1 の設計そのもので、今回、形（状態＋1発話）と語彙の固定に根拠が加わった。ただし Qwen3.8-27B・日本語・観光の値は今回も未確認
- **比較の問いの回数は、負担よりも情報の価値で決まる**。調査票の研究は、少なくとも 7〜20問は回答の質が保たれることを示す。2回の上限は負担の面では十分に控えめ。上限を緩める根拠も、締める根拠もない
- **確からしさの初期値は「値」ではなく「決め方」に根拠がある**。事前の重みは「その会話で見込める反応の回数」と比べて決める（3.1）
- **観光・体験での運用例はある（大規模）**。1回きり・ログアウトの利用者には、個人の履歴を使わないモデルを分けて使っている（Airbnb）。体験側の特徴（採用率は回数でなく比率）と文脈で並べるのが共通の出発点
- **人気の偏りの補正の幅は、根拠のある数値が無い**。小規模の実務例も、ニュース（オーストリア）と映画配信の A/B テストが各1件で、観光は模擬実験のみ

---

## 2. 項目ごとの結果

### 2.1 観光・POI で利用者の反応から嗜好を学習して運用した例

| 例 | 手法 | 数値（条件） | 含意 |
| --- | --- | --- | --- |
| **Airbnb Experiences**. Grbovic ら. *Machine Learning-Powered Search Ranking of Airbnb Experiences*. Airbnb Engineering ブログ, 2019-02-05（本文確認。Wayback Machine 経由） | 段階的に導入。**第0段**：体験が少なく記録も無い間は「毎日無作為に並べ替え」て、表示・クリック・予約の記録を集めた。**第1段**：予約した人の検索内クリックから 5万件の学習例（予約＝正、クリックのみ＝負）、体験側の特徴 25個（所要時間、価格、評価、**1,000閲覧あたりの予約数**、クリック率など）で GBDT。全員に同じ順位。**第2段**：個人化。クリックした体験のカテゴリの強さ（過去15日の重みつき合計）と最近さ、時間帯の好み。在庫 4,000件、学習例 25万件、特徴 約50個。**ログインしていない利用者には個人化の特徴を使わない別のモデル**を使用。**第3段**：オンラインで採点（16,000件、200万件超、特徴90個）。**第4段**：業務規則（質の高い予約の重みづけ、新しい体験の早期の後押し、上位8件の多様性） | A/B テストで予約数：第1段 vs 無作為 **+13%**、第2段 vs 第1段 **+7.9%**、第3段 vs 第2段 **+5.1%**。新しいヒットの早期の後押しで、新しいヒットの予約 **+14%**（全体は中立）。**上位8件のカテゴリの多様性の強制で全体 +2.3%**（「意図の弱い利用者に特に重要」）。5つ星を付けた客は4つ星以下の客より90日以内の再予約が1.5倍。規模は数千〜数万件の体験 | (1) **記録が無い段階では「体験側の特徴＋（無作為な）探索」から始める**のが実務の出発点。(2) 回数ではなく**比率（閲覧あたりの予約）**を使う（19編 3.3 と一致）。(3) **個人化は、個人の履歴がある利用者だけ**。ログアウトの利用者は別扱い。(4) 多様性の規則は効果を数値で示した例がある。ただし規模は本システム（76件）の数百倍 |
| **Booking.com**. Kiseleva ら. *Beyond Movie Recommendations: Solving the Continuous Cold Start Problem in E-commerce Recommendations*. arXiv 1607.07904（2016、本文確認） | 「多くの利用者に過去の操作が無く、活発な利用者でも年に数回しか来ない」（継続的なコールドスタート）。旅行先の推薦（Destination Finder）で、端末・曜日などの文脈から利用者を k-means で分類し、分類ごとに他の利用者の評価から単純ベイズで並べ替え | A/B テスト（基準 13,306人、文脈版 13,562人）：**クリックした人の割合は変わらず**（21.7±0.7% vs 21.3±0.7%）、**CTR 18.5±0.4% → 22.2±0.4%（相対 +20%）**、1人あたりクリック 0.479 → 0.580（+21〜23%） | 1回きりの利用者でも、**「似た文脈の他の利用者」の集計**で効く。12編 §7.2 の「属性ごと・区分ごとの集計」の方向を支持。ただし1群1.3万人の規模 |
| **Peska & Vojtas**. *Off-line vs. On-line Evaluation of Recommender Systems in Small E-commerce*. ACM Hypertext 2020（arXiv 1809.03186、本文確認） | チェコの中規模の旅行代理店（ツアー商品、数十か国）。「利用者の忠誠度が低く、1セッションを超えることはまれ」。利用者ベースの協調フィルタリングは不向きとして、閲覧した商品からの項目ベース・内容ベース（cosine、word2vec、doc2vec）を使用。オフラインで800通り、オンラインで12通り | オンライン：利用者 4,287人、推薦 130,261件、クリック 928、推薦後の閲覧 2,102。**閲覧1〜5件の利用者で CTR 0.0056〜0.0112**（手法による）。初心者（閲覧1〜2件）ほど CTR が高い。**新規性が高すぎる設定の手法が最も悪かった**（初心者ほど新規性が害になる）。オフラインの順位指標とオンライン結果の相関は初心者で正、閲覧16件以上の利用者で負 | 小規模・1セッションの旅行サイトの運用例。**クリック率は1%前後で、数千人規模でも差の検出は難しい**。**初めての利用者には「見慣れた候補」を混ぜる方がよい**（「好みの外」は1枠までを支持） |
| **Hofschen, Massimo, Ricci**. UMAP 2023（Bellogín ら 2025 の調査で二次確認） | 観光地を訪れる前の「期待の効用」と、訪れた後の「経験の効用」を、ウェブの対話型調査で集めた | 2つの効用は異なる嗜好の型を示すことが多い（数値は未確認） | **計画中の「いいね・外す」は期待の効用**であり、訪問後の満足とは別物。全体の層で「採用率」を体験の良さとみなすのは近似にすぎない（推論） |
| Bellogín, Dietz, Ricci, Sánchez. *Point of Interest Recommendation: Pitfalls and Viable Solutions*. arXiv 2507.13725（2025-07、本文確認） | POI 推薦の研究の落とし穴の整理 | 評価はオフラインが中心で、利用者の反応や意図の時間変化を捉えない。解決策として、住民・事業者・行政も加わる **Living Lab での実地評価**と、較正した観光客の模擬実験を挙げる。「新規性の高すぎる推薦は多くの利用者が評価しにくい」という研究も紹介 | 実運用の評価の欠如は 2025年時点でも研究者の共通認識。本システムの「規則で作る模擬利用者＋少人数の利用者実験」（12編 §7.7）と同じ方向 |
| Modsching, Kramer, ten Hagen, Gretzel. *Effectiveness of Mobile Recommender Systems for Tourist Destinations: A User Evaluation*. IEEE IDAACS 2007（書誌は Crossref で確認。数値は**検索結果の要約のみ**） | ドイツ・ゲルリッツでの実地試験。個人向け周遊の推薦と、要求に応じた情報提示の2方式 | 観光客 421人。GPS で追跡した対照群より、見つけた名所が4倍、滞在が2倍（要約による。原典未確認） | 反応からの学習ではない。モバイルの推薦が現地行動を変える古い実地例 |

**該当なし**（検索語：「観光 推薦システム 実証実験 利用者の評価 フィードバック 学習 推薦精度 向上 観光情報学会」「じゃらん OR 楽天トラベル OR NAVITIME レコメンド ABテスト 改善 テックブログ 観光」「GetYourGuide OR Klook OR Viator activities recommendation ranking personalization A/B test results engineering blog」「bandit OR "online learning" tourism attraction recommendation deployed app visitors real-world evaluation click-through improvement destination marketing organization」）:

- 日本の観光サイト・観光アプリ・自治体／DMO が、反応から推薦を学習して効果を数値で示した例
- GetYourGuide・Klook・Viator の、推薦の A/B テストの結果（GetYourGuide は「1日3,000万件のリアルタイム予測」「実験基盤」の講演の告知だけで、効果の数値は出ていなかった）
- 観光地（DMO）でバンディット・オンライン学習を運用し、CTR の改善を示した例

**未確認**: 検索結果に出た Amap（高徳地図）の「近くの POI」機能の A/B テスト（CTR 相対 +1.09%）は、原典を特定できなかった。観光情報学会誌は J-STAGE を直接検索できず、未確認。

**2.1 の結論**: 体験・旅行で「反応から学習し、効果を数値で示した運用例」は、大規模なもの（Airbnb Experiences、Booking.com）と小規模の旅行代理店（チェコ）を確認できた。共通点は、**(1) 1回きり・未ログインの利用者には個人の履歴を使わず、体験側の特徴（比率）と文脈で並べる、(2) 記録が無い段階では探索（無作為）で記録を集める、(3) 多様性を規則で入れる**の3点で、いずれも 12編 §7.2 の方向と一致する。地方の観光地・76件規模・日本の例は見つからなかった。

### 2.2 比べて選ばせる問い（pairwise / choice-based / conjoint）の回答負担

| 研究 | 条件 | 数値 | 含意 |
| --- | --- | --- | --- |
| **Johnson & Orme**. *How Many Questions Should You Ask in Choice-Based Conjoint Studies?* Sawtooth Software Research Paper, 1996（ART Forum。本文確認） | 21件の商用の選択型 conjoint（複数の国・言語・商品分野）を再分析 | 「**少なくとも20問は、データの質を落とさずに聞ける**」。後の問いほど信頼性はわずかに上がる。**回答時間は1問目の約35秒から最後は約12秒**、20問でも最長の平均で7分弱。問いが進むと「どれも選ばない（None）」が増え、ブランドの重みが下がり価格の重みが上がる（系統的な変化）。問いを2倍にすると、回答者を2倍にするのとほぼ同じ精度の向上 | 負担の面では、1会話で2回の比較は極めて控えめ。ただし**問いが進むと「どれでもない」が増える**ことは、本システムの「どちらでもよい」の増加を疲れの兆候として扱う根拠になる（推論） |
| **Hess, Hensher, Daly**. *Not bored yet – Revisiting respondent fatigue in stated choice experiments*. Transportation Research Part A 46(3), 2012（本文確認） | 複数の選択実験（1人あたり5〜16問程度。回答者 数百〜数千人。問いの順は無作為化） | どの調査でも、**問いの進行に沿った誤差の一貫した増加は無かった**。文献の整理：Bradley & Daly 1994 は最大16問（平均13問）で誤差が増加、Caussade ら 2005 は最初の9問は学習効果、その後に疲れ、Bech ら 2010 は17問で5問よりわずかに誤差が大きい | 「何問から疲れるか」は研究で一致しない。少なくとも数問で疲れる証拠は無い |
| **Bansak, Hainmueller, Hopkins, Yamamoto**. *The Number of Choice Tasks and Survey Satisficing in Conjoint Experiments*. Political Analysis, 2018（要旨。Crossref で確認） | Mechanical Turk と SSI で、最大30問の conjoint | 問いが増えると満足化（手抜き）は「検出できるが、ごく限られた」増加。「似た状況なら数十問を割り当てても回答の質は大きく落ちない」 | 同上 |
| **Li, Krefeld-Schwalb, Wall, Johnson, Toubia, Bartels**. *The More You Ask, the Less You Get: When Additional Questions Hurt External Validity*. Journal of Marketing Research 59(5), 2022（要旨と序論を確認） | 時間選好と conjoint。マウスと視線の追跡 | 問いを重ねると、その課題に特化した判断の仕方に適応し、**実際の行動の予測（外部妥当性）は約7問で頭打ち**、その後は下がる | 「多く聞けば正確になる」わけではない。本システムの比較を少数に抑える理由として、負担よりこちらが近い |
| **Zou, Chen, Kanoulas**. *Towards Question-based Recommender Systems*. SIGIR 2020（arXiv 2005.14255、本文確認） | 商品検索。クラウドワーカー 21人、目標の商品 33件、会話 489件 | 1目標あたり平均15問（中央値12）に回答。**71.4% が「10〜20問なら答えてよい」**。1問の回答の中央値5秒。95.2% が「答えやすい」。**正答 95%、自信なし 3.5%**、誤答は残り | 二択の問いは速く、誤りも少ない。ただし謝礼つきのワーカー（17編の Zou ら CIKM 2020 では回答の12〜17%が商品の記述と矛盾） |
| **Lin ら**. *Preference Exploration for Efficient Bayesian Optimization with Multiple Outcomes*. AISTATS 2022（arXiv 2203.11382、本文確認） | データサイエンティストによる予備実験 | **1回の比較に平均 7.8〜12.7秒**。比較の**誤り率は約10%** | 比較1回は約10秒の負担。**1回の比較の答えを確定値として扱ってはいけない**（1割は逆を選ぶ） |
| **Graus & Willemsen**. *Can Trailers Help to Alleviate Popularity Bias in Choice-Based Preference Elicitation?* RecSys 2016 ワークショップ（CEUR Vol-1679、本文確認） | 映画。10本の候補から1本を選ぶ問いを **9回**。参加者 89人 | 先行研究（Graus & Willemsen RecSys 2015、本文未確認）の要約として「選択型の聞き出しは評価型より負担が少なく、満足度が高い」。一方で**選択型は人気の高い作品に偏る**。予告編を見られる群では、人気の低い作品を選ぶ割合が増えた | 比較で選ばせると、**利用者は知っている（人気の）方を選びやすい**。比較の結果を全体の層の集計に使うと人気の偏りを強める恐れ（推論） |
| **Li, Sun, Akella, Konstan**. *Large Language Models as Conversational Movie Recommenders: A User Study*. arXiv 2404.19093（2024、本文確認） | 映画推薦サイトの活発な利用者 160人（謝礼なし）。Llama-2-7B-Chat | 会話の文の数が多いほど満足度（係数 −0.079, p=0.041）と「理解してくれた」感（−0.118, p=0.002）が低い（順序回帰。相関で、因果ではない） | 長いやり取りは満足と負に関連。問いを足すほど良いとは言えない |
| **Kumar, Manshadi, Tumu**. *How Much Should a Conversational Recommender System Converse?* Cowles Foundation Discussion Paper 2545, 2026-07（本文の冒頭を確認） | 理論モデル（情報量に比例した離脱の危険）＋LLM の模擬利用者 | 「成約率」を目的にすると、聞かずに主流の候補を全員に出すのが最適。利用者の満足を目的にし、嗜好のばらつきが大きいと、聞く方が最適 | 理論のみ。観光の体験は嗜好のばらつきが大きく、**聞く価値がある側**（推論） |

**該当なし**（検索語：「conversational recommender user study number of questions asked before recommendation abandonment satisfaction "number of turns" preference elicitation burden empirical」「critiquing-based recommender user study interaction cycles average number of critiques decision accuracy effort Chen Pu results」）:

- **任意で使うアプリで、比較の問いの回数と離脱率の関係（曲線）を測った研究**。上の結果はいずれも謝礼つきの調査・ワーカー・実験参加者
- 観光の1日の行程で、比較の問いを入れたときの往復数・満足度への効果（19編から引き続き）

**2.2 の結論**: 比較の問いの負担は、調査票では **7〜20問まで**質を保てる（1問 10〜35秒）。したがって **1会話で2回の上限は、負担の面からは十分に安全側**であり、上限の根拠は「負担」ではなく「比較は3問目以降、絶対質問に劣る（17編 Christakopoulou）」「外部妥当性は少数の問いで頭打ち（Li ら 2022）」に置き直すのが正確である。比較の答えには約1割の誤りが入り、選ばせると人気の候補に偏る。

### 2.3 自由文から属性（嗜好の軸）に写す精度（2024年以降）

| 研究 | 課題・条件 | 数値 | 含意 |
| --- | --- | --- | --- |
| **JMultiWOZ**. Ohashi, Hirai, Iizuka, Higashinaka（名古屋大学）. LREC-COLING 2024（arXiv 2403.17319、本文確認） | **日本語**の旅行案内の対話（9都市、観光地・宿泊・飲食・買い物・タクシー・天気の6領域）。対話状態の追跡（DST）＝発話から属性（スロット）の値を埋める | **GPT-4 ゼロショット：JGA 0.31、Slot-F1 0.86**。GPT-4 少数例：JGA 0.36、Slot-F1 0.89。GPT-3.5 ゼロショット：0.16 / 0.70、少数例 0.25 / 0.82。微調整した T5-large：0.77 / 0.98。（JGA＝その時点の全スロットが完全一致した割合）。利用者との対話の評価（最大20往復）での課題達成：T5-large 75.0%、**GPT-4 57.1%**（MultiWOZ の英語版では 76.2%）、GPT-3.5 24.4%（各約40人） | 日本語でも**スロット単位ではおおむね取れる（F1 0.86〜0.89）が、全体を一度に正しく保つのは難しい（3〜4割）**。著者は「予測した状態と応答が履歴に積もり、誤りが伝播する」と分析。12編 §7.1 の「1回に2軸まで」「コードが状態を持つ」を支持 |
| **IterChat**. Wang ら（Huawei）. *Enhancing the Preference Extractor in Multi-turn Dialogues*. arXiv 2508.01739（2025-08、本文確認） | 多ターンの嗜好の取り出しを「これまでの嗜好の状態＋今回の1発話」に分解する形式。食の嗜好（Foodie）、MultiWOZ のホテル、MultiDoGO | 完全一致（EM）：**微調整した Llama-2-13B で、多ターンそのまま → IterChat 形式：Foodie 0.67→0.82、ホテル 0.47→0.82、ソフトウェア 0.50→0.97**。GPT-4 の2例提示では一貫しない（PEARL 方式で Foodie 0.32→0.50 だが、ホテルは 0.57→0.54）。注釈の時間は 28.4% 短縮 | **「状態＋1発話」の形は、学習（微調整）させる場合に明確に効く**。プロンプトだけの場合の効果は根拠が弱い。Qwen3.8-27B を微調整しない本システムでは、形の採用は妥当だが効果の大きさは未確認 |
| **CUPID**. Kim ら（KAIST・NAVER AI Lab）. COLM 2025（arXiv 2508.01674、本文確認） | 利用者と LLM の過去の会話 8セッション（人が確認した 756件）から、今の依頼に関係する文脈依存の嗜好を推す | 全件で最良の Claude 3.7 Sonnet：**適合率 49.1%・再現率 64.6%・F1 55.8%**。GPT-4o：36.6 / 52.1 / 43.0。Qwen2.5-72B：32.8 / 44.9 / 37.9。**関係するセッションだけを渡すと全モデルで 20〜30ポイント改善**（Claude 3.7 で F1 76.3、Qwen2.5-72B で 67.7）が、それでも適合率は 70% 未満 | LLM の推定は**半分以上が余計なもの**。関係する部分だけを渡すと大きく改善する。12編 §7.1 の「直前の発話だけ」「根拠の語句の照合」「推定は弱い重み」を支持 |
| **ChinaTravel**. Shao ら. ICLR 2026（arXiv 2412.13682、本文確認） | 1,154人が書いた中国国内旅行の依頼文を、制約の DSL に写す（NL2DSL）→ 記号的な探索 | 依頼文から制約を写す段階が性能の律速。DSL の型が学習時に見た型と一致する場合は **93% 一致**、見ていない組み合わせ（全体の84%）は **12%**。GPT-4o は誤りを減らそうとして制約を落とす傾向（DeepSeek-V3 より平均約2個少ない） | **軸と値を閉じた列挙にし、見たことのある型に収める**ほど正確（12編 §7.1 の「軸は列挙値に固定」を支持）。LLM は検査で弾かれると制約を落としがち → 「差分なし」との区別が要る（推論） |
| AlpsBench（19編） | 実会話からの記憶の取り出し | 抽出 F1 0.65〜0.67 | （再掲） |

**日本語の観光で、属性への写し方の精度を示したもの**: 辻本ら（NAIST・LINE ヤフー）「レビュー情報を用いた LLM による観光地比較表生成」言語処理学会第31回年次大会 P5-2, 2025-03（本文確認）は、観光地のレビューから属性とレビューの組を抽出して比較表を作るが、**抽出そのものの精度は報告していない**（比較表の評価はクラウドソーシングの5段階と Elo）。木俣ら「対話内容に基づき動的にプロンプト選択を行う対話システム」人工知能学会 SLUD 第103回, 2025-03（要旨のみ）は、要約から嗜好を推して観光地を提案するが、要旨に精度の数値は無い。

**該当なし**（検索語：「言語処理学会 年次大会 LLM 旅行 対話 ユーザの要望 嗜好 抽出 精度 評価 2024 OR 2025」「日本語 LLM 観点抽出 OR 属性抽出 レビュー 観光 OR 旅行 GPT-4 精度 F1 2024 OR 2025 論文」「travel planning LLM extract constraints preferences from natural language request into structured form accuracy evaluation 2024 2025 parsing」）:

- **日本語の自由文（旅行・観光）を、嗜好の軸に写す正解率を測った研究**（JMultiWOZ は施設の条件のスロットで、関心・雰囲気などの嗜好の軸ではない）
- 旅行の依頼文の制約抽出だけを、正解の構造と項目単位で照合した評価（検索結果に「制約抽出を分けて評価した論文」があったが、題名を特定できず未確認）

**検索結果の要約のみ（原典未確認）**: 商品の属性値の抽出で GPT-4 の平均 F1 85%（arXiv 2310.12537, 2023）、アプリのレビューからの機能抽出で GPT-4 ゼロショットが規則方式より F1 で17ポイント上（arXiv 2409.07162, 2024）。いずれも嗜好でなく商品・機能の属性。

**2.3 の結論**: 2024年以降の結果は、**「スロット単位では8〜9割取れるが、状態全体や文脈依存の嗜好を正しく保つのは3〜6割」**でそろっている。精度を上げる条件は、(1) 関係する部分だけを渡す（CUPID で +20〜30ポイント）、(2) 状態＋1発話の形（IterChat、微調整時）、(3) 閉じた語彙・見たことのある型（ChinaTravel）で、いずれも 12編 §7.1 の設計に既に入っている。**Qwen3.8-27B（または同規模のオープンモデル）での値は、今回も見つからなかった**（CUPID の Qwen2.5-72B が最も近く、F1 37.9、関係部分のみで 67.7）。

### 2.4 少数の反応での嗜好推定（ベイズ的な更新、Thompson sampling、事前分布の決め方）

| 研究 | 条件 | 数値 | 含意 |
| --- | --- | --- | --- |
| **Lee, Choi, Kang, Jang**（NAVER WEBTOON）. *LLM-Derived Priors for Thompson Sampling in Cold-Start Comment Recommendation*. arXiv 2608.03382（2026-08、本文確認） | コメントの推薦。Beta 分布の Thompson sampling。LLM でコメントの文から事前の平均 μ を作り、**疑似回数 κ** で Beta(1+round(κμ), 1+round(κ(1−μ))) に変換。性別×年代の区分ごとに事後分布を持つ。オンラインの A/B/C テスト | **κ=40 の決め方**：「コメントあたり7日間の表示回数の中央値が12、上位4分の1が約40。n 回表示後の事前の重みはおよそ κ/(κ+n)。κ=40 なら大半のコメントで事前が効き、上位4分の1に達したところで観測と同じ重みになる」。表示の累積回数の帯別の CTR の改善：**0〜9回では有意差なし**、**10〜49回で +9.51%（p<0.001）**、50〜199回で +6.72%、200回以上で +3.07%（いずれも性別の事前分布）。内容の事前分布は200回以上で −4.16% に反転 | **事前の強さは「見込める観測の数」に対して決める**（本システムの G2・G3 の κ に直接使える考え方）。事前分布は「最初の探索の代わり」ではなく「少し観測が入った後の学習を速める」。**事前分布が実際の反応とずれていると、観測が増えたところで害になる** |
| **Bendada, Salha, Bontempelli**（Deezer）. *Carousel Personalization in Music Streaming Apps with Contextual Bandits*. RecSys 2020（arXiv 2009.06546、本文確認） | 音楽アプリのカルーセル（12枠）。約97万人の模擬環境＋本番の A/B テスト（2020-02） | Beta(1,1)（一様）より、**現実に近い低い事前 Beta(1,99)** の方が良い（模擬実験、p<0.01）。**利用者を100の群に分けた「半個人化」が、最初の25回で完全な個人化を上回った**。左から順に見て途中で止まる閲覧（カスケード）を更新に入れると改善。本番でも半個人化が無作為の基準より良かった（数値は非公開） | (1) **事前の平均は楽観的にしない**（実際の採用率に近づける）。(2) 少ないデータでは**個人より群（区分）で学ぶ方が早い**。(3) **枠の位置を考慮して更新する**（見られていない枠を「不採用」と数えない）。いずれも 12編 §7.2 の記録項目（枠の位置）を支持 |
| **Zhao, Zhang, Zhao, Saberian**（Roblox）. *Dynamic Prior Thompson Sampling for Cold-Start Exploration in Recommender Systems*. arXiv 2602.00943（2026-02、要旨と冒頭を確認） | サムネイルの個人化。数百万人 | 一様な Beta(1,1) は新しい項目に50%の成功確率を与え、**基準率がずっと低い現場では弱い項目を探索しすぎる**。新しい項目が現在の首位に勝つ確率を ε に合わせる事前分布で、模擬実験で累積報酬 最大 +9.5%、本番で主指標 +0.20%、無駄な表示を 21%（相対）削減 | 同上。事前の平均を「現在の首位に勝つ確率」で決める考え方 |
| Christakopoulou ら 2016、Qiu ら、Guo & Sanner、OPEN、Evan Miller（17編・19編） | — | （再掲）OPEN では利用者が自己申告した「重要な順」は実際の嗜好のよい指標ではなかった | チップの申告を強すぎる事前にしない根拠 |

**該当なし**（検索語：「Thompson sampling field experiment small traffic informative prior from historical data cold start recommendation results few interactions empirical Bayes prior strength」「user study Bayesian preference elicitation real participants number of pairwise comparisons needed to identify preferred item converge accuracy recommendation」）:

- **実際の利用者で、数回の反応からのベイズ更新が嗜好をどれだけ当てるかを測った研究**（Qiu ら・Guo & Sanner・OPEN はいずれも模擬利用者か、図のみ）
- 小さな流量の実地実験で、事前分布の強さを経験ベイズで較正した研究

**2.4 の結論**: 少数の反応での推定について、**値を決める実務の考え方**は確認できた。(1) 事前の重みは κ/(κ+n) で、**κ は見込める観測の数と比べて決める**、(2) 事前の平均は**楽観的にせず現実の基準率に寄せる**、(3) 少ないデータでは**個人より区分で学ぶ**、(4) **事前分布の効果は最初の数回では検出できず、10〜50回の帯で最も大きい**。ただし、いずれも項目（コメント・プレイリスト）の採用率の推定で、**1人の利用者の嗜好の推定ではない**。会話の中の数回の反応での個人の嗜好推定は、今回も模擬実験の結果しかない。

### 2.5 人気の偏りの対策の実務

| 研究・事例 | 条件 | 数値 | 含意 |
| --- | --- | --- | --- |
| **Klimashevskaia, Jannach, Elahi, Trattner**. *A survey on popularity bias in recommender systems*. User Modeling and User-Adapted Interaction, 2024（arXiv 2308.01118、本文確認） | 人気の偏りの研究の調査 | 研究は**ほぼすべてオフライン実験**。利用者実験は4件（すべて2015年以前）、実地試験は1件。**最も多く使われる指標は ARP（平均推薦人気度）と Gini 係数**、次いでカタログ被覆率、APLT（長い尾の項目の割合）。**計算上の指標は利用者の感じ方と一致しないことが多い**（Ferwerda ら・Lesota ら 2023）。長い尾に寄せると、利用者の感じる関連性がすぐ下がる研究がある（Lee & Lee 2015 で関連性の平均 3.8→3.3、5段階） | 監視の指標は Gini・上位N件の提示の割合・被覆率で足りる。ただし**利用者に「ありきたりか」を聞く方が直接的** |
| 同調査が紹介する **Cremonesi ら 2014**（ホテルの推薦と予約の模擬サイト） | 382人、6群。人気順・2つの推薦方式 × 閑散期（全ホテルが空いている）／繁忙期（人気のホテルは満室） | **閑散期は、個人化しない人気順の推薦が満足度最高**。繁忙期は混合方式が最高 | **人気の偏りは常に悪いわけではない**。観光では空き・混雑の条件で変わる。鳥海山では繁忙期（紅葉・夏山）の混雑だけが問題になりうる（推論） |
| 同調査が紹介する **Klimashevskaia ら 2023**（映画配信の実地 A/B テスト、数か月） | 人気度で較正する並べ替え（CP） | CTR を下げずに、より多様な視聴を促した（数値は本調査で未確認） | 較正型の補正は実地で害が無かった例 |
| **Lacic ら**. *What Drives Readership?* arXiv 2111.14467（2021〜2022、本文確認） | オーストリアのニュースサイト DiePresse。2週間（2020-10〜11）。匿名の利用者 1,182,912人（交通の89%）、購読者 15,910人 | 人気順の推薦から内容ベースの個人化に替えると、**匿名の利用者の閲読の人気分布の歪度・尖度が下がった**（より偏らない）。期間中の大事件で消費が大きく動いた | **偏りの監視を「分布の形（歪度など）の日ごとの推移」で行った実例**。外部の出来事（観光では天気・道路の閉鎖）で集計が動くことに注意 |
| **Merinov & Ricci**. *Positive-Sum Impact of Multistakeholder Recommender Systems for Urban Tourism Promotion and User Utility*. RecSys 2024（要旨のみ） | 3つの観光都市の記録を使った模擬実験。観光客の「街の知識の少なさ」をモデル化 | 人気でない場所を推す推薦で、観光客の効用を上げつつ人気の場所の訪問者を減らせる（正の和）。**ただし推しが少なすぎても多すぎても、観光地と観光客の双方に悪い**。数値は未確認 | ±の幅には「ちょうどよい範囲」があることを示すが、値は示されていない |
| **Abdollahpouri, Burke, Mobasher**. *Managing Popularity Bias in Recommender Systems with Personalized Re-ranking*. FLAIRS 2019（arXiv 1901.07555、本文確認） | xQuAD による並べ替え。λ で長い尾の重みを調整 | λ を上げると長い尾の露出が増え、順位の精度が少し下がる（数値は図のみ）。**利用者ごとの長い尾への関心に合わせて推す量を変える** | 補正の幅は全員一律より、利用者の反応（「好みの外」の枠を採用したか）で変える方がよい（推論） |
| Airbnb Experiences（2.1） | 上位8件のカテゴリの多様性の強制 | 全体の予約 +2.3% | 多様性の規則が成果を下げなかった実運用の例 |
| Peska & Vojtas（2.1） | 小規模旅行サイト | 新規性の高すぎる手法が最悪 | 初めての利用者には推しすぎない |

**該当なし**（検索語：「tourism recommender overtourism popularity bias re-ranking simulation Ricci Merinov Massimo sustainable "tourist" results crowding less popular POIs」）:

- **小規模（数十〜数百件）の推薦で、人気の偏りを監視・補正した運用例**。確認できた実地例はニュース（100万人超）と映画配信で、観光は模擬実験だけ
- 観光地の補正の幅を数値で示した研究（Merinov & Ricci の本文は ACM の PDF が取得できず、未確認）

**参考（数値は検索結果の要約のみ）**: Drápela（2025、Mendel University Press）は、GPT 系のモデルにチェコの地域の旅行先を勧めさせると、既に過剰観光の問題を抱える定番の場所に強く偏り、知られていない場所はほとんど勧められなかったと報告（モデル名・件数は未確認）。

**2.5 の結論**: 人気の偏りの補正は、**実地で害が無かった例（映画配信の較正、Airbnb の多様性）**と、**推しすぎると悪い例（Peska の新規性、Merinov & Ricci の模擬）**の両方がある。補正の幅の数値はどこにも無い。監視の指標は Gini・ARP・被覆率が標準で、分布の形を日ごとに追った実例（Lacic）がある。

---

## 3. 12編の［仮説］への具体的な提案

各提案に、根拠（2章）と、根拠から値を導いた手順を書く。**値そのものに直接の根拠が無いものは［仮説］のまま**とし、評価（E3・E4）で決める。

### 3.1 確からしさの初期値（19編 4.1(1)：チップ＝4、自由文の推定＝1、反応1回＝1）

**提案：値は「入力の信頼度」と「1会話で見込める反応の数」から決める。現行の 4 / 1 / 1 は、チップが強すぎる可能性がある。**

| 入力 | 信頼度の根拠 | 提案する重み（疑似回数） |
| --- | --- | --- |
| 反応（「外す」＋理由のチップ、採用） | 二択の回答の正答は約95%（Zou ら 2020）、比較の誤りは約10%（Lin ら 2022） | **1**（基準） |
| チップで選んだ関心（最初の前提の行） | 回答としての誤りは少ないが、**自己申告の「重要さ」は実際の嗜好のよい指標でない**（OPEN） | **2**［仮説：3.1 の計算から］ |
| LLM が自由文から推した差分 | 適合率 50% 未満（CUPID、最良でも 49.1%）、抽出 F1 0.65 前後（AlpsBench） | **0.5**（「弱い」）〜**1**（「強い」かつ根拠の語句が実在） |
| 比較の問い（A と B） | 誤り約10%、人気の側を選びやすい（Graus & Willemsen） | 選ばれた側 **+1**、選ばれなかった側 **−0.5**（19編 4.1(3) を維持） |

- **導き方**（本調査の計算）：NAVER WEBTOON の考え方（事前の重み ≈ κ/(κ+n)）を1人の会話に当てはめる。1会話で同じ関心に向く反応は、3枠×数回の提示で**多くて2〜4回**と見込む（この回数は本システムの記録が無いので仮定）。
  - チップ＝4 のとき：逆向きの反応が4回続いて、ようやく半分。**1会話の中ではチップの選択がほぼ覆らない**
  - チップ＝2 のとき：逆向きの反応2回で半分。「選んだけれど、実際の候補を見たら違った」を1会話の中で反映できる
  - OPEN の結果（自己申告は当てにならない）と合わせると、**2 の方が根拠と整合する**。ただし「選んだのに勝手に変わった」と感じさせる危険があるため、`confirmed` の軸を逆向きに動かすときは 12編 §7.1 の「1回だけ確認」を必ず通す
- **事前の平均**は楽観的にしない（Deezer・Roblox）：関心タグの初期値（`unknown`）は 0（どちらでもない）とし、専門家の既定値（`f_season`・`f_unique`）を「事前の平均」として使う。12編 §6.3 の現行の扱いと同じ
- **評価での決め方**：E3 で、チップの重み {1, 2, 4} × 推定の重み {0.5, 1} を、規則で作る模擬利用者（「チップでは湿原を選んだが、実際には神社を採用し続ける」型を含む）に当てて、採用までの往復数と「意図しない変化」の回数を比べる

### 3.2 比較を出す条件と回数（12編 §7.1：上位2つが拮抗し確からしさが低いとき、1会話で2回まで）

**提案：回数の上限は2回のまま。理由を「負担」から「情報の価値」に書き換え、止める条件を1つ足す。**

- **回数の上限 2回**：維持。根拠を次のとおり直す
  - 負担の面では、謝礼つきの調査で 7〜20問まで質が保たれ（Johnson & Orme、Bansak ら、Li ら）、1回 10秒前後（Lin ら）。**2回は負担の上限ではない**
  - 上限の根拠は、(a) 比較は2問目までは絶対質問と同程度だが、3問目以降は劣る（Christakopoulou）、(b) 外部妥当性は少数の問いで頭打ち（Li ら 2022）、(c) 任意のアプリでは答えにくい問いが離脱を生む（Rashid ら 2002 で14%が離脱。17編）
- **出す条件**：19編 4.1(3) の数値（平均の差 0.5 未満、`n` 2 未満）は**根拠なし［仮説］のまま**。代わりに、根拠のある形の条件を先に置く
  - **答えによってプランが変わるときだけ出す**（Guo & Sanner の情報価値。比較の一方は今の案）。B を選んだら実際に枠の中身が入れ替わることを、コードで事前に確かめる
  - 比較の両候補は、**利用者が知らなくても判断できる**説明（写真・所要時間・一言）をつける（Graus & Willemsen：知っている方・人気の方を選びやすい。予告編で緩和）
- **止める条件（追加）**：「どちらでもよい」が1回出たら、その会話では比較を出さない（Johnson & Orme：問いが進むと「どれも選ばない」が増える＝疲れ・無関心の兆候、推論）
- **比較の結果を全体の層の集計に入れない**（推論。選択型は人気の候補に偏るため、Graus & Willemsen）。個人の層の更新にだけ使う

### 3.3 段階を上げる基準（12編 §7.2：G1 記録だけ → G2 人の確認つき → G3 上限つき自動）

**提案：「会話数」ではなく「区分ごとの提示回数」で決め、事前の強さ κ を同じ数字に結びつける。**

| 段階 | 上げる基準（提案） | 根拠 |
| --- | --- | --- |
| G1 → G2 | 集計する区分（関心タグ×季節など）の**提示回数が、その区分の事前の強さ κ に達した区分から**、人の確認つきで既定値を見直す | NAVER WEBTOON：κ/(κ+n) で、n＝κ のとき観測と事前が同じ重み。「上位4分の1の区分が κ に届く」ように κ を決めた |
| κ の決め方 | **κ ＝ 見直しの周期（例：月1回）の間に、区分あたりで見込める提示回数の上位4分の1**。記録が無い v1 の間は 19編の 20 を仮置き | 同上（コメントの7日間の表示回数の上位4分の1 ≈ 40 → κ＝40） |
| G2 → G3 | **体験ごとの提示が 50回を超えたものだけ**、上限つきで自動反映する。それ未満は G2（属性ごとの集計）のまま | NAVER WEBTOON：事前の効果が有意になったのは表示 10〜49回の帯から、0〜9回では検出できない。19編 3.4：p=0.5 で ±15ポイントに 約43回 |
| G3 の効果の確認 | 自動反映の前後を比べるには、採用率 30% → 36%（相対 +20%）の差を検出するのに **1群あたり約960回の提示**が要る（本調査の計算：有意水準5%・検出力80%、p₁=0.30・p₂=0.36 は仮定）。これに届かない間は「効果あり」と判断しない | Booking.com の A/B テストは1群 約1.3万人、Peska は 4,287人でも差の検出が難しかった |
| 区分の数 | 少ないデータでは、**個人より区分で学ぶ方が早い**（Deezer の100群）。ただし区分を細かくしすぎない。12編の「雨の日」「子ども連れ」の2区分から始める案は維持［仮説］ | Deezer、Booking.com（文脈の分類） |
| 記録が無い間 | 19編の G1 のとおり記録だけ。加えて、**同点の候補の並びを日ごとに無作為化**して、位置の偏りの無い記録を集める（推論） | Airbnb の第0段（毎日の無作為な並べ替えで記録を集めた） |

### 3.4 補正の幅（12編 §7.2：±0.1）

**提案：幅の値は根拠が無く［仮説］のまま。ただし「幅」を固定値でなく監視と結びつけ、両側で止める。**

- **値**：±0.1 を v2 の初期値として維持［仮説］。補正の幅を数値で示した研究は見つからなかった（Merinov & Ricci は「少なすぎても多すぎても悪い」とだけ言い、値は未確認）
- **止める条件（両側）**（推論。根拠は 2.5）
  - **採用率が下がったら幅を縮める**：補正の後、全体の採用率（提示あたり）が補正前の 95% 信頼区間の下限を下回ったら、幅を半分にする（Steck・Cremonesi・Lee & Lee：長い尾に寄せると関連性がすぐ下がる。Peska：初心者は新規性に弱い）
  - **集中度が上がったら幅を広げない**：上位10件（76件の約13%）の提示の割合と、提示回数の Gini 係数を月ごとに記録し、補正の後に上がっていたら自動反映を止めて人が見る（Klimashevskaia の調査：Gini・ARP が標準の指標。Lacic：分布の形を日ごとに追跡）
- **季節で分ける**：補正は季節の区分ごとに別に持つ。閑散期は人気の体験に寄っても満足度は下がらない（Cremonesi ら 2014）。混雑が問題になるのは繁忙期だけ（推論）
- **利用者の感じ方を測る**：計算上の偏りの指標は利用者の感じ方と一致しないことが多い（Ferwerda ら・Lesota ら）。12編 §7.7 の利用者実験に「ありきたりだと感じたか」の1問を入れる

### 3.5 その他の小さな提案

- **12編 §7.2 の「観光での運用例」の行を書き換える**：「体験（Airbnb Experiences）・旅行（Booking.com、チェコの旅行代理店）で反応から学習して効果を示した例はある。いずれも1回きり・未ログインの利用者には個人の履歴を使わず、体験側の比率と文脈で並べている。地方・小規模・日本の例は見つからない」
- **12編 §7.1 の LLM の欄に根拠を足す**：CUPID（適合率 50% 未満、関係部分だけで +20〜30ポイント）、JMultiWOZ（日本語、GPT-4 の Slot-F1 0.86〜0.89・完全一致 0.31〜0.36）、IterChat（状態＋1発話）、ChinaTravel（見た型 93%・見ない型 12%）
- **全体の層の「採用率」は「期待の効用」である**ことを注記する（Hofschen ら）。訪問後の満足は別に測らないと分からない

---

## 4. 残った未調査

**WebSearch の上限（セッション全体 200回）に、本調査の19回目で達した**ため、次は調べていない、または途中で止めた。

| 項目 | 状態 |
| --- | --- |
| 日本の観光サイト・観光アプリ・自治体／DMO で、反応から推薦を学習して効果を示した例 | 3回の検索で**該当なし**。追加の言い換え（「観光アプリ おすすめ機能 利用ログ 反映 改善 効果 実証 自治体 DMO」）の検索は上限で実行できず**未調査** |
| 観光情報学会誌（J-STAGE）の論文 | **未調査**（J-STAGE を直接検索していない） |
| Amap（高徳地図）の「近くの POI」の A/B テスト（CTR +1.09%） | 原典を特定できず**未確認** |
| Airbnb Experiences の第0段（無作為の並べ替え）の期間・件数 | ブログに記載なし。**未確認** |
| 任意で使うアプリでの、比較の問いの回数と離脱率の関係 | **該当なし**（2.2 の検索語） |
| Graus & Willemsen RecSys 2015（選択型の聞き出しの負担・満足の数値） | 本文を取得できず**未確認**（後続論文の要約のみ） |
| Chen & Pu の critiquing の利用者実験の、1人あたりの往復数 | 要旨のみで数値は**未確認** |
| 日本語の自由文（観光・旅行）を嗜好の軸に写す正解率 | **該当なし**（2.3 の検索語） |
| Qwen3.8-27B（または同規模のオープンモデル）での嗜好の取り出しの精度 | **未確認**（最も近いのは CUPID の Qwen2.5-72B） |
| 実際の利用者での、数回の反応からのベイズ更新の精度 | **該当なし**（2.4 の検索語） |
| 小規模（数十〜数百件）の推薦での人気の偏りの監視・補正の運用例 | **該当なし**（2.5 の検索語） |
| Merinov & Ricci（RecSys 2024）の補正の幅の数値、対象の3都市 | ACM の PDF が取得できず**未確認** |
| Klimashevskaia ら 2023（較正の実地 A/B テスト）の数値 | 調査論文での二次確認のみ。**未確認** |
| Drápela 2025 の件数・モデル名 | **未確認** |
| 12編 §7.8 のうち研究以外の項目（利用者の声、海外メディア、海外サービス、自然公園） | 本調査の範囲外 |

---

## 5. 参考文献

| # | 書誌 | 年月・会場 | URL | 確認の範囲 |
| --- | --- | --- | --- | --- |
| 1 | Grbovic, M., Wu, E., Liu, P., Tan, C. H., Wu, L., Yu, B., Tian, A. Machine Learning-Powered Search Ranking of Airbnb Experiences | Airbnb Engineering & Data Science（Medium）, 2019-02-05 | https://medium.com/airbnb-engineering/machine-learning-powered-search-ranking-of-airbnb-experiences-110b4b1a0789 | 本文（Wayback Machine の保存版） |
| 2 | Kiseleva, J., Mueller, M. J. I., Bernardi, L., Davis, C., Kovacek, I., Einarsen, M. S., Kamps, J., Tuzhilin, A., Hiemstra, D. Beyond Movie Recommendations: Solving the Continuous Cold Start Problem in E-commerce Recommendations | arXiv 2016-07 | https://arxiv.org/abs/1607.07904 | 本文（PDF） |
| 3 | Peska, L., Vojtas, P. Off-line vs. On-line Evaluation of Recommender Systems in Small E-commerce | ACM Hypertext 2020（arXiv v3 2020-06） | https://arxiv.org/abs/1809.03186 | 本文（PDF） |
| 4 | Bellogín, A., Dietz, L. W., Ricci, F., Sánchez, P. Point of Interest Recommendation: Pitfalls and Viable Solutions | arXiv 2025-07 | https://arxiv.org/abs/2507.13725 | 本文（PDF） |
| 5 | Modsching, M., Kramer, R., ten Hagen, K., Gretzel, U. Effectiveness of Mobile Recommender Systems for Tourist Destinations: A User Evaluation | IEEE IDAACS 2007（2007-09） | https://doi.org/10.1109/IDAACS.2007.4488505 | 書誌（Crossref）。数値は検索結果の要約のみ |
| 6 | Johnson, R. M., Orme, B. K. How Many Questions Should You Ask in Choice-Based Conjoint Studies? | Sawtooth Software Research Paper Series, 1996（ART Forum） | https://content.sawtoothsoftware.com/assets/a24654f4-0553-4484-9c90-46a5899e8d57 | 本文（PDF） |
| 7 | Hess, S., Hensher, D. A., Daly, A. Not bored yet – Revisiting respondent fatigue in stated choice experiments | Transportation Research Part A 46(3): 626–644, 2012 | https://eprints.whiterose.ac.uk/id/eprint/77188/11/hesss8pdf.pdf | 本文（PDF の前半と結論） |
| 8 | Bansak, K., Hainmueller, J., Hopkins, D. J., Yamamoto, T. The Number of Choice Tasks and Survey Satisficing in Conjoint Experiments | Political Analysis, 2018-01 | https://doi.org/10.1017/pan.2017.40 | 要旨（Crossref） |
| 9 | Li, Y., Krefeld-Schwalb, A., Wall, D. G., Johnson, E. J., Toubia, O., Bartels, D. M. The More You Ask, the Less You Get: When Additional Questions Hurt External Validity | Journal of Marketing Research 59(5): 963–982, 2022 | https://doi.org/10.1177/00222437211073581 | 要旨と序論（PDF） |
| 10 | Zou, J., Chen, Y., Kanoulas, E. Towards Question-based Recommender Systems | SIGIR 2020 | https://arxiv.org/abs/2005.14255 | 本文（PDF の利用者実験の節） |
| 11 | Lin, Z. J., Astudillo, R., Frazier, P. I., Bakshy, E. Preference Exploration for Efficient Bayesian Optimization with Multiple Outcomes | AISTATS 2022（arXiv 2022-03） | https://arxiv.org/abs/2203.11382 | 本文（PDF の付録の該当節） |
| 12 | Graus, M. P., Willemsen, M. C. Can Trailers Help to Alleviate Popularity Bias in Choice-Based Preference Elicitation? | RecSys 2016 Workshop（CEUR-WS Vol-1679） | https://ceur-ws.org/Vol-1679/paper4.pdf | 本文（PDF） |
| 13 | Li, X., Sun, R., Akella, A., Konstan, J. A. Large Language Models as Conversational Movie Recommenders: A User Study | arXiv 2024-04 | https://arxiv.org/abs/2404.19093 | 本文（PDF の該当節） |
| 14 | Kumar, A., Manshadi, V., Tumu, A. How Much Should a Conversational Recommender System Converse? | Cowles Foundation Discussion Paper No. 2545, 2026-07 | https://cowles.yale.edu/sites/default/files/2026-07/d2545.pdf | 本文の冒頭（要旨・序論・モデルの定義） |
| 15 | Ohashi, A., Hirai, R., Iizuka, S., Higashinaka, R. JMultiWOZ: A Large-Scale Japanese Multi-Domain Task-Oriented Dialogue Dataset | LREC-COLING 2024（arXiv 2024-03） | https://arxiv.org/abs/2403.17319 | 本文（PDF） |
| 16 | Wang, C., Liu, Z., Tang, P., Zhang, M., Dai, Q., Zhu, Y. Enhancing the Preference Extractor in Multi-turn Dialogues: From Annotating Disasters to Accurate Preference Extraction（IterChat） | arXiv 2025-08 | https://arxiv.org/abs/2508.01739 | 本文（PDF） |
| 17 | Kim, T. S., Lee, Y., Park, Y., Kim, J., Kim, Y.-H., Kim, J. CUPID: Evaluating Personalized and Contextualized Alignment of LLMs from Interactions | COLM 2025（arXiv 2025-08） | https://arxiv.org/abs/2508.01674 | 本文（PDF の表1と本文） |
| 18 | Shao, J. et al. ChinaTravel: An Open-Ended Travel Planning Benchmark with Compositional Constraint Validation for Language Agents | ICLR 2026（arXiv 2024-12） | https://arxiv.org/abs/2412.13682 | 本文（PDF の該当節）。著者は第1著者のみ記載（検索結果の表記 shao2026） |
| 19 | 辻本陵, 坪内孝太, 山下達雄, 松田裕貴, 諏訪博彦, 大内啓樹. レビュー情報を用いた LLM による観光地比較表生成 | 言語処理学会 第31回年次大会 P5-2, 2025-03 | https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/P5-2.pdf | 本文（PDF） |
| 20 | 木俣望, オウシュウケツ, 富田佳紀, 畠山陽喜, 前田英作. 対話内容に基づき動的にプロンプト選択を行う対話システム | 人工知能学会 言語・音声理解と対話処理研究会 第103回, 2025-03 | https://www.jstage.jst.go.jp/article/jsaislud/103/0/103_56/_article/-char/ja | 要旨のみ |
| 21 | Lee, E., Choi, O., Kang, B., Jang, T. LLM-Derived Priors for Thompson Sampling in Cold-Start Comment Recommendation | arXiv 2026-08 | https://arxiv.org/abs/2608.03382 | 本文（PDF の該当節） |
| 22 | Bendada, W., Salha, G., Bontempelli, T. Carousel Personalization in Music Streaming Apps with Contextual Bandits | RecSys 2020（arXiv 2020-09） | https://arxiv.org/abs/2009.06546 | 本文（PDF） |
| 23 | Zhao, Z., Zhang, D., Zhao, E., Saberian, E. Dynamic Prior Thompson Sampling for Cold-Start Exploration in Recommender Systems | arXiv 2026-02 | https://arxiv.org/abs/2602.00943 | 要旨と序論（PDF） |
| 24 | Klimashevskaia, A., Jannach, D., Elahi, M., Trattner, C. A survey on popularity bias in recommender systems | User Modeling and User-Adapted Interaction, 2024 | https://doi.org/10.1007/s11257-024-09406-0（arXiv 2308.01118） | 本文（PDF の評価方法の節） |
| 25 | Lacic, E., Fadljevic, L., Weissenboeck, F., Lindstaedt, S., Kowald, D. What Drives Readership? An Online Study on User Interface Types and Popularity Bias Mitigation in News Article Recommendations | arXiv 2021-11（v2 2022-05） | https://arxiv.org/abs/2111.14467 | 本文（PDF） |
| 26 | Merinov, P., Ricci, F. Positive-Sum Impact of Multistakeholder Recommender Systems for Urban Tourism Promotion and User Utility | RecSys 2024（2024-10）, pp. 939–944 | https://doi.org/10.1145/3640457.3688173 | 要旨のみ（ボルツァーノ自由大学のリポジトリ） |
| 27 | Abdollahpouri, H., Burke, R., Mobasher, B. Managing Popularity Bias in Recommender Systems with Personalized Re-ranking | FLAIRS 2019（arXiv 2019-01） | https://arxiv.org/abs/1901.07555 | 本文（PDF。数値は図のみ） |
| 28 | Drápela, E. The Algorithm Effect: How AI-Driven Travel Planning Fuels Overtourism | Mendel University Press, 2025, pp. 272–276 | https://doi.org/10.11118/978-80-7701-025-2-0272 | 書誌と要旨（数値なし） |
| 29 | Cremonesi, P. ら（2014、ホテルの推薦の利用者実験）／ Klimashevskaia, A. ら（2023、較正の実地 A/B テスト）／ Hofschen, Massimo, Ricci（UMAP 2023）／ Lee & Lee（2015）／ Ferwerda ら・Lesota ら（2023） | — | — | いずれも #24・#4 の中での二次確認。原典は未確認 |

19編・17編で確認済みの文献（Christakopoulou ら、Rashid ら、Zou ら CIKM 2020、Guo & Sanner、OPEN、Qiu ら、AlpsBench、Evan Miller など）は、各編の参考文献を参照。
