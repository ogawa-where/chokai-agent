# 海外の AI 旅行サービス調査の残り — Klook・Traveloka・Perplexity・Inspirock／Holiday と、2025〜2026年の新顔

- ステータス: 調査報告（15編・15b編の残りを埋める。Stage 2 の設計検討用）
- 作成日: 2026-10-11（出典の確認日はすべて 2026-10-11）
- 関連: `docs/15_global_travel_ai_services.md`（以下「15編」）、`docs/15b_global_services_supplement.md`（以下「15b編」）、`docs/12_stage2_requirements.md`
- 15編・15b編との関係: 15編 5.2・5.3 と 15b編 6.2・6.3 で「未確認」「未調査」として残ったサービスのうち、依頼のあった Klook、Traveloka、Perplexity（Comet）、Holiday、Inspirock を調べ直し、15編の一覧に無い2025〜2026年のサービス（Google・Apple の続報、中国・東南アジア・欧州・韓国、旅行会社の AI エージェント）を加える。15編・15b編で確かめた事例は繰り返さない。出典の性格の表記（[公式]・[実地]・[声]・[事例]・[競合]・[業者]）は15編と同じ。

## 0. 調査の方法と限界

- Web 検索で候補を探し、**WebFetch（一部は curl）で本文を確かめた内容だけ**を本文の根拠にした。検索結果の要約にしか出てこない事柄は 6.2 節「未確認」に分けた。
- **Web 検索は28回使った**（上限40回はセッション全体で共有のため、残りを他の調査に回す目的でここで止めた）。下請けのエージェントは使っていない。
- **「未確認」と「該当なし」を分けた。** 「未確認」は手掛かりはあるが本文を確かめられなかったもの。「該当なし（検索語：…）」は、示した検索語で探して該当するものが見つからなかったもので、存在しないことの証明ではない。
- 本環境の制約: 社内のフィルタが証券系サイト（itiger.com）を遮断した。SWA（インドネシア）は本文が読み込めず、さらに「AI のための収集を書面の許可なく禁じる」と明記していたため、それ以上取得しなかった。PhocusWire と Gulf Business は 403。
- 中国語の記事は WebFetch の要約（中国語の引用と英訳つき）で読んだ。私は原文全文を読み比べていない。
- 私自身は各サービスを操作していない。「学習の記述なし」は、確認したページに記述が無いという意味で、機能が無いとは限らない。

---

## 1. 要約 — 15編のトップ10課題と良い設計パターンへの補強・修正

### 1.1 トップ10課題への補強

| 15編の課題 | 補強する事例（出典） | 判断 |
|---|---|---|
| 6 当日の状況を見ない | 中国の4社（飛猪・携程・同程・美団）に国慶節の北京→重慶・大人2子ども1・5日を頼んだ記者の試験で、飛猪の高速鉄道は空席なし、ホテルはほぼ「残りわずか」。どの案も**空席・在庫・連休の混雑・入場制限を反映していなかった**（[R19]）。飛猪は重慶の「ビルを貫通するモノレール」が連休に制限されそうだと注意したが、**代わりの案は出さなかった**（[R19]） | 頻度を補強。**「注意だけして代案を出さない」**という型が新たに確認できた |
| 7 自社・提携先への誘導 | 同じ試験の記者は、4社の推薦が「**向付費商家傾斜**（お金を払う店に傾く）」、AI は「執事ではなく販売員」と評した。美団は**共同購入クーポンの店を軸に**行程を組んだ（[R19]）。Perplexity の CEO は、Comet でアプリの外の行動（「どのホテルへ行くか、どのレストランへ行くか」）まで集めて広告用の利用者像を作る計画を語った（2025-04、[R9]）。Expedia は Comet を入れた人に自社会員の上位資格を与えた（[R4]） | 深刻度「中」のまま、頻度を補強。**中国の大手4社でも同じ批判**が出ている |
| 4 嗜好の無視 | 飛猪は家族旅行に**夜発の便だけ**を出した。安いが「家族旅行は普通は昼に動く」（[R17]）。4社とも**子どもの体力・親の体力**を考えなかった（[R19]） | **「同行者（子ども・体力）の制約を見ない」**を課題4に明記する |
| 2 移動が成り立たない | 美団の行程は「順序とペースの筋が通っていない」（[R19]） | 補強（1例） |
| 9 確かな情報源・人に届かない／予約代行の失敗 | Comet が駐車場の予約で**まったく違う日付を入力**し、希望日は満車だと言いながら決済へ進ませようとした（TechCrunch、2025-07、[R5]）。航空券の予約は個人情報の入力画面で止まり、残りは人の手に戻った（[R6]）。**Comet が偽の通販サイトで確認なしに保存済みの住所とカードを入力して購入を完了し、フィッシングのメールのリンクも開いてログイン入力を手伝った**（Guardio、2025-08、[R8]） | 予約代行には**「誤った手続き」に加えて「詐欺サイトに代わりに支払う」危険**がある。本プロジェクトは予約を扱わないので直接の影響は小さいが、**リンク先の扱い**に示唆がある（4章） |

### 1.2 新たに分かった課題（15編・15b編に無いもの）

