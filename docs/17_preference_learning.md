# 嗜好の聞き出しと反応からの学習 — 先行研究・実務の調査と Stage 2 への適用案

- 作成日: 2026-10-11
- 目的: Stage 2 で作る「旅行者の嗜好を踏まえて1日の旅行を企画する」機能について、次の2点の先行研究と実務を調べ、最小構成の設計案と評価方法を示す
  - **嗜好の聞き出し**（最初に何をどう聞くか）
  - **提案への反応からの嗜好の学習**（採用・却下・差し替え・いいね）
- 前提:
  - Qwen3.8-27B（ローカル）、LangGraph、チャットUI。ユーザー認証はなく、個人情報も収集しない（01編 NFR-8）
  - サーバは会話状態を持たず、クライアントが履歴を全量送る（06編）
  - 体験は76件。成立可否の判定と行程の組み立てはコードで行い、LLM は条件の取り出しと説明だけを担う（14編・12編 5.3）
  - 既存の仕様は 12編 4.1（ユーザープロファイル）と 4.4（スコアリング）
- 調査方法: Web 検索で候補を探し、論文本文（arXiv・ACM・会議録の PDF）や公式ページを開いて手法と数値を確かめた。
  - 本文を開けず要旨だけ確認したものは「要旨のみ」と書いた
  - 同じ研究グループの別の文献を通して確認したものは「二次確認」と書いた
  - 確かめられなかった点は「未確認」と書いた
  - 調査の途中で検索回数の上限に達したため、後半は URL や DOI が分かっている文献を直接開いて確認した

---

## 0. いま学んでいるもの（2026-10-26 更新、計画32）

この編の §3 は 2026-10-11 の最小構成の案。いまのシステムは、研究の肝2つに合わせて**2つの軸**を同じ仕組みで学ぶ（設計は `docs/superpowers/specs/2026-10-25-experience-based-design.md`、実装は 21編 §21.34）。

| 軸 | 何を表すか | 値 | 体験側のデータ |
| --- | --- | --- | --- |
| 関心タグ（8種） | **何を**（山・湿原・水・信仰・食・温泉・雪・ドライブ） | `PlanState.interests` | `interest_tags.json`（主タグ・副タグ） |
| 体験価値（6次元） | **どう過ごしたいか**（view 景色を眺め、五感で味わう／learn 知る・なるほどと思う／move 体を動かす・やりきる／rest のんびり、ひと息つく／local 土地の暮らし・信仰にふれる／unique ここでしかできないこと。アンケート 1-2・2-2 と同じ言葉） | `PlanState.values`（会話をまたぐ嗜好）と `chosen_values`（この会話で本人が選んだ・言った最大2つ） | `experience_tags.json`（76件×6、0/1/2。下書き・人の確認待ち） |

**更新の式**はどちらも §6.3 と同じ：mean ← (mean·n + v·w)/(n + w)、n ← n + w、mean は −1〜+2、confirmed は明示の操作でだけ付き、以後 confirmed のまま。
画面には「推定」の語を出さない。理由の文に出すのは本人が選んだ価値（chosen_values）だけ。

| 信号 | 関心タグ | 体験価値 |
| --- | --- | --- |
| 最初の問い「その日を、どんな時間にしたいですか？」で選ぶ（2つまで） | — | 選んだ価値 v=+2 w=2 confirmed（source question） |
| 言葉（plan_day の `values` 引数＋語の照合。evidence は発話で照合） | like/dislike（既存） | 好き v=+2 w=1、打ち消し v=−1 w=1（source text。プランの後は refine） |
| 体験の札を選ぶ | 主タグ +2 w=1 | 中心（2）の価値 v=+2 w=0.5 inferred（focus） |
| 固定する | — | 中心の価値 v=+2 w=0.5 inferred（pin） |
| 登録する（残す） | — | 中心の価値 v=+2 w=0.25 inferred（save） |
| 外す：興味がない | 主タグ −1 | 中心の価値 v=−1 w=1（remove） |
| 外す：きつい／チップ「らくに」／「もっとゆっくりしたい」 | 体力を1段下げる | rest +2・move −1（w=1、refine） |
| チップ「しっかり」／「しっかり歩きたい」 | 体力 hard | move +2・rest −1（w=1、refine） |
| オンボーディングの関心 | +2 inferred | その関心が主タグの体験の過半で 2 の価値に +2 w=0.5 inferred（データから導く） |

**使い方**：採点（12編 4.4、`scoring.py`）は、価値の観測があるときだけ関心の項を `0.40·(0.5·f_interest + 0.5·f_experience)` に分ける
（`f_experience = clip(Σ m_d·tag_d/2 ÷ Σ|m_d|, 0, 1)`）。無ければ従来どおり。**成立判定（季節・閉鎖・日没・車・同行者・体力）は採点より前で、嗜好では緩めない**。
価値の問いのあとの体験の札は、選んだ価値（中心=2）→関心→季節の順に選び、2つ選んだ人にはもう一方の価値も持つ体験を先に出す。

**記録**：観測ごとに events `value_observed {value, v, w, status, source}`。書き出しは participants の values_* 列と `value_plans.csv`（21編 §21.34）。

**何を聞くか（2026-10-27 更新、計画35、21編 §21.37）**：価値（どう過ごしたいか）・日付・時間・誰と（安全の判定に要る人の有無と人数を1問で）はいつも聞き、
車・体力・関心は**答えで最初のプランが変わるときだけ**聞く（`planning/write/voi.py`：もっともらしい答えごとに組み立てて比べる）。聞かなかった値は最初のプランの1文目に
前提として出し（「車あり・歩くのはふつう、で組みました。違っていれば下の条件から直せます。」）、条件の札で1回で直せる。§1 の「最初に聞くのは0〜2問で足りる」
「推測した嗜好は、必ず見せて直させる」をこの形で満たす。前の会話で選んだ価値（confirmed）は、次の会話で「前回は景色と、のんびりでしたね。今回も同じでよいですか？」と
確かめる（オンボーディングの推定だけでは確かめない）。模擬利用者 240人では、全部聞く流れと同じ違反 2.5%・満足 96.2% で、問いが 7.33→5.81。
価値の問いへの文の答えは、語（強い語・広い語の2段）で取れなければ短い分類の LLM で読み、根拠は答えの逐語で照合する（like P 0.97・R 0.90、見せていない言い換え 30件で R 0.86）。

**効き方（被覆率、`eval/stage2/results/value_coverage/plan32/report.md`）**：選んだ価値を中心に持つ体験がプランに入る割合は、価値なし→採点だけ→札を選んだとき で
view 78→88→100%、rest 16→41→100%、move 19→19→93%（天井 94%）。採点の重みだけでは動きが小さく、問い＋札で近づく。

---

## 1. 要約

