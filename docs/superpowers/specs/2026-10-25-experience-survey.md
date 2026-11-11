# 体験ベースの提案 — 枠組みの精度サーベイ（4E・MTE ほか）

- 作成日: 2026-10-25
- 問い（研究者）: 「どちらが精度が出ますか？また、その部分最新で精度の高い方を採用したいです。サーベイしてください。」
- 対象: Pine & Gilmore の4領域（4E。Oh, Fiore & Jeoung 2007 の尺度）と、Kim, Ritchie & McCormick の記憶に残る観光体験（MTE。2012）の7次元。ほかの枠組みも含めた
- 方法: Web 検索で候補を探し、DOI は Crossref API で書誌を確かめた（本書の DOI はすべて確認済み）。本文を開けず要旨や二次情報だけで確かめたものは「要旨のみ」「二次」と書いた
- 設計への落とし込みは `2026-10-25-experience-based-design.md`

---

## 1. 結論（先に）

1. **4E と MTE を比べた研究（同じ標本で両方を測って予測力を比べたもの）は見つからなかった。メタ分析もどちらにも見つからなかった。**したがって「どちらが精度が高いか」に、数値で答えられる根拠はない。以下は個別研究の傾向からの判断である（確信度：中〜低）
2. **(A) 満足・記憶・再訪意向の説明力**では、MTE の方がやや強く出る傾向がある。ただし MTE の次元は結果（楽しかった・意味があった）に近い心理状態を測るので、結果と相関しやすいのは当然でもある。7次元の構造は場所が変わると再現しない（4〜5次元しか出ない）ことが繰り返し報告され、レビューは「注意して使え」と勧める
3. **(B) 推薦・照合への使いやすさ**では、4E の方が向く。4E は「体験の中身（眺める・学ぶ・楽しませてもらう・没入する）」を表すので、体験データに付けられる。MTE の「快楽・意味・関与」は訪問者の心の結果で、体験に事前に付けられない
4. **最新で最もよく作られた枠組みは、Packer & Ballantyne の訪問体験の10側面（2016）と、それを15次元のチェックリストにした DoVE（2018、2025年に改訂）である。**公園・動物園・博物館など「訪問先」向けに作られ、自然公園に必要な「回復（ひと息つく）」「身体」「感覚」「精神性」を含む。ただし観光の満足・再訪を予測した実証はまだ少ない
5. **採用案：一つに決めず、役割で分ける。**
   - 聞く・タグを付ける・1日を組む（B の用途）→ 4E と DoVE を下敷きにした **6つの体験価値**
   - 効果を測る（A の用途）→ **MTE の短縮版（計画時は「期待」、訪問後は「実際」）＋ミスマッチ＋解説の質**
   - 確信度：中。理由は §4。不確かな点は §5

## 2. 「精度」の2つの意味

| | (A) 測定・予測の精度 | (B) 推薦・照合の精度 |
| --- | --- | --- |
| 問い | その次元で測ると、満足・記憶・再訪・推奨をよく説明できるか。尺度は信頼でき、別の国・場所でも同じ構造が出るか | 短い会話で訪問者から聞き出せるか。体験データに一致して付けられるか（人どうし・人と LLM の一致）。使うと推薦の当たりが良くなるか |
| 証拠の種類 | 尺度開発、確認的因子分析、構造方程式、交差文化の検証、メタ分析 | 推薦システムの利用者実験、注釈の一致率、LLM 旅行計画のベンチマーク |

## 3. 枠組みの比較表