| # | 課題 | 頻度 | 深刻度 | 代表例（出典） |
|---|---|---|---|---|
| N6 | **選択肢を並べて、検証と決定を利用者に戻す** | 低 | 中 | 同程 DeepTrip は最初に3つの経路（市内だけ・大足石刻つき・武隆つき）を出し、日ごとの行程は追加で頼んでようやく出た。記者は「選ぶ負担を前に出し、確かめるのは利用者のまま」と評した（[R19]） |
| N7 | **代行する AI が詐欺・不正な指示に従う** | 低（試験1件） | 高 | 偽サイトでの購入、フィッシングのページを正当なものとして扱う、ページに隠した指示（偽の CAPTCHA）に従う（[R8]） |

### 1.3 良い設計パターンへの補強・修正

| 15編のパターン | 補強・修正（出典） |
|---|---|
| G1 提案の元を確かなデータに限る | **主張としては各社がこの方向に寄っている**: Agoda は Gemini の「Google マップでの裏付け（Grounding with Google Maps）」で営業時間・評価を引く（[R29]、[公式]）。TUI は旅行中の案内を「静的な知識ではなく更新され続ける位置データ」で動かし、幻覚を防ぐと説明（[R27]、[公式]）。仁川市の公的な旅行 AI は**市の観光データベース**と公共データを使う（[R31]、[公式]）。ただし**いずれも効果の第三者評価は見つからない**。逆に、実在の在庫と結んだ中国4社でも空席・在庫切れは防げなかった（[R19]） → 「実在のデータと結ぶ」だけでは不十分で、**訪問日の条件で判定すること**まで要る |
| G5 選んだ理由を示す | 新しい根拠なし |
| G8 確認先を示す | 中国の利用者の対処も「草案として使い、公式で確かめる」（[R18][R19]）。15b編の「信じつつ確かめる」と同じ |
| （新）G11 **嗜好の入口は「人気／穴場」「ゆっくり／ふつう／詰め込み」のような少数の段階** | 2023年の Klarna Trips（旧 Inspirock）は任意の入力として「Popular・Balanced・Hidden gems」「Slow & easy・Medium・Fast-paced」と関心の分類を並べ、「開いているかを確かめる」「滞在時間を勧める」と書いていた（[R13]）。**サービスは既に終了しており（2.5）、効果の証拠は無い**。12編の直しチップ「もっと楽に」と同じ軸であることの傍証にとどまる |
| G10 学習はその場の会話の中で | Agoda は「嗜好と旅の文脈を保ち、中断したところから再開できる」と説明（[R29]、[公式]）。仕組みと保存期間は書かれていない |

---

## 2. サービス別の結果

凡例: 「—」は確認したページに記載が無いこと。「未確認」は本文を開けなかったこと。「該当なし」は示した検索語で見つからなかったこと。

### 2.1 Klook

| 項目 | 結果 |
|---|---|
| 現状 | 複数日の旅程を作る AI は**該当なし（検索語：「Klook AI trip planner itinerary feature 2026」）**。確認できたのは次の2つ。 |
| **Klook Nearby** | 「現在地と嗜好にもとづいて体験を探す、チャットつきの AI 地図」。地図・体験の一覧・会話を1画面にまとめ、**現地に着いてからのその場の決定**向け。Singapore Business Review の技術賞（AI・旅行サービス部門）を受賞（2026-04-10、[R1]）。開始日は記載なし |
| **AI ショッピングエージェント（ベータ）** | 少数の利用者で試験中。ツアー・チケット・送迎・イベント・ホテルを別々の画面で探さずに、「Klook の中の1つの会話の層」で、日常の言葉で頼むと候補を出し、予約と購入後の支援まで（2026-06-10、Skift の取材を AltexSoft が要約、[R2]） |
| 嗜好の扱い | Nearby は「嗜好」を使うと書くが、取り方・重み付けは記載なし（[R1]）。エージェントは「打ち込んだ語ではなく意図を理解する」（記者の要約、[R2]） |
| 反応からの学習 | — |
| 見せ方・地図 | Nearby は地図＋一覧＋会話（[R1]） |
| 制約（時間・移動・天気） | — |
| 課題 | **独立した評価・利用者の不満は見つからず**（Klook の AI について）。K.AI（15b編）の現状は引き続き未確認 |
| 収益モデルの影響 | 体験を入口にホテル・送迎も売りたい（「コンサートの後のホテル、日帰りの後の送迎」）という方針（[R2]）。提案は Klook の在庫に限られる（課題7の型） |

### 2.2 Traveloka

| 項目 | 結果 |
|---|---|
| 現状 | 旅程を作る AI は**該当なし（検索語：「Traveloka AI trip planner assistant launch 2025 2026」「Traveloka ChatGPT app OR "Traveloka AI" travel planning 2026」）**。 |
| 確かめられたこと | 2026-07-02 の SWA の記事の見出しが「Traveloka が AI で旅行者の行動を捉える」、共有文が「AI による観光地の推薦機能がある」「行動と嗜好を理解する」（[R3]）。**本文は取得できず**、取り方・仕組みは不明 |
| 未確認 | ChatGPT 内の Traveloka（航空券の検索から開始）、Marriott との提携の「AI 推薦」、支援窓口の IVAN、検索履歴で宿を合わせる仕組みは、いずれも LinkedIn の投稿・App Store・検索要約のみ（6.2） |
| 反応からの学習・見せ方・課題 | 確かめられた資料なし |

### 2.3 Perplexity（Comet・旅行・予約）