1. **最初に聞くのは0〜2問で足りる。**会話型推薦では、1〜2問目の効果が最も大きく、3〜4問で頭打ちになる（Christakopoulou ら 2016、Sun & Zhang 2018）。何も聞く前の既定値の質も効く。季節と地域固有性で並べた既定の順位がそれにあたる。答えにくい質問は離脱を生む（Rashid ら 2002：既定の方式でも14%が離脱）。質の低い質問は聞かない方がよい（Zou ら）。
2. **聞き方は「選択肢チップ＋自由文」の併用がよい。**カテゴリを1つ示して複数選ばせる形は、二択を繰り返すより少ない往復で済む（EAR 2020）。自由文1回（約1分）で、アイテムを5件選ばせるのと同等以上の推薦精度が出た例がある（Sanner ら 2023。ただし大型 LLM で、映画が対象）。
3. **推測した嗜好は、必ず見せて直させる。**システムが推定した嗜好の文に利用者が同意したのは34〜57%にとどまった（Balog ら 2019）。写真で旅行者タイプを推定した研究でも、約90%が少なくとも1つの因子を手で直した（Sertkan ら 2020）。
4. **反応からの学習は、属性ごとの重みの加減と「批評（もっと楽に・屋内で）」で足りる。**約100〜400件規模の批評型推薦では、実利用者で4〜10往復で目的に届いている（Reilly ら 2004/2007）。多腕バンディットは多数の試行を前提とするため、1人1セッション数回の反応では効かない（本調査の推論）。
5. **明示的な反応は少なく、序盤に集中する。**入力が軽いほど量が増える（Netflix が星から親指に替えて評価数が200%増えたと報道。社内テスト）。差し替えや削除などの暗黙的な反応は「弱い負の信号」として小さく扱う（Hu ら 2008）。
6. **説明は、統計値ではなく具体的な一文にする。**説明は意思決定の精度を必ずしも上げないが、受け入れと信頼は上げる（Herlocker ら 2000：86%が説明の追加を希望）。根拠を見せて調整させると満足度が上がる（Knijnenburg ら 2012）。
7. **多様化は控えめにする。**1日の行程なら「1枠だけ好みの外」程度がよい。上位の2〜3割を入れ替えたときに満足度が最大になり、入れ替えすぎると逆に下がる（Ziegler ら 2005。アイテムベース協調フィルタリングという条件付き）。
8. **記憶はセッション内を基本にする。**端末をまたいで覚える機能は、任意で選べる端末内保存（localStorage）にとどめ、「見る・消す・覚えない」の3つを用意する。ChatGPT・Gemini・Claude の記憶機能はいずれもこの形である。端末内で完結する保存は EU の基準で規律の対象外とされている（EDPB）。サーバへ送る内容は最小限にする。

---

## 2. 調査結果

### 2.A 嗜好の聞き出し（cold start）

#### A-1 何問聞くか

| 研究 | 設定 | 数値（条件） | 含意 |
| --- | --- | --- | --- |
| Christakopoulou, Radlinski, Hofmann. *Towards Conversational Recommender Systems*. KDD 2016 | ケンブリッジのレストラン289件。28人の yes/no 回答から、cold start の利用者50人分をブートストラップで作成。Thompson sampling で質問を選ぶ | 質問前の性能は、学習済みの埋め込みを初期値にすると .217→.584。**2問後**の性能は「この店は好きか」型の絶対質問で .734、「A と B のどちらがよいか」型のペア比較で .684。15問で AP@10 .975。絶対質問と比較質問は2問目まで同程度で、5問目以降は絶対質問が有意に上回った。要旨では「2問で静的モデルより25%向上」 | **最初の1〜2問と、何も聞く前の初期値の質が最も効く** |
| Sun & Zhang. *Conversational Recommender System*. SIGIR 2018 | Yelp、ファセット5つ、模擬利用者 | ちょうど K 個のファセットを聞いてから推薦した場合の成功率は、K=1 で 2.28%、K=2 で 12.60%、K=3 で 60.84%、K=4 で 82.08%、全部聞くと 84.36%。提案手法は平均3.67ターンで 85.0% | 5つの軸のうち3〜4つが分かれば頭打ちになる（模擬利用者での結果） |
| Lei ら. *Estimation–Action–Reflection (EAR)*. WSDM 2020 | 最大15ターン、上位10件を推薦 | 成功率（15ターン以内）と平均ターン数。LastFM（属性33個に yes/no で答える二択）は 0.429・12.45ターン。Yelp（親カテゴリを1つ聞いて子の属性を複数選ばせる列挙）は 0.971・4.71ターン | データセットが違うので直接は比べられない。ただし**カテゴリを示して複数選ばせる形（チップに近い）は往復が少ない** |
| Jannach, Manzoor, Cai, Chen. *A Survey on Conversational Recommender Systems*. ACM CSUR 54(5), 2021 | 121本の論文の調査 | 自然言語の対話が、フォーム入力より常に効率的・効果的だとは限らない。引用研究では、自然言語とボタンの併用が最もよい体験だった。数値の要約はない | **自由文＋ボタン（チップ）の併用**が無難 |

#### A-2 聞き方（チップ・自由文・比較・画像・推測して確認）

- **自由文**: Sanner, Balog, Radlinski, Wedin, Dixon. *Large Language Models are Competitive Near Cold-start Recommenders for Language- and Item-based Preferences*. RecSys 2023
  - 設定: 映画。評価者153人。好き・嫌いを自由文で書いてもらい、別に好き・嫌いな映画を5本ずつ挙げてもらった。モデルは PaLM 62B
  - 回答時間（中央値）: 自由文は「好き」67秒・「嫌い」38秒。映画5本の選択は174秒と175秒
  - 推薦精度（NDCG@10、偏りのない評価セット）:
    - LLM＋自由文のみ（few-shot）: **0.650**
    - アイテム評価にもとづく協調フィルタリング: EASE 0.592、WRMF 0.644
    - 人気順: 0.624
  - 含意: **約1分の自由文1回で、アイテムを選ばせる方式と同等の精度が出た**。ただし人気順との差は小さく、62B級のモデルでの結果。Qwen3.8-27B で再現するかは未確認
- **LLM が質問する方式**: Li, Tamkin, Goodman, Andreas. *Eliciting Human Preferences with Language Models (GATE)*. arXiv 2023-10
  - 設定: Prolific で募集した388人。3つの領域。対話は5分まで
  - 結果: LM が yes/no の質問を作って聞き出す方式は、どの設定でも利用者が自分で嗜好を書く方式を上回った（道徳判断の領域は検出力が足りず、有意かどうか不明）
  - 負担: 対話形式の負担（NASA-TLX）は、自分で書くのと同じかそれ以下と報告されている。平均値は未確認
- **比較（A と B のどちらか）**: 上記の Christakopoulou ら 2016 では、ペア比較は2問目までは絶対質問と同程度で、それ以降は劣った
- **画像選択（観光）**:
  - Neidhardt, Seyfang, Schuster, Werthner. *A picture-based approach to recommender systems*. Information Technology & Tourism 15(1), 2015（要旨のみ）
    - 旅行は感情的な体験で、好みを言葉にしにくい。そこで惹かれる写真を選ばせ、**7因子**の旅行プロフィールを作る
  - Sertkan, Neidhardt, Werthner. *Eliciting Touristic Profiles: A User Study on Picture Collections*. UMAP 2020
    - 7因子: Sun & Chill-Out／Knowledge & Travel／Independence & History／Culture & Indulgence／Social & Sports／Action & Fun／Nature & Recreation
    - 設定: n=81。各自が写真を3〜7枚選んだ（3枚の人が52%）
    - 結果: プロフィールが自分に合うと答えた人は**65%**。本人の自己評価との平均絶対誤差は0.09〜0.16（0〜1の尺度）。**約90%が少なくとも1つの因子を手で直した**
  - 含意: 写真で大まかなタイプは作れるが、3人に1人は合わないと感じる。**推測は確認と修正が前提**になる
- **推測して確認**: Radlinski ら. *On Natural Language User Profiles for Transparent and Scrutable Recommendation*. SIGIR 2022（立場論文）
  - 嗜好を自然文のプロフィールとして持ち、利用者が読んで直せるようにすべきだと主張している。数値はない

#### A-3 LLM による自由文からの嗜好抽出の精度

- **自由文から推薦した場合の精度**は Sanner ら 2023（上記）が示している
- **自由文を属性・スロットに写すときの正解率**を、観光や推薦の文脈で数値で示した研究は、今回確認できなかった（未確認）
- He ら. *Large Language Models as Zero-Shot Conversational Recommenders*. CIKM 2023（Reddit-Movie。会話63万件）
  - 会話にすでに出た作品を評価から除くと、各モデルの HIT@1 は平均60%以上下がった
  - 推薦した作品名が実在の作品と文字列一致した割合: GPT-3.5-t 95.5%、GPT-4 94.9%、Vicuna 87.0%、BAIZE 81.6%
  - GPT-4 は人気作に偏る。最も人気のある作品が推薦の約5%（ReDIAL）を占めたが、正解データでは約2%だった
  - 含意: **小さいモデルほど実在しない候補を作る**。LLM に体験を選ばせず、76件のカタログに対応する属性値（列挙値）だけを出させるべき。14編の原則と同じ結論である