| 枠組み（年） | 次元 | (A) の証拠 | (B) の証拠 | 自然公園への合い方 | 限界 |
| --- | --- | --- | --- | --- | --- |
| **4E**（Pine & Gilmore 1999）／尺度 Oh, Fiore & Jeoung 2007 | 教育・娯楽・審美・脱日常（能動/受動 × 吸収/没入の2軸） | 民宿客で4領域の構造と法則的妥当性を確認。結果の予測では審美が主 [1]。クルーズで4領域すべてが記憶を説明、審美が最大 [2]。ワイン観光（n=970）で審美が記憶と忠誠の主な予測因、教育は小さい [3]。地下観光地では4領域とも再訪を予測せず [4]。領域の効きは文脈で変わる [5] | 体験の「中身」の分類なので、体験データに付けやすい。Airbnb 体験の口コミで教育・脱日常・娯楽への感情が推奨を説明 [6]（口コミのテキスト分析。推薦システムの評価ではない） | 仏の保護公園（n=500）で4領域のうち3つが覚醒と記憶に関係。著者は Oh 尺度の項目数と探索的因子分析を批判し、低覚醒の「日常的な」体験への拡張を提案 [7] | どの領域が効くかが研究ごとに逆転する。「回復（ひと息）」と「人とのつながり」の次元がない。メタ分析なし（見つからず） |
| **MTE**（Kim, Ritchie & McCormick 2012）[8] | 快楽・リフレッシュ・地元文化・意味・知識・関与・新奇性（24項目） | 開発時に内的一貫性と構成概念妥当性を確認（米国の大学生）。台湾で7次元を再確認 [9]。ただし別の場所では再現が弱い：サルデーニャ（n=343）で効いたのは4次元 [10]、フィンランドの動物園・博物館（n=314）で行動意図に効いたのは4次元 [11]。日本（中国地方、n=1,000）で7次元すべてが再訪意向と相関、リフレッシュ r=.699・快楽 r=.694 が最大 [12]。日本の大学生（n=194）では新奇性と地元文化が行動意図に負 [13]（要旨のみ） | 快楽・意味・関与は訪問後の心の状態で、体験に事前に付けられない。知識・地元文化・新奇性・リフレッシュは体験側の性質として近似できる | 自然体験向けの拡張モデル（国立公園訪問者）では、新奇性・体験の場・共創・没入が記憶に残る体験を作り、場所への愛着と環境配慮行動につながる [14] | レビュー（2022）は、地域の偏り、負の体験の軽視、量的手法への偏りを指摘し、MTE 尺度は注意して使うよう勧める [15]。結果に近い概念を測るので、満足・再訪との相関が高く出やすい |
| **訪問体験の10側面**（Packer & Ballantyne 2016）[16] → **DoVE チェックリスト**（2018 [17]、2025 改訂 [18]） | 身体・感覚・認知・感情・快楽・回復・内省・変容・精神・関係の10側面 → 15次元（身体活動・興奮・美的鑑賞・安らぎ・一体感・精神的関与・注意・魅了・特権・共感・内省的関与・つながり・自律・成長・緊張）[19] | 文献レビューから作った包括モデル。DoVE は形容詞にチェックする形式で、評定尺度より多くの次元を短時間で測れる（2018）。2025 年に改訂。満足・再訪を予測した観光の実証は今回見つからなかった | **回答が軽い**（形容詞を選ぶだけ）ので、短い会話での聞き取りに転用しやすい。視覚障害者の博物館体験の分析では10側面で足りず、15次元で覆えた [19] | 公園・動物園・博物館など「訪問先」向けに作られ、自然公園に要る回復・身体・感覚・精神性を含む。最も合う | 新しく、追試が少ない。15次元は会話で聞くには多い |
| **自然・野生生物体験の記憶**（Ballantyne, Packer ほか 2011） | 感覚の印象・感情・内省・行動（二次。本文未確認） | 野生生物観光で、内省的な関与（認知と感情の処理）が短期・長期の環境学習と関係 [20] | 解説の設計（何に気づかせるか）の指針になる | 高い | 推薦の次元ではなく、解説の設計原理 |
| **変容的旅行体験尺度 TTES**（Soulard ほか 2021）[21] | 地元の人と文化・自信・揺さぶり（disorienting dilemma）・喜び | 尺度開発の手順に沿って作られた | — | 低い。長い旅や自己変容が前提で、日帰りに合わない | 日帰りの1日で「変容」は測りにくい |
| **解説の TORE**（Ham 2013）／国立公園の実証（Stern & Powell 2013）[22] | 主題がある・関係づける・整理されている・楽しい | 米国 NPS の24公園・376プログラム・3,427人で、主題の明確さなど15の特徴が満足・体験の評価・行動意図と関係。モデルの説明率は R²=10〜27% [22] | 「体験をどう説明するか」の評価基準として、専門家の盲検評価に使える | 高い（公園の解説の標準） | 対面の解説の研究で、文章の提案に直接当てはまるかは未検証 |
| **7因子の旅行者タイプ**（Neidhardt ほか 2014 [23]／Sertkan ほか 2020 [24]） | 太陽とのんびり・知識と旅・独立と歴史・文化と贅沢・社交とスポーツ・行動と楽しさ・自然と回復 | ビッグファイブと旅行者役割から導出 | **推薦システムで実際に使われた**唯一の体験系の次元。写真で推定し、利用者が直せる形で使われた。約9割の利用者が推定の少なくとも1因子を手で直した（17編で既出） | 中。「自然と回復」が1因子にまとまっていて、自然公園の中を区別できない | 目的地選びの次元で、1つの公園の中の体験を分けるには粗い |