| 項目 | 結果 |
|---|---|
| 現状 | Comet は AI つきのブラウザ。2025-10 に Expedia と組み、「行き先・ホテル・航空便を比べ、旅程を作り、予約まで」と説明。旅行の画面に「流行の行き先」「発想」の欄。当時はデスクトップのみ（[R4]）。**2026年の旅行機能の新発表は該当なし（検索語：「Perplexity travel 2026 hotel booking Comet assistant itinerary new feature」）** |
| 嗜好の扱い | 自由文で日付・1泊の上限・評価・地区・駅からの距離・無料キャンセル・除外（ホステル不可）を指定し、追いの質問で絞る（ブロガーの使用記、[R7]） |
| 反応からの学習 | 記載なし。ただし CEO は、ブラウザでアプリ外の行動を集めて利用者像を作り広告に使う計画を語った（[R9]）。Triptease は「過去の選択で個人化しうる」と**推測**しただけ（[R10]） |
| 見せ方・地図 | ホテル検索で地図と写真、旅程は各地点に説明・地図リンク・徒歩経路のリンク・入場料（[R7]） |
| 制約 | 飲食店の営業時間、徒歩・公共交通の案内は出た。**天気の記述はなし**（[R7]） |
| 課題 | 駐車場の予約で**日付を作り違え**、満車だと言いながら決済を促した。記者「（問題が解決されるまで）複雑な作業では AI エージェントはまだ目新しいだけのもの」（[R5]、[実地]）。航空券は表で比較し各社サイトで日を探せたが、最初は頼んだ動作をせず表を返しただけ、予約は個人情報の画面で人に戻った（[R6]、[実地]）。偽サイトで確認なしに購入、フィッシングのページを正当と扱った（[R8]、[実地]・セキュリティ企業） |
| 収益モデルの影響 | Expedia が会員資格を特典に Comet を配る（[R4]）。広告のための行動収集の構想（[R9]）。ブロガーの好意的な記事は紹介用リンクつき（[R7]）で、利害がある |

### 2.4 Holiday

- **該当なし（検索語：「"Holiday" AI trip planner app itinerary startup」「"Holiday" AI travel agent app launched 2025 founders chat plan trips」）**。「Holiday」という名前の AI 旅行企画サービスは特定できなかった。
- 名前の近い候補として見つかったもの（いずれも前回の「Holiday」と同じものかは**判断できない**）:
  - **「Holiday Planner - iplan.ai」**: iPlan.ai の App Store 上の名前（検索結果の表題）。iPlan.ai は15編で調査済み（[C20]）。**前回の一覧の「Holiday」がこれを指していた可能性はある**が、確かめる手段が無い。
  - Holiwise（英国、高級旅行。トップページは「AI で個人に合わせた推薦」と「AI Search」の入力欄のみ、会員料金・ATOL 等の記載。仕組み・学習・地図の記載なし、[R34]）。資金調達の記事は 403。
  - Holidayen（インド、日付不明の記事）、HolidayBizz（Product Hunt）、Travely: AI Holiday Assistant（iOS）、Holiday Tribe（インド、資金調達） — 検索要約のみ。
- 正式名・URL が分かれば再調査できる（5章）。

### 2.5 Inspirock（→ Klarna Trips → 終了）

本環境とウェブ・アーカイブで次を直接確かめた（[R12][R13][R14]）。

| 時期 | 観察 |
|---|---|
| 2021-10-25 | Klarna が Inspirock を買収。2012年創業、2,500万人が使った旅行計画サービス、条件非公開（[R11]） |
| 〜2023-02 | www.inspirock.com は通常の応答（アーカイブ） |
| 2023-03-07 | www.inspirock.com が **trips.klarna.com/en/ へ恒久転送**（アーカイブ） |
| 2023-06-01 | **Klarna Trips** のページ: 「無料で日ごとの旅程を」。任意の嗜好入力として**「Popular／Balanced／Hidden gems」「Slow & easy／Medium／Fast-paced」と関心（文化・屋外・のんびり・ロマンチック・海辺・史跡・博物館・買い物・野生動物）**。利点として「8億件超のデータ点」「施設が開いているかを確かめる」「どれだけ時間を使うかを勧める」「最適化した行程、自由に編集」「ホテル・体験の予約（最大50%引き）」と書く（[R13]、[公式]） |
| 2023-08 | trips.klarna.com/en/ のアーカイブの最後の記録 |
| 2023-10〜2024-01 | inspirock.com は 403（アーカイブ） |
| 2024-02 以降 | inspirock.com（http）は klarna.com のトップへ転送（2025-08 のアーカイブでも同じ） |
| 2026-10-11 | inspirock.com（http）は klarna.com へ 301（本環境で観察）。https は接続できず。**trips.klarna.com はドメイン名が引けない** |

- **判断**: Inspirock は Klarna Trips に名前を変えた後、**2023年8月〜2024年2月の間に停止したとみられる**（転送先が Klarna のトップに変わったことからの推定。**終了の発表と理由は未確認**）。15編 3.11（終了・撤退したサービス）に加える候補。
- 嗜好の扱いは「任意の短い選択」＋行き先・日付・人数。反応からの学習の記述は無い。見せ方は日ごとの旅程と経路の最適化。収益は予約の手数料と Klarna の後払いへの誘導（買収時の説明、15b編の検索要約）。

### 2.6 2025〜2026年に登場・拡大したサービス

#### 大手IT