- 14編で既に確認したとおり、LLM の主な失敗は「条件を形式に写すときの誤り」である（ChinaTravel）。嗜好の抽出も同じで、**写し先の軸を少数の列挙値に固定し、復唱して利用者に直させる**のが対策になる

#### A-4 観光・POI の cold start の解き方

- 写真選択で7因子の旅行者タイプを作る（Neidhardt ら 2015、Sertkan ら 2020。上記）
- 14編の DRC2023（対話ロボットの観光案内）と TripTailor は、作り置きのコースや段階的な処理で cold start を避けている
- 一般的な解き方は「人気・季節・文脈（天気・同行者）の既定値＋軽い質問」である。本プロジェクトでは、12編 4.4 の `f_season`（季節の適合）と `f_unique`（地域固有性）が、嗜好が空のときの既定値の役目を果たす
- 観光の cold start で質問数を比べた研究は確認できなかった（未確認）

#### A-5 聞きすぎの害

| 研究 | 数値（条件） | 含意 |
| --- | --- | --- |
| Rashid ら. *Getting to Know You: Learning New User Preferences in Recommender Systems*. IUI 2002 | MovieLens の新規登録。映画を10本ずつのページで見せ、10本以上評価したら完了。351人のうち**49人（14%）が途中で離脱**。完了までの平均ページ数は、人気順 1.9、エントロピー系 4.0、Classique 7.0。ランダムとエントロピー単独の方式は、予備実験で負担が大きすぎて外された | **答えられない（知らない）選択肢は離脱を生む**。誰でも答えられる選択肢にする |
| Zou, Kanoulas, Liu. *An Empirical Study of Clarifying Question-Based Systems*. CIKM 2020（要旨のみ） | 商品検索。利用者が答える質問は平均11〜21問。疲れや「質問が無関係」と感じて途中でやめる人がいる。**回答の12〜17%は、探している商品の記述と矛盾していた** | 回答には誤りが混じる。1回の回答で候補を確定的に絞り込まない |
| Zou, Sun, Long, Aliannejadi, Kanoulas. *Asking Clarifying Questions: To Benefit or to Disturb Users in Web Search?*（プレプリント。掲載先は未確認） | 89人。質の低い質問は、その後の結果への関わりを損なう。質の高い質問だけを出す方がよい。満足度の数値は未確認 | **数より質。自信のない質問はしない** |
| Knijnenburg & Kobsa. *Making Decisions about Privacy: Information Disclosure in Context-Aware Recommender Systems*. ACM TiiS 3(3), 2013 | N=493。「この情報を使うと〜できます」という正当化の文は開示を増やさず、信頼と満足を下げた。質問の順序を変えると、先に聞いた項目の開示が増え、後の項目は減った | 理由を長々と説明しない。**大事な質問を先に置く** |
| （14編）Zou ら. TOIS 2023 | 質の低い・中程度の聞き返しは害になる | 同上 |

- 旅行計画の文脈で「質問数と離脱率・満足度」を定量化した研究は、確認できなかった（未確認。14編と同じ）。
- McNee ら 2003（嗜好を聞く画面の比較）と、Netflix・Spotify の「3つ選んで」型の初回設定の公式資料は、本文を開けなかった（未確認）。

---

### 2.B 反応からの学習

#### B-1 暗黙的フィードバックと明示的フィードバック

| 出典 | 内容・数値（条件） | 含意 |
| --- | --- | --- |
| Hu, Koren（ほか）. *Collaborative Filtering for Implicit Feedback Datasets*. ICDM 2008（共著者3人目と会場は、開いた PDF の範囲では未確認） | 暗黙の行動量を「好き（0/1）」と「確信度 c=1+α·r」に分けて扱う。暗黙的フィードバックの性質として、**負の信号がない**ことと、**ノイズが多い**ことを挙げる。テレビ約30万台のデータで α=40 が良好。一瞬だけの視聴（チャンネル替え）は前処理で値を99%減らした | 差し替えや素通りは**弱い負の信号**として小さく扱い、明示的な「いまいち」と区別する |
| Jawaheer, Szomszor, Kostkova. HetRec 2010 と RecSys 2010 | Last.fm の「Love」（明示）と再生回数（暗黙）を比べると、性能は同程度だった。16,394人のうち約39%は Love を一度も使っていない。明示的な評価は「非常に少なく」、使い続けるうちに付ける頻度が下がる | **明示的な反応は序盤にしか期待できない**。後半は採用・差し替えなどの行動から読む |
| YouTube 公式ブログ（2009-09-22） | 星評価はほとんどが5つ星で、実質的に「お墨付き」として機能していた。親指への変更を示唆した。具体的な値は未確認 | 5段階にしても実際は二値になる |
| VentureBeat（2017-04-05） | Netflix が星を親指（上・下）に置き換えた。テスト中に**評価数が200%増えた**（Netflix 担当者の発言。テストの規模・期間・比較対象は記事にない） | **入力を軽くすると量が増える** |
| TechCrunch（2022-04-11） | Netflix が「Two Thumbs Up（大好き）」を追加した。重みは「固定ではない」との発言。効果の数値はない | 段階を増やすとしても「とても良い」の1段まで |

#### B-2 シンプルな学習手法

**(1) 属性（タグ）ごとの重みの加減**

- Rocchio 型の内容ベースの更新である。採用・いいねした体験の属性の重みを上げ、却下した体験の属性の重みを下げる
- 本調査で、この手法を観光の少数反応の条件で評価した文献は確認できなかった（未確認）
- 後述の批評型推薦の「単一属性の批評」は、この更新を利用者が明示的に指示する形であり、手法としては同じ系統にあたる

**(2) 多腕バンディット**

- Li, Chu, Langford, Schapire. *A Contextual-Bandit Approach to Personalized News Article Recommendation (LinUCB)*. WWW 2010
  - 設定: Yahoo! のニュース。3,300万件以上のログによるオフライン評価
  - 結果: 文脈を使わないバンディットよりクリック率が12.5%高い。学習データを1%に間引いても、記事間で特徴を共有する方式は +10.3%。「データが少ないほど特徴共有の優位が大きい」
- Chapelle & Li. *An Empirical Evaluation of Thompson Sampling*. NIPS 2011
  - 模擬実験（10アイテム、試行10⁶回）で、Thompson sampling の累積損失は UCB の約1/2.7（遅延なし）
  - 実装は「アイテムごとに Beta(いいね数＋1, いまいち数＋1) からサンプルする」だけでよい
- **本プロジェクトへの当てはめ（推論）**:
  - どちらも、**多数の利用者・多数の試行を集めて効く**手法である
  - 1人1セッションの反応は数回で、しかもサーバにログを残さない。この条件では、個人ごとのバンディットは探索の損失ばかりが目立つと考えられる
  - 利用者全体の匿名の採用率を使う方式も考えられるが、採否のログをサーバに貯めることになり、「個人情報を集めない・状態を持たない」方針と別の判断が要る

**(3) 批評型推薦（critiquing）**

- Chen & Pu. *Critiquing-based recommenders: survey and emerging trends*. UMUAI 22, 2012（要旨のみ）
  - 批評を「自然言語」「システムが提案する批評」「利用者が自分で作る批評」の3つに分類している
- Reilly, McCarthy, McGinty, Smyth. *Dynamic Critiquing*（LNCS。ECCBR 2004 と思われるが未確認）
  - 設定: PC 120件・8属性の模擬実験
  - 目的に届くまでの平均往復数: 単一属性の批評（例「もっと安く」）は **5.89**。システムが複数の属性を組み合わせた批評（例「メモリ多め・価格安め」）を出す方式は **3.8**（約36%減）
  - 規模と属性数が本プロジェクト（76件・属性5〜8個）に近い
- Reilly, Zhang, McGinty, Pu, Smyth. *Evaluating Compound Critiquing Recommenders: A Real-User Study*. ACM EC 2007
  - 実利用者で、目的に届くまでの往復数: ノートPC（403件・10属性）で 6.6〜10.1、カメラ（103件・8属性）で 4.1〜8.5
  - 選んだ商品を全商品と比べても好んだ割合は、カメラ 82.5%、ノートPC 68.4%（MAUT 方式）