### 3.1 推薦・LLM 側の証拠（B）

- **体験の次元を推薦に使って当たりが良くなったことを示した研究は、4E・MTE ともに見つからなかった。**体験系の次元を推薦で使った実例は 7因子モデル [23][24] だけ
- LLM の旅行計画は、条件を全部守るのがまだ難しい：TravelPlanner で GPT-4 の成功率 0.6%（Xie ほか, ICML 2024, arXiv:2402.01622）。実在の旅程 約4,000件と比べた TripTailor では、最新の LLM でも人の水準に届いたのは 10% 未満（Shen ほか, ACL 2025 Findings, arXiv:2508.01432）。個人の嗜好を扱うベンチマークは TripTailor・TripCraft（arXiv:2502.20508）・TripScore（arXiv:2510.09011。旅行の専門家203人で較正）などに分かれ、共通の基準はまだない
- ChatGPT の旅程の誤り（作り話）は、正確さの評価を下げ、有用感・信頼を通じて「その計画に従う意図」を下げる（Rejón-Guardia ほか 2026, J. Consumer Behaviour, doi:10.1002/cb.70105。実験 n=1,004 と 241）。**体験の比較でも、正確さと実行可能性を必ず一緒に測る**必要がある
- 自由文で嗜好を受け取る方式は、コールドスタートで項目評価と同程度の推薦精度が出た（Sanner ほか, RecSys 2023, doi:10.1145/3604915.3608845）。LLM で次の質問を選ぶ聞き出しは、LLM にそのまま聞かせるより効率がよい（Austin ほか, RecSys 2024, doi:10.1145/3640457.3688142）
- LLM による注釈：ツイート等の分類で ChatGPT が群衆作業者より正確で一致率も高い（Gilardi ほか, PNAS 2023, doi:10.1073/pnas.2305016120）。一方、ホテル口コミの観点別分類では、LLM どうしの一致は高いが、専門家との一致は「中程度〜弱い」。曖昧なものを「中立」に寄せる偏りがあり、1件ずつ聞く方がまとめて聞くより人に近い（Voutsa ほか, AI 2025, doi:10.3390/ai6080178）。プロンプトを固めてから、人が付けた正解と比べて検証すること（Törnberg, Sociologica 2024, arXiv:2402.05129）

### 3.2 自然公園・日本についての補足

- 保護公園では「高揚」より「低覚醒の落ち着いた体験」が多く、4E をそのまま当てると合わない部分がある [7]
- 日本の大規模調査 [12] でリフレッシュと快楽が再訪意向と最も強く相関した。自然公園の日帰りでは「ひと息つく」次元が欠かせない根拠になる。4E にはこの次元がない
- 日本の観光地で 4E 尺度を検証した研究は、今回の検索では見つからなかった

## 4. 判断の理由