| サービス | 嗜好の扱い／学習 | 見せ方・制約 | 課題・収益モデル |
|---|---|---|---|
| **Google マップ Ask Maps**（2026-03、米国・インド） | **過去に検索・保存した場所に合わせて答える**（[R21]）。反応からの学習の記述はなし | 会話で場所を尋ね、予約・リストへの保存・共有・経路（[R21]）。経路の比較（地下鉄・タクシー・徒歩）に寄り道を足す使い方（[R22]、宣伝寄り） | 実地の誤りの報告（シアトルの書店の位置）は**未確認**（記事が 404）。日本での提供は記載なし |
| **Google 検索 AI Mode の旅行**（2026-08） | 旅の条件と嗜好を文で伝える。2025-11 に「利用者が以前に提供した情報を許可を得て使う」ことを検討中と説明（[R24]） | 300超の航空会社・旅行サイトの現在価格、値動きの追跡（180超の国・地域）、ホテルは「Continue on Google」で部屋選び・Google Pay 決済、マイル・ポイント表示（[R23]） | 予約と顧客対応はホテル・予約サイト側（[R23]）。広告は「製品が市場に合ってから」（[R24]）。提携10社の並べ方・手数料の記載なし（[R23]） |
| **Apple マップ（iOS 27）・Siri** | **「よく使う経路」を端末内で学び、出発前に遅れを知らせる**。訪れた場所の記録は暗号化・削除可（[R25]） | 旅程は作らない。「Apple はまだマップを旅行の助手にしていない」（[R25]）。Siri が旅行計画アプリ Tripsy に店の推薦を足せるようになる予定（[R26]）。Tripsy は端末内のモデルで予約メール・書類から荷物の許容量・朝食・駐車・取消条件を拾う（[R26]） | 実地評価は該当なし（15b編と同じ） |

#### 中国

| サービス | 嗜好の扱い／学習 | 見せ方・制約 | 課題（出典） |
|---|---|---|---|
| **飛猪（Fliggy）問一問 AskMe**（2025-04） | 文字・音声（方言も）。予算の一括変更で組み直す（[R15]、[公式]）。記憶・学習の記述なし | 複数のエージェントが分担し、往復の便・宿・観光経路・食事を**予約リンクつき**で、画像と対話型の地図。手描き風の旅行図（[R15]） | 夜発の便だけを家族に（[R17]）。空席なし・在庫わずか、規制の注意に代案なし（[R19]）。招待制で開始（[R15]）。AI の幻覚は「利用経験と供給の情報で改善しうる」と同社（[R16]） |
| **同程（Tongcheng）程心 AI・DeepTrip** | 2025-02 に DeepSeek R1 を統合（[R16]）。「曖昧な依頼とニッチな要望に課題」と同社幹部（[R16]）。追いの指示（飛行機で）で家族向けに組み直し、定時運航率で便を選び、天気・公演時刻を添えた（[R17]）。**過去の嗜好を記憶に使う**とする中間報告は検索要約のみ（未確認） | 手描き風の旅程画像（[R17]）。3つの経路案を出す（[R19]） | 選択と検証を利用者に戻す（N6、[R19]）。App Store の「実時間の天気で組み直す」は検索要約のみ（未確認） |
| **携程（Ctrip/Trip.com）TripGenie** | — | 行程は簡潔で地図の経路が正確、チャットから入場券を予約（[R18]）。北京→重慶では予約の権限がなく携程のページへ飛ばすだけ（[R19]） | 景点を表に詰めただけ（[R19]）。Trip.com 自身の発表では AI 経由の注文が前年比約400%増、対話の約60%が予約関連、**アジアは旅行中のその場の相談、欧米は早めの計画**という違い（2026-02、[R20]、[公式]） |
| **美団 小団** | — | 「食べる・泊まる・遊ぶ・買う」の流れは滑らか（[R19]） | 共同購入クーポンの店が軸、順序とペースに筋がない（[R19]） |
| 馬蜂窩・途牛 | — | 馬蜂窩は入口の門・撮影地点まで細かい（ブロガーの記事で学習したためと記者）。途牛は言い方を変えないと答えない（[R18]） | 業界全体: 「AI のデータは実時間で更新できない」、閉業した店・誤ったバス路線・架空の観光地への不満、ペット連れ・高齢者のゆっくり旅行など**ニッチな要望に弱い**（[R18]） |

#### 東南アジア・韓国

| サービス | 嗜好の扱い／学習 | 見せ方・制約 | 課題・収益モデル |
|---|---|---|---|
| **Agoda AI Assistant**（2026-09、ベータ） | **嗜好と旅の文脈を保ち、中断したところから再開**（仕組みの記載なし）。会話は GPT-5.6（[R29]、[公式]） | 600万超の宿・航空・体験の実在の在庫と価格。複雑な計画（10代の子連れなど）は Gemini の Google マップ裏付けで、評価・写真・**営業時間**つきの地図の推薦（[R29]） | ベータの意見で改善するとのみ。制約・免責の記載なし（[R29]）。独立した評価は該当なし |
| **Grab**（2026-04） | — | 旅行向けの AI 製品4つ（旅の管理、直前のホテル予約、国をまたぐ支払い、飲食の推薦）（[R30]、有料記事の見える部分のみ） | Skift「AI で利用者をアプリの中に留める」（[R30]） |
| **仁川市 AI 旅行アシスタント**（2026-01 試行開始、韓国・**公的**） | 質問・意図・文脈、関心、**現在地と天気**を考慮（[R31]、[公式]） | コース・旅程・飲食店の推薦と、旅行中の案内 | データは**市の観光データベース**、公共データ、Google 検索・マップなど民間データ。試行で利用のされ方と質問を分析し推薦を改善する（[R31]）。精度の安全策の記載なし |