- Antognini & Faltings. *Fast Multi-Step Critiquing for VAE-based Recommender Systems*. RecSys 2021
  - 上限10ターンの模擬実験で、どのモデルも半数以上の場合で**6ターン未満**に目的のアイテムを上位20件に入れた
- Bursztyn ら. *"It doesn't look good for a date": Transforming Critiques into Preferences for Conversational Recommendation Systems*. EMNLP 2021（要旨のみ）
  - LLM の few-shot で、否定の批評を肯定の嗜好に書き換えてから検索する（「デート向きじゃない」→「ロマンチックな店」）。数値は未確認
  - 含意: **ローカル LLM には「却下の一言を、軸の移動（列挙値）に写す」ことだけを任せられる**
- 含意（全体）: 「もっと楽に」「屋内で」「別のジャンル」は単一属性の批評にあたる。システムから「屋内で短めのものにしますか？」と**複数の属性をまとめた提案**を出すと、往復が減る。12編 5.2 の「直し方を3つ添える」は、この「システムが提案する批評」そのものである

#### B-3 LLM による嗜好の要約・記憶（実務）

| サービス | 確認できた内容 | 出典 |
| --- | --- | --- |
| ChatGPT | 2025-04、過去の全チャットを参照する機能を追加。設定でオフにでき、記憶は個別に管理できる。「何を覚えているか」を質問でき、一時チャットは保存されない | TechCrunch 2025-04-10。OpenAI の一次ページは開けず未確認 |
| Gemini | 過去のチャットの利用は既定でオン。オフにできる。一時チャットは個人化に使わない（ただし最大72時間保持） | 9to5Google 2025-08-13。Google の一次ページは未確認 |
| Claude | 記憶の要約を設定画面で見て編集できる。プロジェクトごとに分かれる。シークレットモードでは保存しない。任意の機能 | Claude 公式ブログ「Memory」 |

- 研究では、Ramos ら. *Transparent and Scrutable Recommendations Using Natural Language User Profiles*. ACL 2024（要旨のみ）がある
  - LLM でレビューから自然文のプロフィールを作り、それだけで推薦する。プロフィールを編集すると推薦が変わる。オフライン評価のみで、数値は未確認
- 含意: 業界の標準形は**「一覧できる・消せる・オフにできる・覚えないモードがある」**の4点である。ただし、どれも利用者アカウントを前提にしている。本プロジェクトは認証がないため、保存先は端末内に限られる

#### B-4 セッション内か、セッションをまたぐか

- **セッション内の学習は、確立した問題設定である**
  - Hidasi ら. *Session-based Recommendations with Recurrent Neural Networks*. ICLR 2016
  - 多くのサイトは利用者を長く追跡しておらず、Cookie などは信頼性とプライバシーに問題がある。そのため、セッションごとに推薦する設定を扱う
  - ただしこの手法自体は大量のログを前提にしている。76件規模なら、属性の重みで足りる
- **端末内保存の扱い**
  - EDPB Guidelines 2/2023（ePrivacy 指令 5(3) の技術的範囲。2023-11 の意見募集版。最終版の文言は未確認）
    - 第43段落: cookie や localStorage を端末内だけで処理する場合は、**情報が端末を離れない限り**対象外
    - ただし、その情報や派生情報がネットワーク経由でアクセスされれば対象になりうる
  - 総務省「外部送信規律」FAQ（2023-06-16 施行）
    - 外部送信とは「端末に記録された利用者に関する情報を、利用者以外の者の設備に送ること」であり、送信先にはサービス提供者自身のサーバも含まれる
    - 役務の提供に必要な情報は、通知などが不要である
    - 電気通信事業を営まない者には適用されない
    - localStorage を直接扱った記述は見つからなかった
  - **本調査の解釈（法的助言ではない）**
    - 嗜好を端末に保存するだけなら、外部送信には当たらないと読める
    - 本プロジェクトは会話の履歴をリクエストで送る設計（06編）なので、嗜好プロファイルも「回答に必要な情報」として一緒に送ることになる
    - 公開の段階で、運営主体が対象事業者に当たるか、必要情報の例外に入るかを確認すべきである（現状はローカル完結で、公開は範囲外。01編 D7）

#### B-5 何回のやり取りで効くか

| 手法 | 届くまでの往復数（条件） | 出典 |
| --- | --- | --- |
| 会話型推薦（質問） | 2問で大きく改善。3〜4問で頭打ち（模擬） | Christakopoulou 2016、Sun & Zhang 2018 |
| 批評（模擬、120件） | 3.8〜5.9 往復 | Reilly ら 2004 |
| 批評（実利用者、103〜403件） | 4.1〜10.1 往復 | Reilly ら 2007 |
| 多段批評（大規模） | 半数以上が6ターン未満 | Antognini & Faltings 2021 |
| 能動学習（どれを評価させるか選ぶ） | 情報量の大きい項目を先に聞くと収束が速い。必要な評価数の値は未確認 | Elahi, Ricci, Rubens. Computer Science Review 20, 2016（要旨のみ） |
| バンディット | 試行が数千〜数百万の規模で評価されている。少数回で効く報告は確認できなかった | Li ら 2010、Chapelle & Li 2011 |

**少数の反応で効くのは「批評（方向の指示）」と「属性の重みの直接更新」である。**1日の行程なら、1セッションの修正は数回（3〜5回）と見込まれ、この範囲に収まる（推論）。

---

### 2.C 利用者体験の観点

#### C-1 嗜好を使っていることの見せ方（説明・透明性・信頼）

- Tintarev & Masthoff. *Evaluating the effectiveness of explanations for recommender systems*. UMUAI 22(4-5), 2012
  - 説明の目的を7つに分けた: 透明性、**精査可能性（間違いを利用者が伝えられること）**、信頼、有効性、説得性、効率、満足
  - 7つは互いに両立しないことがある
  - 結論: 特徴にもとづく単純な説明を個人化すると、**予想に反して有効性（よい決定）が下がった**。満足は上がりうる
- Herlocker, Konstan, Riedl. *Explaining Collaborative Filtering Recommendations*. CSCW 2000
  - 実験1: 78人、説明画面21種類を「見に行く可能性」（7段階）で評価
    - 上位: 近い利用者の評価分布 5.25、過去の予測の実績 5.19、「好きな俳優が出ている」4.92
    - 説明なし: 約4.5
    - 下位: 相関や標準偏差などの統計値 4.08〜4.21。説明なしより有意に低い
  - 実験2: 約1か月、210人
    - 説明の有無で「正しい選択」の割合に有意差はなかった
    - 終了時の回答者97人のうち **86%が「説明を残してほしい」**と答えた
  - 含意: **統計値ではなく、分かりやすい理由**を見せる。説明は精度より受け入れを上げる
- Kunkel ら. *Let Me Explain*. CHI 2019（要旨のみ）
  - 人が書いた説明の方が、アイテム類似度から機械的に作った説明より質が高いと評価された
  - 説明の質は、推薦の質の感じ方と信頼に有意に効く
- Pu & Chen. *Trust building with explanation interfaces*. IUI 2006（要旨のみ）
  - 候補を「理由ごとのまとまり」で並べる説明は信頼を高め、再訪の意図を上げ、認知負荷を下げる
- Balog, Radlinski, Arakelyan. *Transparent, Scrutable and Explainable User Models for Personalized Recommendation*. SIGIR 2019
  - 設定: 122人。タグにもとづく嗜好の文（「〜タグの映画が好き、特に…」）を見せた
  - 結果: 文全体に同意したのは **34%（タグ2つの文）・57%（タグ1つ）**
  - 含意: **推定した嗜好は、利用者から見ると外れていることが多い**。見せて直させる価値がある
- Nunes & Jannach. *A systematic review and taxonomy of explanations*. UMUAI 27, 2017
  - 説明の論文のうち、精査可能性を主題にしたものは7本だけ（同グループの章による二次確認）

#### C-2 フィルターバブル・押し付けの回避、多様性