1. **(A) は MTE がやや有利だが、決定的ではない。**MTE は再訪意向と r≈.6〜.7 で相関する [12]。4E は領域ごとの効きが研究で逆転し、再訪を予測しない例もある [4]。ただし MTE の構造は場所で変わり [10][11]、「7次元を固定して使う」こと自体に疑問が出ている [15]
2. **(B) は 4E・DoVE 系が有利。**推薦では「体験に付けられる性質」と「訪問者に聞ける言葉」が同じ次元でなければ照合できない。MTE の快楽・意味・関与は体験に付けられない
3. **自然公園には、4E にも MTE にもない次元が要る。**回復（ひと息つく）は MTE のリフレッシュと DoVE の安らぎにあるが 4E にない。身体（歩く・登る）は DoVE にあるが 4E・MTE にない。鳥海山の76件の大半は登山・散策・雪あそびで、身体の負荷が体験の中身そのもの
4. **新しさで選ぶなら DoVE（2025 改訂）だが、15次元は会話で聞くには多い。**そこで、4E・MTE・DoVE で重なる次元を6つにまとめる（設計書 §1）。各次元がどの枠組みのどの次元に当たるかを示せるので、論文で根拠を説明できる
5. **評価は MTE で測るのが、比較の相手（先行研究）が最も多い。**MTE は最も引用され、日本語での実施例もある [12][13]。結果の尺度として使う分には、構造の不安定さは「次元ごとに1〜2項目で測り、合計しない」ことで緩められる

## 5. 不確かな点

- **4E と MTE の直接比較・メタ分析は見つからなかった**（英語・日本語で複数回検索）。存在しないとは言い切れない。Scopus・Web of Science での確認は未実施
- 10側面モデルの本文は開けていない（側面の名前は [19] の引用で確認）。DoVE 2025 改訂の中身（次元が減ったか）は未確認
- 「計画を見た時点の期待（予期）」を MTE 項目で測る妥当性は確かめられていない。MTE は訪問後の想起を測る尺度
- 体験次元を推薦に入れてミスマッチが減るかは、先行研究では示されていない。**本研究で示す新規性になる**（同時に、効かない可能性もある）
- 五十嵐・直井（2021）は要旨と引用だけで確認。新奇性が負に働いた理由（日帰り・学生標本）は未確認

## 6. 文献