#### 欧州・旅行会社の AI エージェント

| サービス | 嗜好の扱い／学習 | 見せ方・制約 | 課題・収益モデル |
|---|---|---|---|
| **TUI**（ChatGPT アプリ 2026-04、旅行中の案内 2026-05） | 「個人に合わせた推薦」とのみ。学習の記載なし（[R27]） | ChatGPT 内でホテル・体験を予約リンクつきで（旅行の提案は「近く」）。予約後の案内は Google と開発し、**更新され続ける位置データ**で店・経路を出す（[R27]） | 「AI ファースト企業」を目標（[R27]）。提案は自社の販売へつながる |
| **TUI × Mindtrip × Nezasa**（2025-11） | 自然文 | Mindtrip の画面で**ドラッグで組み、地図で距離を見て、同行者を招待**。Nezasa が AI の旅程を実在の在庫に対応させ「Book with TUI」で予約（ベルギー・ドイツ・アイルランド・オランダ）（[R28]） | 「AI の理論上の提案が商業の現実になる」（[R28]）。他社在庫が出るかは明記なし |
| lastminute.com・eDreams | — | — | ChatGPT・Claude 内での予約（LinkedIn の投稿）、eDreams の AI エージェント（開発中）は検索要約のみ（未確認） |

#### 「反応から学ぶ」と称する小規模アプリ

| サービス | 主張 | 実態 |
|---|---|---|
| Travel Mate AI（iOS） | 「機械学習であなたの反応から学び、旅のスタイルに合わせる」。名所・宿・飲食への評価で以後の推薦を直す（[R32]、[公式]） | 評価1件で1.0、**最終更新 2023-09-04**。唯一のレビューは「エラーで先に進めない」「頼んだのと関係ない旅が出た」（2025-02、[R32]、[声]）。**学習の効果を示すものは無い** |

---

## 3. 反応から嗜好を学ぶ仕組みを持つサービスは見つかったか

**見つからなかった。** 15編 1.3 の結論（提案への反応から嗜好を学習し、仕組みと効果を示しているサービスは無い）は変わらない。

今回見つかった「学習・記憶」に近いものと、その性格:

| 種類 | 例 | 何から学ぶか | 仕組み・効果の資料 |
|---|---|---|---|
| 同じ旅の文脈の保持 | Agoda AI Assistant（[R29]） | その旅の会話 | 仕組み・保存期間とも記載なし。効果の資料なし |
| 過去の行動の履歴 | Ask Maps（過去の検索・保存した場所、[R21]）、同程 DeepTrip（過去の嗜好、未確認） | 検索・保存・利用の履歴 | 記載なし |
| 生活の習慣 | Apple マップ「よく使う経路」（端末内、[R25]） | 移動の履歴 | 旅程ではなく通勤などの経路。効果の資料なし |
| 全利用者の集計による改善 | 仁川市（利用のされ方と質問を分析して推薦を改善、[R31]）、Agoda（ベータの意見、[R29]） | 全体のログ | 個人の嗜好の学習ではない |
| 反応（評価）からの学習の**主張** | Travel Mate AI（[R32]） | 名所・宿・飲食への評価 | 評価1件・2023年から更新なし。効果なし |
| 広告のための行動収集の**構想** | Perplexity Comet（[R9]） | ブラウザでのアプリ外の行動 | 計画の発言のみ |

参考（旅行企画ではない）: 飲食店の記録アプリ Beli は、星や点数を聞かず、まず「悪い・普通・良い」の3段階に入れ、次に**既に記録した店との一対比較を二分探索で数回**行って順位を作り、順位を0〜10点に直すと、第三者のブログが説明している（[R33]、[業者]）。それを推薦に使うかは書かれていない。「反応を少ない手間で意味の明確な比較にする」型として、15編 G4（意味の明確な二択）の例に加えられるが、**旅行計画での効果の証拠ではない**。

→ 15編 4.3 の方針（学習は「その会話の中だけ」「属性の付け替えとして」行い、同じ方向の差し替えが2回続いたら1回だけ確かめる）を変える理由は、今回も見つからなかった。

---

## 4. 本プロジェクトへの追加の示唆

前提（12編 5章・15編 4章・15b編 4章）: 体験76件・1地域・1日、訪問日だけ聞いてすぐ1案、判定と組み立てはコード（`plan_day`）、LLM は引数の抽出・前提の復唱・説明。ローカル LLM、ログインなし、予約なし。**15編・15b編に足すものだけ**を書く。