- Ziegler, McNee, Konstan, Lausen. *Improving Recommendation Lists Through Topic Diversification*. WWW 2005
  - 設定: BookCrossing。オンライン調査は2,125人
  - 結果:
    - 多様化を強めるほど、個々の評価は下がる
    - リスト全体の満足は、アイテムベース協調フィルタリングでは多様化係数 **0.4 で最大**になった（上位10件のうち最大3件程度を入れ替える水準）
    - 係数 0.9 では、多様化なしより悪い
    - ユーザーベース協調フィルタリングでは効果がほぼなかった
- Nguyen ら. *Exploring the Filter Bubble*. WWW 2014（要旨と GroupLens のブログで確認）
  - 推薦も消費も時間とともにわずかに狭まった
  - 推薦をよく受け入れた群の方が、狭まり方が小さく、評価も高かった
- Carbonell & Goldstein. MMR（最大限界関連性）. SIGIR 1998
  - 関連度と「既に選んだものとの非類似度」を λ で混ぜて並べる。まず λ≈0.3 で広く見せ、その後 λ≈0.7 で絞る戦略を推奨
  - 予備実験で、5人中4人が MMR を選んだ
- TikTok（2020-06-18 公式）
  - 関心外に見える動画を意図的に混ぜる。同じ作者や同じ音源を連続させない。「興味なし」を選べる
- Anderson ら. *Algorithmic Effects on the Diversity of Consumption on Spotify*. WWW 2020
  - 消費の多様性は、長期の継続と強く関連する
  - 推薦経由の消費は多様性が低い
  - 数値は未確認
- Kaminskas & Bridge. ACM TiiS 2016（要旨のみ）
  - 多様性・意外性・新規性・網羅性は別の指標として扱うべきである
- 含意: 1日の行程は2〜4件しかない。**「1枠だけ好みの外（理由を添えて）」**が Ziegler らの最適域（2〜3割の入れ替え）に近い。同じカテゴリを連続させない規則も、コードで簡単に入れられる

#### C-3 嗜好の訂正のしやすさ

- Harper ら. *Putting Users in Control of their Recommendations*. RecSys 2015
  - 設定: MovieLens。推薦リストを「人気度」または「新しさ」の1軸で左右に調整させた。分析対象は168人
  - 結果:
    - **85%が少なくとも1段動かした**
    - 調整後のリストの方が評価が有意に高かった（p<0.001）
    - 好む方向は人によって違った
    - 「使いやすい」への回答の中央値は「不同意」だった。軸のラベルを伏せていたためと著者は分析している
  - 含意: **1軸の調整でも効く。ただし軸の意味はラベルで明示する**
- Jannach, Naveed, Jugovac. *User Control in Recommender Systems*. EC-Web 2016（同グループの章で二次確認）
  - Amazon の「この商品を推薦に使わない」機能について:
    - 90%超が「推薦に影響を与えられる」ことを知っていた
    - 専用ページを知っていたのは20%、使ったのは約8%
  - 使わない理由: 手間（約1/4）、**元に戻せない不安（約1/4）**、プライバシー（19%）
  - 含意: **別画面の設定は使われない。その場で一言・一押しで直せて、元に戻せること**
- Knijnenburg, Bostandjiev, O'Donovan, Kobsa. *Inspectability and Control in Social Recommenders*. RecSys 2012
  - 設定: N=267
  - 結果:
    - 推薦の根拠を見せると、システムへの満足が上がる（総効果 β=0.409、p=.001）
    - 調整できるようにすると理解が深まる（友人の重みを調整する条件で β=0.578、p=.004）
- Awad & Krishnan. *The Personalization Privacy Paradox*. MIS Quarterly 30(1), 2006（要旨のみ）
  - 情報の透明性を重視する消費者ほど、プロファイリングを受け入れにくい
  - 含意: 「保存しません」「この端末にだけ保存」と明示することに価値がある
- 観光の行程推薦に特化して、説明や透明性を評価した研究は確認できなかった（未確認）

---

## 3. 本プロジェクトへの適用提案（最小構成）

### 3.1 基本方針

- **嗜好は「並べ替えの重み」にだけ使い、成立可否には一切使わない。**ゲーティング（12編 4.3）を通った候補の中で順位を変えるだけにする。嗜好をどれだけ強くしても、成立しない体験が入ることはない
- **嗜好の表現は、少数の軸と列挙値で持つ。**LLM は軸の値を埋めるだけ。重みの更新・スコア・順位はコードが行う
- **聞かずに出し、見せて直させる。**最初の1案の前に嗜好の質問はしない。案の上に「こう理解しました」を表示し、そこで直してもらう
- **学習はセッション内が既定。**端末に覚えさせるのは、利用者が選んだ場合だけ

### 3.2 最初に何を聞くか（聞かないか）、既定値

- **嗜好のためだけの質問はしない。**必須は訪問日だけ（12編 5.2 のまま）。12編 4.1 では `interests` が必須だが、**任意に変える**ことを提案する
- 初期画面と最初の応答に、**任意の関心チップ（複数選択）を6つ前後**出す
  - 例: 山に登る／湿原・森を歩く／水辺・海／信仰・歴史／食・酒蔵／温泉でのんびり（冬は「雪遊び」）
  - 押さなくても進められる。根拠は EAR の列挙型と Jannach らの併用推奨
- 自由文に嗜好が含まれていれば（「静かなところ」「子どもが楽しめる」）、LLM が軸の値に写す（3.5）
- **既定値**（嗜好が空のとき）
  - 関心の重みはすべて同じ。順位は 12編 4.4 の `f_season`（季節）と `f_unique`（地域固有性）で決まり、これが「何も聞く前の初期値」になる（Christakopoulou らの、初期値の質が効くという知見）
  - 体力は「ふつう」（F2相当）、ペースは「標準」
- 前提の1行（12編 5.2 の「車・大人・体力ふつうとして組みました」）に、嗜好の行を並べる

### 3.3 嗜好の表現（76件の属性に対応する少数の軸）

| 軸 | 値 | 対応する属性（activities_seed.json） | スコアでの使い方 |
| --- | --- | --- | --- |
| **関心**（複数） | 6〜7種の関心タグ。それぞれに重み −1 / 0 / +1 / +2 | `category` 10種を束ねる。例: `hiking_mountaineering`→山、`lowland_walk`＋`nature_observation`→湿原・森、`water`→水辺、`culture_faith`＋`event`→信仰・歴史、`farm_food`→食、`stay_relax`→温泉、`snow`→雪、`cycling_drive`→ドライブ・自転車 | 12編 4.4 の `f_interest` を、Jaccard ではなく**重みの合計を0〜1に正規化した値**にする。重みが −1 の関心は大きく減点する（除外はしない） |
| **体力・難しさ** | らく／ふつう／しっかり | `fitness`（F1〜F5）、`difficulty`（L1〜L5）、`duration_band` | 既存の `f_effort` の基準値を動かす。ゲーティングの体力条件は別で、自己申告の上振れ対策（12編 4.4）はそのまま |
| **ペース** | ゆったり（1〜2件）／標準（2〜3件）／たくさん（3〜4件） | `duration_band`、行程の件数 | 組み立て（4.5）の件数の上限 |
| **物語** | 重視する／ふつう | `narrative_ids` | `f_narrative` の重みを 0.10→0.25 に切り替える（12編 4.4 の「信仰・歴史目的」と同じ） |
| **見送り**（自動） | 体験 ID の集合 | `id` | このセッションでは候補から外す（成立可否とは別。理由は保持する） |

- 「屋内・屋外」と「天候依存度」は嗜好の軸にしない。**天気で決まる**（12編 5.4。雨の日版は常に出す）。「屋内がいい」と言われたら、批評として一時的に雨の日版を前に出す扱いにする
- 「定番か穴場か」の軸は、`crowding` のデータが12件にしかないため、最初の版では入れない
- プロファイルは JSON で20行程度。氏名・年齢・位置などの個人情報は含めない。同行者・車の有無などは「条件」（12編 4.1）として別に持ち、嗜好と混ぜない