1. Oh, H., Fiore, A. M., & Jeoung, M. (2007). Measuring experience economy concepts: Tourism applications. *Journal of Travel Research*, 46(2), 119–132. doi:10.1177/0047287507304039（要旨と二次）
2. Hosany, S., & Witham, M. (2010). Dimensions of cruisers' experiences, satisfaction, and intention to recommend. *Journal of Travel Research*, 49(3), 351–364. doi:10.1177/0047287509346859（二次）
3. Quadri-Felitti, D. L., & Fiore, A. M. (2013). Destination loyalty: Effects of wine tourists' experiences, memories, and satisfaction on intentions. *Tourism and Hospitality Research*, 13(1), 47–62. doi:10.1177/1467358413510017（要旨のみ）
4. Garrod, B., & Dowell, D. (2020). Experiential marketing of an underground tourist attraction. *Tourism and Hospitality*, 1(1), 1–19. doi:10.3390/tourhosp1010001（二次）
5. Mehmetoglu, M., & Engen, M. (2011). Pine and Gilmore's concept of experience economy and its dimensions. *J. Quality Assurance in Hospitality & Tourism*, 12(4), 237–255. doi:10.1080/1528008X.2011.541847（二次）
6. Zhu, J., Cheng, M., & Wang, Y. (2024). What makes people recommend Airbnb Online Experiences. *Current Issues in Tourism*, 27(14), 2250–2267. doi:10.1080/13683500.2023.2224958（要旨のみ）
7. Lebrun, A.-M., Su, C.-J., & Bouchet, P. (2021). Domestic tourists' experience in protected natural parks. *J. Outdoor Recreation and Tourism*, 35, 100398. doi:10.1016/j.jort.2021.100398（要旨のみ。どの3領域かは未確認）
8. Kim, J.-H., Ritchie, J. R. B., & McCormick, B. (2012). Development of a scale to measure memorable tourism experiences. *Journal of Travel Research*, 51(1), 12–25. doi:10.1177/0047287510385467（要旨と博士論文要旨）
9. Kim, J.-H., & Ritchie, J. R. B. (2014). Cross-cultural validation of a memorable tourism experience scale (MTES). *Journal of Travel Research*, 53(3), 323–335. doi:10.1177/0047287513496468（要旨のみ）
10. Sthapit, E., Del Chiappa, G., Coudounaris, D. N., & Björk, P. (2020). Tourism experiences, memorability and behavioural intentions: a study of tourists in Sardinia, Italy. *Tourism Review*, 75(3), 533–558. doi:10.1108/TR-03-2019-0102（要旨のみ）
11. Coudounaris, D. N., & Sthapit, E. (2017). Antecedents of memorable tourism experience related to behavioral intentions. *Psychology & Marketing*, 34(12), 1084–1093. doi:10.1002/mar.21048（要旨のみ）
12. 桑田水城・高橋良平（2026）「記憶に残る観光体験（MTE）の拡張と観光者特性の実証分析」岡山理科大学マネジメント学会 学会誌 vol.8, 81–98. https://www.mgt.ous.ac.jp/society/wp-content/uploads/sites/3/2026/04/vol8_p81-98.pdf（本文確認。相関分析で因果ではない）
13. 五十嵐鮎夏・直井岳人（2021）「思い出に残る観光経験——ガイドの有無と自発性による影響」『観光科学研究』14, 77–86（要旨と [12] の引用のみ）
14. Sthapit, E., Björk, P., & Coudounaris, D. N. (2022). Memorable nature-based tourism experience, place attachment and tourists' environmentally responsible behaviour. *Journal of Ecotourism*, 22(4), 542–565. doi:10.1080/14724049.2022.2091581（要旨のみ。MTurk 標本）
15. Hosany, S., Sthapit, E., & Björk, P. (2022). Memorable tourism experience: A review and research agenda. *Psychology & Marketing*, 39(8), 1467–1486. doi:10.1002/mar.21665（要旨のみ）
16. Packer, J., & Ballantyne, R. (2016). Conceptualizing the visitor experience: A review of literature and development of a multifaceted model. *Visitor Studies*, 19(2), 128–143. doi:10.1080/10645578.2016.1144023（二次）
17. Packer, J., Ballantyne, R., & Bond, N. (2018). Developing an instrument to capture multifaceted visitor experiences: The DoVE adjective checklist. *Visitor Studies*, 21(2), 211–231. doi:10.1080/10645578.2018.1553925（二次）
18. Packer, J. (2025). Issues in measuring visitor experiences: Refining the DoVE adjective checklist. *Visitor Studies*, 28(2), 245–271. doi:10.1080/10645578.2025.2480497（書誌のみ）
19. Wang, X., Crookes, D., Harding, S.-A., & Johnston, D. (2020). Evaluating audio description and BPS visitor experience in Titanic Belfast. *J. Audiovisual Translation*, 3(2), 246–263. doi:10.47476/jat.v3i2.2020.124（本文確認。10側面と15次元の一覧はここから）
20. Ballantyne, R., Packer, J., & Falk, J. (2011). Visitors' learning for environmental sustainability: Testing short- and long-term impacts of wildlife tourism experiences. *Tourism Management*, 32(6), 1243–1252. https://ideas.repec.org/a/eee/touman/v32y2011i6p1243-1252.html（要旨のみ）。関連：Ballantyne, Packer & Sutherland (2011) *Tourism Management* 32(4), 770–779. doi:10.1016/j.tourman.2010.06.012（書誌のみ）
21. Soulard, J., McGehee, N., & Knollenberg, W. (2021). Developing and testing the Transformative Travel Experience Scale (TTES). *Journal of Travel Research*, 60(5), 923–946. doi:10.1177/0047287520919511（要旨のみ）
22. Stern, M. J., & Powell, R. B. (2013). What leads to better visitor outcomes in live interpretation? *Journal of Interpretation Research*, 18(2), 9–43. doi:10.1177/109258721301800202（本文確認）。Ham, S. H. (2013). *Interpretation: Making a Difference on Purpose*. Fulcrum.（書籍。未確認）
23. Neidhardt, J., Seyfang, L., Schuster, R., & Werthner, H. (2015). A picture-based approach to recommender systems. *Information Technology & Tourism*, 15, 49–69. doi:10.1007/s40558-014-0017-5
24. Sertkan, M., Neidhardt, J., & Werthner, H. (2020). PicTouRe — A picture-based tourism recommender. *RecSys 2020*, 597–599. doi:10.1145/3383313.3411526。利用者が推定を直した割合は Sertkan ほか (arXiv:2006.05172) と 17編を参照