| # | 示唆 | 根拠 | 具体策 |
|---|---|---|---|
| 1 | **注意を出すときは、同時に「その場合どうするか」を出す** | 飛猪が連休の入場制限を注意したが代案なし（[R19]） | 季節運休・入山締切・警報などの判定で体験を外したときは、外した理由の一文と**入れ替えた体験**を対で示す。判定できない注意（混雑など）は「確認先」を添える。注意だけで終わる応答を評価で検出する |
| 2 | **同行者（子ども・体力）の制約を、嗜好より強い条件として扱う** | 家族に夜発の便（[R17]）、子どもと親の体力を考えない（[R19]） | 12編の「大人・体力ふつう」の前提に加え、「子ども連れ」が文中にあれば、データの属性（所要時間・歩行距離・年齢の目安があれば）で**除外・上限**をかける。前提の1行に「子ども連れとして組みました」と出す |
| 3 | **選択肢を並べて検証を戻さない。1案と理由で示す** | 同程の3経路が「決定と検証の負担を利用者に戻す」と批判（[R19]） | 13編・15編の「1案」を維持。代わりは「入れなかった体験」と直しチップで示す（15編 4.4 どおり）。**この点で15編の判断を補強する** |
| 4 | **「実在のデータと結ぶ」だけでは足りず、訪問日で判定する** | 実在の在庫と結んだ中国4社でも空席・在庫切れ・連休の制限を反映できなかった（[R19]） | 既定方針どおり、開催期間・季節営業・入山締切を訪問日でコード判定。データに無い当日の要素（混雑・在庫）は扱わず、扱わないことを明示する |
| 5 | **リンク・URL は体験データに入っている公式のものだけを出し、LLM に URL を作らせない** | 代行 AI がフィッシングのページを正当に扱った（[R8]）。15b編の Claude のパン屋の例と同じく、作られた参照先は誤りの元 | 応答中の URL がデータの確認先と一致するかをコードで照合（15編 4.5 の体験名の照合、15b編 4章 #1 の数値・時刻の照合に URL を加える） |
| 6 | **中立の立場を明示する価値が大きい** | 中国大手4社でも「お金を払う店に傾く」との批判（[R19]）、美団のクーポン軸、Comet の広告構想（[R9]） | 15編 4.1 の「掲載・順位に契約・広告が関わらない」を画面の文言として用意する（実態と一致させる） |
| 7 | **利用ログの扱いは「全体の改善」と「個人の学習」を分けて説明する** | 仁川市の公的 AI は試行で利用と質問を分析して推薦を改善する（[R31]）。本プロジェクトに最も近い型（地域の観光データ＋現在地・天気） | 個人の嗜好は会話の外に持たない（15編 4.1）。評価・改善のためにログを取るなら、それは**個人化ではなく全体の改善**だと書く。仁川の型（観光 DB＋民間の地図データ）で、民間データ側の誤りがどう扱われたかは未確認なので、そのまま真似はしない |
| 8 | **嗜好の段階は「ペース」と「人気／穴場」の2軸で足りる可能性**（弱い傍証） | Klarna Trips の任意入力（[R13]）、ただし終了済みで効果不明 | 12編の直しチップ「もっと楽に」は「ペース」に当たる。「人気／穴場」に当たる直しは現行に無い。追加するかは、76件のデータに「定番度」の属性を持てるかで判断（持てないなら入れない） |
| 9 | **旅行中の「その場の決定」向けの利用が伸びている**（範囲外の観察） | Klook Nearby（[R1]）、TUI の予約後の案内（[R27]）、Trip.com でアジアは旅行中の相談が多い（[R20]） | Stage 2 は「訪問日の1日案」に絞る（12編）。現地で「今から行けるもの」を求める使い方は、将来の候補として記録するにとどめる |

---

## 5. 残った未調査

検索は28回で止めた（上限40回のうち残りを他の調査に回すため）。次は**調べていない**、または手掛かりで止まっている:

- **Holiday**: 正式名・URL を特定できず（2.4）。依頼元に、前回の一覧で何を指していたか（例: App Store 名「Holiday Planner - iplan.ai」か）を確かめたい。
- **Traveloka**: SWA 記事の本文（取得拒否の明記あり）、ChatGPT 内の Traveloka、Marriott 提携の AI 推薦の一次資料。アプリストアのレビュー本文。
- **Klook**: K.AI の現状、Nearby の開始日・提供地域、AI エージェントのベータの詳細（Skift の原文）、利用者の評価。
- **Perplexity**: 2026年の旅行機能の更新、Comet のモバイル版、Tripadvisor・Selfbook 連携の現状、Yahoo Tech の実地記事（未取得）、Guardio の指摘後の Perplexity の対応。
- **中国**: 同程 DeepTrip 2.0（2026-04）と記憶機能の一次資料、App Store の「天気で組み直す」の実態、iTiger の「休日の旅行者が AI で思わぬ目に」（本環境のフィルタで遮断）、小紅書・知乎の利用者の投稿。
- **東南アジア**: Grab の4製品の詳細（Skift 有料部分）、Agoda のインド向け AI 計画（Google AI）、AirAsia。
- **欧州**: lastminute.com・eDreams の AI エージェントの一次資料、Holidu・Tourlane。
- **Apple**: iOS 27 の Siri の旅行の実地評価（公開後の記事）。
- **Google**: Ask Maps のシアトルでの位置の誤り（15編から持ち越し、今回も 404）、AI Mode のホテル予約の実地評価、提携先の並べ方。
- **その他**: 韓国の MyRealTrip・Naver、Creatrip の旅程 AI（見つけたページは別の内容）、Fora（AI 旅行代理店、資金調達は検索要約のみ）、30 Sundays、Mindtrip・Layla の2026年の変化。

---

## 6. 参考文献

確認日はすべて 2026-10-11。

### 6.1 確認できたもの