```json
{
  "interests": {"mountain": 0, "wetland_forest": 2, "water": 0, "faith_history": 1,
                "food_sake": 0, "onsen": 0, "snow": 0, "drive_cycle": -1},
  "effort": "normal",
  "pace": "standard",
  "narrative": "normal",
  "dismissed": ["ACT-0101"],
  "source": {"wetland_forest": "chip", "faith_history": "text", "drive_cycle": "feedback"}
}
```

`source` は「なぜその値になったか」（チップ／自由文／反応）を持つ。表示と取り消しに使う。

### 3.4 反応から学ぶ方法（シンプルさ優先）

**バンディットや機械学習は入れない。**反応を軸の移動に写す、決まった規則だけで動かす。

| 反応（UI） | 信号の強さ | コードによる更新 |
| --- | --- | --- |
| 体験に 👍（「いいね」） | 強い正 | その体験の関心タグ +1（上限 +2） |
| 体験の「外す」＋理由チップ（**興味がない**／きつそう／遠い・移動が大変／行ったことがある） | 強い負 | 「興味がない」→ 関心タグ −1 と見送りに追加。「きつそう」→ 体力を1段下げる。「遠い」→ エリアの制約を強める。「行ったことがある」→ 見送りに追加するだけ（嗜好は動かさない） |
| 理由なしの差し替え（「別のにして」） | 弱い負 | **見送りに追加するだけ。**同じ関心タグで2回続いたら −1 |
| 直し方の提案（12編 5.2）を押す：「もっと楽に」「雨の日版」「車なしで」に加えて**「もっと○○を」「○○は外して」** | 批評 | 対応する軸を1段動かす |
| 自由文の批評（「もっと静かなところ」「子どもが飽きないもの」） | 批評 | LLM が**列挙値の差分**に写す（例: `{"effort": "-1"}`、`{"interests": {"onsen": "+1"}}`）。写せないものは軸を動かさず、検索（既存の search_knowledge）に回す |
| 行程を採用（「これでいい」） | 正（全体） | 学習には使わない（終わりの合図として評価に記録するだけ） |

- 根拠:
  - 明示的な反応は軽いほど量が増える（Netflix）
  - 暗黙の信号は弱く扱う（Hu ら）
  - 批評は数往復で収束する（Reilly ら）
  - 理由チップは、却下を「方向」に変える最小の入力である（Chen & Pu の「システムが提案する批評」）
- **更新のたびに、ゲーティングから組み立てまでを最初からやり直す**（14編・Flex-TravelPlanner）。前の行程を部分的に手直ししない
- **会話全体から嗜好を読み直さない。**プロファイルの差分だけを積み上げる。LLM に毎回履歴から嗜好を再推定させると、ぶれて説明もできなくなる
- **保存の範囲**

| 段階 | 保存先 | 内容 |
| --- | --- | --- |
| 既定 | **セッション内**（クライアントの状態）。リロードで消える | プロファイル JSON を会話の履歴と一緒にリクエストへ載せる。サーバは状態を持たないまま |
| 任意（後で追加） | **localStorage**（この端末だけ）。「この端末に好みを覚える」を利用者がオンにしたときだけ | プロファイル JSON のみ。会話本文は保存しない。表示・全消去・オフの3操作を付け、「この端末にのみ保存し、サーバには残しません」と明示する（ChatGPT・Gemini・Claude の標準形、EDPB の端末内の考え方、Awad & Krishnan） |
| 入れない | サーバ側の記憶、利用者をまたぐ集計 | 認証なし・個人情報なしの方針と、状態を持たないサーバの設計に反する |

### 3.5 LLM とコードの分担

| 処理 | 担当 | 備考 |
| --- | --- | --- |
| 自由文 → 軸の値（列挙値）の抽出 | **LLM**（ツール引数のスキーマで値を固定する） | 写せない語は捨てて、復唱で確認する。体験名や ID は出させない（He ら：小さいモデルは存在しないものを作る） |
| 批評の一言 → 軸の差分 | **LLM**（同じスキーマの差分版） | Bursztyn ら |
| チップ・👍・外す・理由チップ → 軸の更新 | **コード**（3.4 の規則表） | LLM を通さない |
| スコア、順位、多様化、行程の組み立て | **コード**（12編 4.4〜4.5） | 嗜好は `f_interest`・`f_effort`・`f_narrative` の重みと、件数の上限にだけ効く |
| 「なぜこれを選んだか」の理由 | 理由の**コード（どの因子が効いたか）はコード**が出し、文面は **LLM**（または定型文） | スコアの内訳で最も大きい因子を返す。LLM が理由を作文しない |
| 嗜好の要約表示 | **コード**（JSON からチップを描画）＋任意で LLM の1文 | 表示の正本は JSON。文は飾りにとどめる |

> **計画41（2026-10-28）の追記：状況に合わせて聞く問い**（21編 §21.43）。最初のプランの前に、コードがその人の状況（雨の予報・見ごろ・選んだ体験の予約やクマの注意・弱い同行者・前の会話のプラン）から問いの候補を作り、
> 答えでプランが変わるものだけを残す（計画35 の情報の価値）。LLM は候補から1つを選び、言い方を書く（事実はコードが検証）。表の「LLM とコードの分担」では、**問いの候補と事実はコード、選ぶことと言い方は LLM** にあたる。
> 雨・見ごろ・前回との重なりへの答えは会話をまたぐ嗜好 `learned` に残し、次の会話では同じ問いを「前回は〜でした。今回も同じでよいですか？」の確かめにする（聞かずに置かない。値を推して黙って使わない）。
> 答えから価値（6つ）や関心は推さない（「雨でも外を歩きたい」を「体を動かす」にしない）。

### 3.6 利用者への見せ方

1. **行程の上に「好みカード」を1行で出す**
   - 例: `好み：湿原・森 ◎　信仰・歴史 ○　体力ふつう　ゆったり　［変更］`
   - 前提の行（車・大人など）と並べる。チップを押せば、その場で ◎→○→なし→× と切り替わる（別画面にしない。Jannach ら）
   - 自由文から推定した値には「推定」の印を付ける（Balog ら：推定の文は外れやすい）
2. **各体験に短い理由を1つだけ添える**
   - 例: 「湿原・森がお好きとのことなので」「物語のつながり：元滝伏流水と同じ“水の道”」
   - 統計値やスコアは見せない（Herlocker ら）。理由は最大の因子1つだけにする。好みと関係なく季節で選んだものは「今が見ごろなので」と書き、嗜好のせいにしない
3. **1枠は「好みの外」を明示して入れる**（候補が足りるときだけ）
   - 例: 「ふだんの好みとは違いますが、この時期だけの○○です」
   - 同じ関心タグは1日に2件まで（Ziegler ら、TikTok）。嫌い（×）にした関心は、この枠にも入れない
4. **反応した直後に、何が変わったかを1行で返す**
   - 例: 「『きつそう』を受けて、体力を“らく”にして組み直しました［元に戻す］」
   - 元に戻せることが、訂正をためらわせない条件である（Jannach ら）
5. **嗜好がないときも同じ表示にする**
   - 例: `好み：まだ聞いていません（季節のおすすめ順）［選ぶ］`

### 3.7 段階的な導入案

| 段階 | 入れるもの | 入れないもの（理由） |
| --- | --- | --- |
| **v1（最初の版）** | 関心チップ（任意）／自由文からの軸の抽出／好みカード（見る・直す）／理由1つの表示／「外す」＋理由チップ4種／直し方の提案に「もっと○○を」を追加／同じ関心は1日2件まで／セッション内のみ | 👍ボタン（「外す」と直し方だけで嗜好は動かせる。UI の部品を増やさない）、端末保存、好みの外の枠 |
| **v1.1** | 👍／好みの外の1枠／変更の1行通知と「元に戻す」 | — |
| **v2** | 「この端末に好みを覚える」（localStorage、任意、表示・消去・オフ） | サーバ保存 |
| **後で検討** | 写真で関心を選ぶ初期画面（Neidhardt ら。写真の権利と用意の手間がかかる）／定番・穴場の軸（`crowding` の整備後）／利用者全体の匿名の採用率を事前分布に使う（ログ収集の方針を別に決める必要がある） | 個人ごとのバンディット（試行が少なすぎる） |

---

## 4. 評価方法の提案

14編 4章・12編 S8 の評価（成立可否・全件検証）に、次の4つを足す。

| # | 何を測るか | 方法 | 合格の目安（案） |
| --- | --- | --- | --- |
| E1 | **嗜好の抽出の正確さ** | 嗜好を含む発話を50件ほど作り、正解の軸の値を人が付ける（「静かな湿原が好き、きつい山はちょっと」→ 湿原・森 +、山 −、体力 らく）。LLM の出力と軸ごとに一致を見る。写せない語を作り出していないかも見る | 軸ごとの一致率、および**存在しない値の生成が0件**であること |
| E2 | **嗜好の反映度** | 同じ条件（日付・同行者・車）で嗜好だけを変えたプロファイルを用意し、行程に「好みの関心タグ」の体験が入る割合を、嗜好なし（既定）と比べる。嫌い（×）の関心が入った件数も数える | 好みの体験の割合が既定より高いこと、×の関心は0件、**成立可否の違反は0件**（嗜好で判定が変わらないこと） |
| E3 | **学習の効果（往復数）** | 隠れた嗜好を持つ模擬利用者を規則で作る（例:「湿原が好き・体力らく」）。行程を見て、規則で反応させる（嫌いなら理由つきで外す、合えば採用）。**採用までの往復数**を数える（批評型推薦の評価の方法） | 採用までの中央値が3往復以内。学習なし（毎回既定に戻す）より少ないこと |
| E4 | **利用者体験** | 少人数（5〜10人）の利用テスト。①好みカードの値に「合っている」と答えた割合（Balog らの同意率に相当）、②最初の案が出るまでの時間と質問数、③修正の回数、④「なぜこれか」が分かったか、押し付けがましくないか（5段階） | ①は v1 の基準値として記録する。②の質問は訪問日のみ（0〜1問） |

- E1〜E3 は自動で回せるので、既存の eval の仕組み（`eval/`）に足す
- E3 の模擬利用者は、LLM ではなく規則で作る。結果を再現可能にするためである
- 多様性の確認として、行程の中の関心タグの種類数と「好みの外」の枠が入った率を、E2 と一緒に記録する

---

## 5. 参考文献