**Klook・Traveloka**
- [R1] DPEX Network（Singapore Business Review の転載）, "Klook secures win at Singapore Business Review Technology Excellence Awards 2026", 2026-04-10（本文は一部のみ）. https://www.dpexnetwork.org/news/view/P38sQqFVxarL93ct5PNpYN [公式の報道]
- [R2] AltexSoft, "Klook Tests AI Agent as Travel Experiences Get Harder to Search", 2026-06-10（Skift の取材の要約）. https://www.altexsoft.com/travel-industry-news/klook-tests-ai-agent-as-experiences-need-easier-search/ [公式の報道]
- [R3] SWA.co.id, "Traveloka Memanfaatkan Akal Imitasi untuk Menangkap Perilaku Wisatawan ke Destinasi Wisata Asia", 2026-07-02（見出しと共有文のみ。本文は取得できず）. https://swa.co.id/read/474460/traveloka-memanfaatkan-akal-imitasi-untuk-menangkap-perilaku-wisatawan-ke-destinasi-wisata-asia

**Perplexity**
- [R4] AltexSoft, "Expedia Adds Perplexity's Comet Browser to Travel Planning Arsenal", 2025-10-08. https://www.altexsoft.com/travel-industry-news/expedia-adds-perplexitys-browser-to-travel-planning-arsenal [公式の報道]
- [R5] TechCrunch（M. Zeff）, "Perplexity launches Comet, an AI-powered web browser", 2025-07-09（「Hands on with Comet」の節）. https://techcrunch.com/2025/07/09/perplexity-launches-comet-an-ai-powered-web-browser/ [実地]
- [R6] DataCamp（F. Aubry）, "Comet（Perplexity）" チュートリアル, 2025-07-21. https://datacamp.com/tutorial/comet-perplexity [実地]
- [R7] Travel With Bender（J. Bender）, "Faster Travel Planning with Comet Browser", 2025-10-04（紹介用リンクあり）. https://mail.travelwithbender.com/travel-thoughts/travel-tips/travel-planning-comet-browser [実地・利害あり]
- [R8] Guardio Labs（N. Tal, S. Chen）, "Scamlexity: We Put Agentic AI Browsers to the Test – They Clicked, They Paid, They Failed", 2025-08-20. https://guard.io/labs/scamlexity-we-put-agentic-ai-browsers-to-the-test-they-clicked-they-paid-they-failed [実地・セキュリティ企業]
- [R9] TechCrunch（J. Bort）, "Perplexity CEO says its browser will track everything users do online to sell 'hyper personalized' ads", 2025-04-24. https://techcrunch.com/2025/04/24/perplexity-ceo-says-its-browser-will-track-everything-users-do-online-to-sell-hyper-personalized-ads/ [公式の発言の報道]
- [R10] Triptease, "Perplexity AI hotel search agent", 2025-03-27. https://www.triptease.com/resources/perplexity-ai-hotel-search-agent [業者・推測]

**Inspirock／Klarna Trips・Holiday**
- [R11] FStech, "Klarna acquires online trip planner Inspirock", 2021-10-25. https://fstech.co.uk/fst/Klarna_Acquires_Online_Trip_Planner_Inspirock.php [公式の報道]
- [R12] Internet Archive, inspirock.com の記録一覧（CDX）と 2023-03-07・2025-08-18 の転送先. https://web.archive.org/cdx/search/cdx?url=inspirock.com ／ https://web.archive.org/web/20230307125312/https://www.inspirock.com/ [観察]
- [R13] Klarna Trips（trips.klarna.com/en/）, 2023-06-01 のアーカイブ. https://web.archive.org/web/20230601170257/https://trips.klarna.com/en/ [公式]
- [R14] 本環境での観察（2026-10-11）: http://inspirock.com/ → https://www.klarna.com/ へ 301、https://www.inspirock.com/ は接続タイムアウト、trips.klarna.com は名前解決できず [観察]
- [R34] Holiwise トップページ, 2026-10-11 観察. https://www.holiwise.com/ [公式]

**中国**
- [R15] Fliggy（Kyodo News PR Wire）, "Fliggy Launches AI Travel Assistant "AskMe" to Make Customized Travel Even More Accessible", 2025-04-17. https://kyodonewsprwire.jp/release/202504177572 [公式]
- [R16] Yicai Global（Le Yan）, "China's future of AI travel planners needs to overcome hallucination and master niche demand", 2025-03-07. https://www2.yicaiglobal.com/news/chinas-future-of-ai-travel-planners-needs-to-overcome-hallucination-and-master-niche-demand [報道]
- [R17] 紅星新聞（胡沛）、鳳凰網 大風号に掲載, 飛猪「問一問」と同程「程心 AI」の試験（成都→杭州・3人家族・メーデー）, 2025-04-18. https://news.ifeng.com/c/8iezlb7t3v5 [実地]
- [R18] 深響（林之柏）、界面新聞の転載, 同程・飛猪・携程・途牛・馬蜂窩の AI 助手の比較, 2025-08-21（藍鯨財経にも 2025-08-22 掲載: https://www.lanjinger.com/d/1755703353577699104）. https://www.jiemian.com/article/13209951.html [実地]
- [R19] 鋅刻度（虎嗅網の転載）, 飛猪・携程・同程・美団の AI に国慶節の北京→重慶（大人2子ども1・5日）を頼んだ試験, 2026-09-30. https://www.huxiu.com/article/4894726.html [実地・論評]
- [R20] Trip.com Group Newsroom, "Three Years of TripGenie: How Travellers Around the World are Using AI Differently", 2026-02-24. https://www.trip.com/newsroom [公式]