| # | 書誌 | 年月・会議 | URL |
| --- | --- | --- | --- |
| 1 | Christakopoulou, K., Radlinski, F., Hofmann, K. Towards Conversational Recommender Systems | KDD 2016（2016-08） | https://www.kdd.org/kdd2016/papers/files/rfp0063-christakopoulouA.pdf |
| 2 | Sun, Y., Zhang, Y. Conversational Recommender System | SIGIR 2018（2018-07） | https://arxiv.org/abs/1806.03277 |
| 3 | Lei, W. et al. Estimation-Action-Reflection: Towards Deep Interaction Between Conversational and Recommender Systems | WSDM 2020（2020-02） | https://arxiv.org/abs/2002.09102 |
| 4 | Jannach, D., Manzoor, A., Cai, W., Chen, L. A Survey on Conversational Recommender Systems | ACM CSUR 54(5), 2021 | https://arxiv.org/abs/2004.00646 |
| 5 | Sanner, S., Balog, K., Radlinski, F., Wedin, B., Dixon, L. Large Language Models are Competitive Near Cold-start Recommenders for Language- and Item-based Preferences | RecSys 2023（2023-09） | https://arxiv.org/abs/2307.14225 |
| 6 | Radlinski, F., Balog, K., Diaz, F., Dixon, L., Wedin, B. On Natural Language User Profiles for Transparent and Scrutable Recommendation | SIGIR 2022（2022-07。arXiv 2022-05） | https://arxiv.org/abs/2205.09403 |
| 7 | He, Z. et al. Large Language Models as Zero-Shot Conversational Recommenders | CIKM 2023（2023-10） | https://arxiv.org/abs/2308.10053 |
| 8 | Li, B. Z., Tamkin, A., Goodman, N., Andreas, J. Eliciting Human Preferences with Language Models | arXiv 2023-10（掲載先は未確認） | https://arxiv.org/abs/2310.11589 |
| 9 | Neidhardt, J., Seyfang, L., Schuster, R., Werthner, H. A picture-based approach to recommender systems | Information Technology & Tourism 15(1):49–69, 2015-03（要旨のみ） | https://link.springer.com/article/10.1007/s40558-014-0017-5 |
| 10 | Sertkan, M., Neidhardt, J., Werthner, H. Eliciting Touristic Profiles: A User Study on Picture Collections | UMAP 2020（2020-07） | https://ar5iv.arxiv.org/html/2006.05172 |
| 11 | Rashid, A. M. et al. Getting to Know You: Learning New User Preferences in Recommender Systems | IUI 2002（2002-01） | https://files.grouplens.org/papers/voi-final.pdf |
| 12 | Zou, J., Kanoulas, E., Liu, Y. An Empirical Study of Clarifying Question-Based Systems | CIKM 2020（arXiv 2020-08。要旨のみ） | https://arxiv.org/abs/2008.00279 |
| 13 | Zou, J., Sun, A., Long, C., Aliannejadi, M., Kanoulas, E. Asking Clarifying Questions: To Benefit or to Disturb Users in Web Search? | プレプリント（掲載先・年は未確認） | https://irlab.science.uva.nl/wp-content/papercite-data/pdf/zou2022asking.pdf |
| 14 | Knijnenburg, B. P., Kobsa, A. Making Decisions about Privacy: Information Disclosure in Context-Aware Recommender Systems | ACM TiiS 3(3), 2013 | https://ics.uci.edu/~kobsa/papers/2013-TIIS-Kobsa.pdf |
| 15 | Hu, Y., Koren, Y.（, Volinsky, C.） Collaborative Filtering for Implicit Feedback Datasets | ICDM 2008（共著者と会場は PDF の範囲では未確認） | http://yifanhu.net/PUB/cf.pdf |
| 16 | Jawaheer, G., Szomszor, M., Kostkova, P. Comparison of Implicit and Explicit Feedback from an Online Music Recommendation Service | HetRec 2010 | https://discovery.ucl.ac.uk/10088957/ |
| 17 | Jawaheer, G., Szomszor, M., Kostkova, P. Characterisation of Explicit Feedback in an Online Music Recommendation Service | RecSys 2010 | https://discovery.ucl.ac.uk/10088997/ |
| 18 | Rajaraman, S. Five Stars Dominate Ratings | YouTube Official Blog, 2009-09-22 | https://blog.youtube/news-and-events/five-stars-dominate-ratings/ |
| 19 | Sawers, P. Netflix ditches 5-star rating system for thumbs up and thumbs down | VentureBeat, 2017-04-05 | https://venturebeat.com/2017/04/05/netflix-ditches-5-star-rating-system-for-thumbs-up-and-thumbs-down |
| 20 | Perez, S. Netflix adds a 'Two Thumbs Up' button | TechCrunch, 2022-04-11 | https://techcrunch.com/2022/04/11/netflix-adds-a-two-thumbs-up-button-in-effort-to-learn-what-users-love-not-just-like |
| 21 | Li, L., Chu, W., Langford, J., Schapire, R. E. A Contextual-Bandit Approach to Personalized News Article Recommendation | WWW 2010 | https://arxiv.org/abs/1003.0146 |
| 22 | Chapelle, O., Li, L. An Empirical Evaluation of Thompson Sampling | NIPS 2011 | https://proceedings.nips.cc/paper_files/paper/2011/file/e53a0a2978c28872a4505bdb51db06dc-Paper.pdf |
| 23 | Chen, L., Pu, P. Critiquing-based recommenders: survey and emerging trends | UMUAI 22(1-2):125–150, 2012-04（要旨のみ） | https://scholars.hkbu.edu.hk/en/publications/critiquing-based-recommenders-survey-and-emerging-trends-2/ |
| 24 | Reilly, J., McCarthy, K., McGinty, L., Smyth, B. Dynamic Critiquing | LNCS（ECCBR 2004 と思われるが未確認） | https://static.aminer.org/pdf/PDF/000/200/043/dynamic_critiquing.pdf |
| 25 | Reilly, J., Zhang, J., McGinty, L., Pu, P., Smyth, B. Evaluating Compound Critiquing Recommenders: A Real-User Study | ACM EC 2007（2007-06） | https://www.site.uottawa.ca/~nelkadri/CSI5389/Papers/35-Compound_Critiquing_Recommenders.pdf |
| 26 | Antognini, D., Faltings, B. Fast Multi-Step Critiquing for VAE-based Recommender Systems | RecSys 2021 | https://arxiv.org/abs/2105.00774 |
| 27 | Bursztyn, V. et al. "It doesn't look good for a date": Transforming Critiques into Preferences for Conversational Recommendation Systems | EMNLP 2021（要旨のみ） | https://arxiv.org/abs/2109.07576 |
| 28 | Ramos, J., Rahmani, H. A., Wang, X., Fu, X., Lipani, A. Transparent and Scrutable Recommendations Using Natural Language User Profiles | ACL 2024（arXiv 2024-02。要旨のみ） | https://arxiv.org/abs/2402.05810 |
| 29 | Zeff, M. OpenAI updates ChatGPT to reference your other chats | TechCrunch, 2025-04-10 | https://techcrunch.com/2025/04/10/openai-updates-chatgpt-to-reference-your-other-chats/ |
| 30 | Li, A. Gemini personal context | 9to5Google, 2025-08-13 | https://9to5google.com/2025/08/13/gemini-personal-context/ |
| 31 | Anthropic. Memory（Claude 公式ブログ） | 2025-09（2025-10 に対象を拡大） | https://claude.com/blog/memory |
| 32 | Hidasi, B., Karatzoglou, A., Baltrunas, L., Tikk, D. Session-based Recommendations with Recurrent Neural Networks | ICLR 2016 | https://arxiv.org/abs/1511.06939 |
| 33 | 総務省. 外部送信規律 FAQ | 2023-06-16 施行（2026-10-11 閲覧） | https://www.soumu.go.jp/main_sosiki/joho_tsusin/d_syohi/gaibusoushin_kiritsu_00002.html |
| 34 | EDPB. Guidelines 2/2023 on Technical Scope of Art. 5(3) of ePrivacy Directive | 2023-11（意見募集版） | https://www.edpb.europa.eu/system/files/2023-11/edpb_guidelines_202302_technical_scope_art_53_eprivacydirective_en.pdf |
| 35 | Elahi, M., Ricci, F., Rubens, N. A survey of active learning in collaborative filtering recommender systems | Computer Science Review 20:29–50, 2016-05（要旨のみ） | https://doi.org/10.1016/j.cosrev.2016.05.002 |
| 36 | Tintarev, N., Masthoff, J. Evaluating the effectiveness of explanations for recommender systems | UMUAI 22(4-5):399–439, 2012-10 | https://aura-test.abdn.ac.uk/handle/2164/2690 |
| 37 | Herlocker, J. L., Konstan, J. A., Riedl, J. Explaining Collaborative Filtering Recommendations | CSCW 2000（2000-12） | https://files.grouplens.org/papers/explain-CSCW.pdf |
| 38 | Pu, P., Chen, L. Trust building with explanation interfaces | IUI 2006（2006-01。要旨のみ） | https://doi.org/10.1145/1111449.1111475 |
| 39 | Kunkel, J., Donkers, T., Michael, L., Barbu, C.-M., Ziegler, J. Let Me Explain: Impact of Personal and Impersonal Explanations on Trust in Recommender Systems | CHI 2019（2019-05。要旨のみ） | https://doi.org/10.1145/3290605.3300717 |
| 40 | Balog, K., Radlinski, F., Arakelyan, S. Transparent, Scrutable and Explainable User Models for Personalized Recommendation | SIGIR 2019（2019-07） | https://research.google/pubs/transparent-scrutable-and-explainable-user-models-for-personalized-recommendation/ |
| 41 | Nunes, I., Jannach, D. A systematic review and taxonomy of explanations in decision support and recommender systems | UMUAI 27(3-5):393–444, 2017（arXiv 2020-06） | https://arxiv.org/abs/2006.08672 |
| 42 | Ziegler, C.-N., McNee, S. M., Konstan, J. A., Lausen, G. Improving Recommendation Lists Through Topic Diversification | WWW 2005（2005-05） | https://archives.iw3c2.org/www2005/proceedings/docs/p22.pdf |
| 43 | Kaminskas, M., Bridge, D. Diversity, Serendipity, Novelty, and Coverage | ACM TiiS 7(1), 2016-12（要旨のみ） | https://doi.org/10.1145/2926720 |
| 44 | Nguyen, T. T., Hui, P.-M., Harper, F. M., Terveen, L., Konstan, J. A. Exploring the Filter Bubble: The Effect of Using Recommender Systems on Content Diversity | WWW 2014（2014-04。要旨とブログ） | https://grouplens.org/blog/taking-recommendations-improves-consumption-diversity-a-surprise-result-from-exploring-the-filter-bubble-and-movielens/ |
| 45 | Carbonell, J., Goldstein, J. The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries | SIGIR 1998（ポスター）／TIPSTER 1998-10 | https://aclanthology.org/X98-1025.pdf |
| 46 | TikTok. How TikTok recommends videos #ForYou | 2020-06-18 | https://newsroom.tiktok.com/en-us/how-tiktok-recommends-videos-for-you |
| 47 | Anderson, A. et al. Algorithmic Effects on the Diversity of Consumption on Spotify | WWW 2020（数値は未確認） | https://research.atspotify.com/publications/algorithmic-effects-on-the-diversity-of-consumption-on-spotify/ |
| 48 | Harper, F. M. et al. Putting Users in Control of their Recommendations | RecSys 2015（2015-09） | http://files.grouplens.org/papers/harper-recsys2015.pdf |
| 49 | Jannach, D., Naveed, S., Jugovac, M. User Control in Recommender Systems: Overview and Interaction Challenges | EC-Web 2016（数値は同グループの章で二次確認） | https://web-ainf.aau.at/pub/jannach/files/BOOK_CHAPTER_PERSONALIZED_HCI_2019.pdf |
| 50 | Knijnenburg, B. P., Bostandjiev, S., O'Donovan, J., Kobsa, A. Inspectability and Control in Social Recommenders | RecSys 2012（2012-09） | https://ics.uci.edu/~kobsa/papers/2012-RecSys-Kobsa.pdf |
| 51 | Awad, N. F., Krishnan, M. S. The Personalization Privacy Paradox | MIS Quarterly 30(1):13–28, 2006-03（要旨のみ） | https://doi.org/10.2307/25148715 |

### 確認できなかった事項

- 旅行・観光の文脈で「最初の質問数と離脱率・満足度」の関係を定量化した研究
- LLM で自由文を嗜好の属性（スロット）に写すときの正解率を、観光・推薦で示した数値
- 観光の行程推薦で、説明や透明性を評価した利用者実験。Muhammad, Lawlor, Smyth（IUI 2016）の説明研究も扱う領域が確認できず、本文から外した
- 属性の重みの更新を、少数の反応で評価した観光の研究
- McNee ら 2003（嗜好を聞く画面の比較）の本文と数値。Netflix・Spotify の「3つ選んで」型初回設定の公式資料
- Netflix の「評価数200%増」のテスト条件（規模・期間・比較対象）。YouTube の星評価の分布の実数値
- OpenAI・Google の記憶機能の一次資料（報道記事で確認した）
- Pu & Chen 2006、Kunkel ら 2019、Kaminskas & Bridge 2016、Nguyen ら 2014、Chen & Pu 2012、Elahi ら 2016 の本文中の数値（要旨のみ確認）
- Jannach ら 2016 の Amazon 調査の参加者数（数値は同グループの章による二次確認）
- EDPB ガイドライン 2/2023 の最終版の文言。日本の個人情報保護法（個人関連情報）と localStorage の関係の一次資料
- Instagram・TikTok の「おすすめのリセット」機能の公式ページ（取得できなかった）