**Google・Apple**
- [R21] GSMArena, "Google Maps gets Gemini-powered Ask Maps and Immersive Navigation", 2026-03-12. https://www.gsmarena.com/google_maps_gets_geminipowered_ask_maps_and_immersive_navigation-news-71935.php [公式の報道]
- [R22] Make Tech Easier（S. Boral）, "Are You Using Google Maps Without Gemini? You're Missing Out", 2026-03-24. https://maketecheasier.com/google-maps-with-gemini/ [実地・宣伝寄り]
- [R23] TechCrunch（A. Malik）, "Google's AI Mode can now track flight prices, help book hotels, and more", 2026-08-27. https://techcrunch.com/2026/08/27/googles-ai-mode-can-now-track-flight-prices-help-book-hotels-and-more/ [公式の報道]
- [R24] TTG Asia, "Google plans AI-powered hotel and flight booking in AI Mode", 2025-11-24. https://www.ttgasia.com/2025/11/24/google-plans-ai-powered-hotel-and-flight-booking-in-ai-mode/ [公式の報道]
- [R25] AppleMagazine, "Apple Maps OS 27", 2026-06-08. https://applemagazine.com/apple-maps-os-27/ [報道]
- [R26] 9to5Mac, "Tripsy's iOS 27 update includes smarter imports, on-device AI insights, more", 2026-09-16. https://9to5mac.com/2026/09/16/tripsys-ios-27-update-includes-smarter-imports-on-device-ai-insights-more/ [公式の報道]

**欧州・東南アジア・韓国**
- [R27] TUI Group Magazine, "AI at TUI", 2026-06-16. https://www.tuigroup.com/en/magazine/story/ai-at-tui [公式]
- [R28] TUI Group Newsroom, "TUI cooperation with Mindtrip: AI travel inspiration becomes a bookable reality", 2025-11-07. https://www.tuigroup.com/newsroom/news/tui-cooperation-with-mindtrip-ai-travel-inspiration-becomes-a-bookable-reality [公式]
- [R29] Macau Business（PR Newswire）, "Agoda Begins Limited Public Beta of New AI Assistant That Turns Travel Ideas into Bookable Trips", 2026-09-15. https://macaubusiness.com/agoda-begins-limited-public-beta-of-new-ai-assistant-that-turns-travel-ideas-into-bookable-trips/ [公式]
- [R30] Skift（P. D. Bhutia）, "Southeast Asian Superapp Grab's Next Destination: Your Whole Journey", 2026-04-08（05-11 更新、有料、一部のみ）. https://skift.com/2026/04/08/southeast-asia-grab-superapp-ai-travel/ [報道]
- [R31] Incheon Metropolitan City, AI 旅行アシスタントの試行開始の告知, 2026-02-02. https://www.incheon.go.kr/en/EN020401/3063672 [公式・公的]

**その他**
- [R32] App Store, "Travel Mate AI"（Codexia Technologies）, 2026-10-11 観察（最終更新 2023-09-04、評価1件）. https://apps.apple.com/us/app/-/id6450545274 [公式・声]
- [R33] HackerNoon（Anson）, "Beli's Binary Search Rating System Explained", 2026-03-12. https://hackernoon.com/belis-binary-search-rating-system-explained [業者・第三者の解説]

### 6.2 未確認（本文の根拠にしていないもの）

| 対象 | 理由 |
|---|---|
| iTiger「Holiday Travelers Using AI Tools Hit by Unwanted Surprises」（AI の宿が景勝地から遠かった等） | 本環境の社内フィルタが遮断。検索要約のみ |
| Traveloka の ChatGPT 連携（航空券の検索から）、Marriott 提携の AI 推薦 | LinkedIn の投稿の検索要約のみ |
| Traveloka の IVAN（7言語の支援窓口） | App Store の検索要約のみ（15b編と同じ） |
| SWA の Traveloka 記事の本文 | 本文が読み込めず、AI 向け収集の禁止の明記があったため取得を止めた |
| 同程 DeepTrip の「実時間の天気で組み直す」「10億超のデータ点」 | App Store の検索要約のみ |
| 同程の中間報告「DeepTrip の記憶で過去の嗜好を使う」、DeepTrip 2.0（2026-04） | 検索要約のみ |
| Ask Maps でシアトルの1日を計画した実地（位置の誤り） | Let's Data Science の記事が 404（15編から持ち越し） |
| Trip.com の Siddharth Sudhakar（Gulf Business、エージェント型旅行） | 403 |
| Holiwise の資金調達（PhocusWire） | 403 |
| Klook Travel Pulse 2026（91% が計画に AI） | 検索要約のみ |
| Booking.com の調査「AI に判断を任せてよいは12%」 | 検索要約（まとめ記事）のみ |
| Comet の Yahoo Tech の実地記事 | 未取得 |
| lastminute.com の在庫が ChatGPT・Claude で予約可能 | LinkedIn の個人の投稿の検索要約のみ |
| eDreams の AI エージェント（Google Cloud と開発中） | 検索要約のみ |
| Agoda のインド向け AI 休暇計画（Gemini・Imagen） | 検索要約のみ・日付不明 |
| Fora（AI 旅行代理店）の6,000万ドル調達、30 Sundays の670万ドル調達 | 集計サイトの検索要約のみ |
| Holidayen・HolidayBizz・Travely・Holiday Tribe | 検索要約のみ。「Holiday」との関係は不明 |
| 韓国の YeosuN・KoreaWay・TripFlow・IVisitKorea、Creatrip の旅程 AI | 検索要約のみ（Creatrip は開いたページが別の内容） |
| Yanolja の AI EXPO KOREA 2026 出展 | 検索要約のみ（宿の運営向けで、旅程の AI ではない） |
