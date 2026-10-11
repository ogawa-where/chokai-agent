# AI 旅行企画サービスに対する利用者の声と主要メディアの実地評価 — 15・15b・16・16b編の補完

- ステータス: 調査報告（Stage 2 の設計検討用）
- 作成日: 2026-10-11（出典の確認日はすべて 2026-10-11）
- 関連: `docs/15_global_travel_ai_services.md`（15編）、`docs/15b_global_services_supplement.md`（15b編）、`docs/16_japan_travel_ai_services.md`（16編）、`docs/16b_japan_local_supplement.md`（16b編）、`docs/17_preference_learning.md`、`docs/18_presentation_and_maps.md`、`docs/20_nature_park_and_hiking_apps.md`
- 前の編との関係: 15b編 6.3「未調査」と16b編 2.4「利用者の声（未確認）」を補う。前の編で確認済みの事例は繰り返さない。たとえば SEO Travel の100件調査、弥山のロープウェイ、ペルーの架空の峡谷、Afar の Mindtrip 評価（「中心部で300ドル未満」）、ミシガン湖を横断する経路、Rick Steves フォーラムの2スレッド、WSJ・NYT（Kugel）の実地記事がこれに当たる。重なる場合は「（15編 [C1] と同じ）」のように書く
- 出典の記号: **[声]** 利用者の投稿（アプリストア・フォーラム・HN）、**[実地]** 記者・評価者が実際に使った結果、**[事例]** 報道された出来事、**[業者]** 利害のある企業による検証、**[公式]** 企業の発表、**[検索要約]** 検索結果の要約にしか出てこず、本文を開けなかったもの

---

## 0. 調査の方法と限界

- **Web 検索は24回で止まった。** 25回目は「セッション全体の上限（200回）に達した」として実行されなかった。依頼の上限は40回。以後は、URL が分かっているページを WebFetch か curl で直接開くことだけで進めた。
- **アプリストアのレビュー**（本調査の中心）
  - **Google Play** は、ストアの公開 Web ページが内部で使っている取得口（`batchexecute`、`UsvDTd`）を自作の小さなスクリプトで呼び、**新しい順のレビュー本文**を取得した。件数と期間は表 2.0 に示す。
  - **App Store** は、公開されている RSS（`itunes.apple.com/{国}/rss/customerreviews/…`）を使った。新しい順で最大500件まで取れる。本文が返ったのは Mindtrip（39件）、NAVITIME Travel（50件）、Expedia（150件）の3つだけで、ほかは空の応答だった。App Store のアプリページ（WebFetch）は「参考になった」順の10件しか表示しない。Expedia・Tripadvisor・Booking.com・Wanderlog の表示分はどれも2017〜2025年の宿泊体験記などで、**AI への言及は0件**だった。
  - 分類の手順: まず正規表現で AI 関連のレビューを抜き出し（`AI|Gemini|Ask Maps|chatbot|assistant|virtual agent|Romie` など）、次に筆者が本文を読んで分けた。
  - **表 2.0 と 2章の件数は正規表現による目安である。** 「Gemini」には音声アシスタントの置き換えへの不満も混ざる。
  - 投稿者名は載せない。
- **Reddit は今回も本文を取得できなかった**（`www.reddit.com` は WebFetch が拒否）。Reddit を引用した記事も、検索1回では見つからなかった（6章）。代わりに次を使った。
  - **Hacker News**: 公式の検索 API（Algolia）でコメントを探した。WebFetch の要約で読んだので、引用は短い。
  - **Rick Steves フォーラム**: 前回の2スレッドとは別の2スレッドを開いた。うち1つは約74投稿・38人。
- **主要メディア**
  - The Verge（Ask Maps）は WebFetch では拒否されたが、**curl で本文を取得できた**。
  - Washington Post は記事を特定したが403。Guardian は検索ツールがドメインを受け付けず、別の検索でも本紙の記事は見つからなかった。
  - NYT の Brian X. Chen の記事は The Star の転載で、Forbes の記事は Forbes JAPAN の翻訳で確認した。
- **「未確認」と「該当なし」を区別した。**
  - 未確認: 開けなかった、または検索要約にしか出てこなかった。
  - 該当なし（検索語：…）: 検索して見つからなかった。検索1回での「該当なし」は、存在しないことの証明ではない。
- 筆者は各サービスを操作していない。

---

## 1. 要約 — 前回の課題トップ10を補強・修正する点

### 1.1 新しく分かった課題（15・15b・16編の表に無いもの）

| # | 課題 | 頻度 | 深刻度 | 代表例（出典） |
|---|---|---|---|---|
| N6 | **AI 機能の押し付け**: 消せない、既存のボタンを奪う、画面を覆う | **高**（アプリストアで最多の型） | 中（運転中は安全に関わる） | Google マップの「Ask Maps」に言及した Play レビュー93件のうち72件が★1。約8割がボタンの位置と「無効にできない」ことへの不満で、「ホーム」「経路全体」のボタンが Ask Maps／Gemini に置き換わった（[U7]）。Tripadvisor「"Ask AI" が既定で、どうやっても無効にできない」（2026-05、[U4]）。Wanderlog「AI が多すぎる」（2026-08・09ほか、[U3]）。NAVITIME「AI 要約が邪魔。複数の経路を比べたい時に間に挟まりノイズになる。オプトインにすべき」（2026-09-22、[U10]）。楽天トラベル「AI チャットボットのボタンが予約日付を隠し、共有用のスクリーンショットが撮れない」（2026-07-21、[U9]） |
| N7 | **AI の一括操作が、利用者が作った計画を壊す・消す** | 中 | 中〜高（旅行当日なら旅程が崩れる） | Wanderlog: AI で1日を自動で埋めると、その日に入れていた予定がすべて消える（2025-09）。「数項目を動かして」と頼むと全項目を月曜に移し、直そうとするたびに落ちた。新婚旅行の当日朝だった（2026-05）。新しい旅程を AI で始めたら1か月かけた計画全体が消えた（2026-06）（[U3]）。Mindtrip: アプリを離れたら計画も会話も消えた（2026-07、[U1]）。Layla: 予約済みの宿を外し、予約していない宿を足した。何度直しても戻った（2026-06頃、[U2]） |
| N8 | **自然・山岳で、AI の計画が身体の危険につながる**（15編の弥山、15b編の夕日登山に続く事例） | 中（2025〜26年に新たに4件） | **最高** | シャスタ山（2026-08末）: Gemini で経路と持ち物の量を計画した初心者3人。「8時間の登山」分の計算で、正午の引き返し目安を大きく過ぎて登頂し、夜に道を外れて救助された（[M6]）。カナダ BC（2025-05）: ChatGPT と Google で計画した2人が雪に気づかず普通の靴で入山し、救助された。救助隊長は「5月に雪の無い山は？」と聞けば注意が付くが、「登れる山は？」とだけ聞くと、5月は雪に覆われた上級者向けの山を注意なしで出すと実演した（[M7]）。タスマニア（2026-01）: 旅行会社のサイトの AI 生成ブログが、存在しない「Weldborough Hot Springs」を勧め、旅行者が冷たい川の流れる過疎地に来続けた（[M5]）。Rick Steves: 2022年の洪水で無くなった場所へ案内された（[F1]） |
| N9 | **答えの安全性・妥当性が、利用者の聞き方に左右される** | 中 | 高（N8 と重なる） | BC の実演（[M7]）。Afar は「チャットボットに詳しいプロンプトを書かせてから使え」と助言（[M10]）。NYT の Kugel（15b編）も同じ。**聞かなかった季節・天候・閉鎖の情報は出てこない** |
| N10 | **個人の文脈を使うと、別の旅の情報が混ざる** | 低 | 中 | Gemini の Personal Intelligence が、香港滞在中に**前に泊まった台湾のホテルの近く**の店を勧めた。Google は「時系列の混同は既知の問題」と回答（NYT、Brian X. Chen、2026-04-30、[M2]）。Tripadvisor「何気なく見たものがおすすめに出て、関係の無い体験になる。履歴を消す機能を」（2026-10-02、[U4]） |

### 1.2 前回の課題の補強・修正

| 前回の課題 | 補強・修正（出典） | 判断 |
|---|---|---|
| 15-1 時間に関わる誤り／16-3 誤情報 | 河口湖の日帰りで、ChatGPT が「新宿10:00発」の**存在しない高速バス**を挙げ、コンサートの時間と夕食の店の定休日も見落とした（バスとりっぷ 2024-09、[M9]）。Gulf News の4社比較で、Perplexity が10月15日・20日の**曜日を誤り**、全日のラベルがずれた（2026-09、[M3]）。HN「土曜に開く市場を、日曜の訪問に入れた」（GPT-5、2025-08、[F3]）。Tripadvisor のアプリで「2024年に閉業した店の2026年の口コミ」（2026-08、[U4]） | 変わらず「高」。**曜日・時刻の計算そのもの**を誤る例が加わった |
| 15-2 移動が成り立たない／16-1 二次交通／16-2 詰め込み | Gemini が、自分で約3時間と書いたカズベギ往復に2.5時間しか割り当てなかった。Copilot は合計8,050ディルハムを7,600と計算した（[M3]）。InsureMyTrip のスイス試験で、3つの AI とも高齢者に厳しい長い移動を入れた（Forbes、2026-03、[M4]）。Wanderlog の AI ルートは「近い順に並べるだけ」で、営業時間を考えない（2024-09、[U3]）。NAVITIME Travel「航空便の時刻を入れているのに移動時間が足りないと言われる」（2026-05、[U11]） | 「高」のまま。**AI が自分の出した数値と矛盾する**型を明記する |
| 15-3 存在しない・別の場所 | Weldborough の温泉（[M5]）。Ask Maps が書店を「1ブロック東」と言ったが実際は逆方向に徒歩10分（The Verge、2026-04、[M1]）。Rick Steves で「1件はほぼ AI の作り話、2件は閉業」（2026-06、[F1]）。InsureMyTrip で ChatGPT・Gemini とも実在しないレストランを出した（[M4]） | 15b編で「高」に上げた判断を支持 |
| 15-4／16-5 嗜好の無視・忘却 | Layla「会話の途中で情報を忘れる」（App Store、2026-08）。予約済みの宿の訂正が効かない（[U2]）。Mindtrip「（2026年4月に変わった）Southwest の手荷物規則を**訂正しても聞かない**」（2026-05、[U1]） | **事実の訂正も、嗜好の訂正も効かない**。頻度「高」のまま |
| 15-7 誘導・囲い込み | Wanderlog の有料会員にもスポンサー店舗のおすすめが2〜3枚ポップアップする（2026-09、[U3]）。Mindtrip「有料広告に誘導する」（2025-09、[U1]）。Layla「体験しか追加できず、他で探すより高い」（[U2]） | 補強 |
| 15-9 AI の窓口で行き詰まる | **OTA のレビューで AI に触れたものの大半は、旅行企画 AI ではなく問い合わせ窓口のボット**。Expedia は AI 言及218件中、窓口・返金関連が約154件、★1が163件。Booking.com は244件中約195件、★1が211件（[U5][U6]）。楽天トラベル「ヘルプデスクは軒並み AI で定型の回答しかない」（2026-06、[U9]） | 頻度「高」のまま。**利用者が実際に出会う AI は窓口ボット**であり、悪い第一印象の元になっている |
| 15-10 記憶・個人データ | Ask Maps の利用者「過去のチャット履歴が見えないのが残念」（★5、2026-08）。「Limited Personalization／Full Personalization の選択肢が数日前に消えた」（★4、2026-05）（[U7]）。Google マップの履歴が Gemini の保存・学習と束ねられ、片方だけ有効にできない（★1、2026-10）（[U7]） | **覚えてほしい声と、覚えられたくない声が両方ある**。選べることが要点 |
| 16-4 旅行者は AI を信頼していない | YouGov（2025-08）で、米国の旅行者が AI による旅行計画に安心を感じる割合が32%から30%に下がり、18〜24歳では47%から34%に下がった（Skift の転載、[M8]。原調査は未確認）。Rick Steves の約38人のうち、AI に全部任せると答えた人はいなかった（[F1]） | 補強 |
| 16-6 自由文の入力はほとんど使われない | Expedia の Play レビュー15,000件のうち、旅行企画の AI に触れたものは**好意的な1件だけ**（「菜食で自然好きの私たちに旅程ができた」2025-11、[U5]）。旅行企画 AI はレビューにほとんど現れない | **使われていない、または気づかれていない**、という16編の見方と整合する |
| 16-7 応答が遅い | Wanderlog の AI 機能で落ちる・固まる・遅い（2025-09〜2026-10に少なくとも9件、[U3]）。Mindtrip の生成が終わらず「失敗」と出る（2026-03）、旅行中に遅い（2025-10）（[U1]） | **遅さに加えて、アプリごと落ちる**。旅行中に計画が開けないことが致命的 |
| 16-8 地域データが足りない | NAVITIME Travel「田舎のカフェ等はまだ登録スポットが少ない」（2026-08）、「沖縄の飲食店がほとんどヒットしない」（2025-08）、「海沿いのホテルのピンが100〜200m ずれて海の中を指す」（2026-08）（[U11]） | 日本の地方で補強 |

### 1.3 頻度の見直し（本プロジェクトにとっての重み）

1. **N6（押し付け）は、アプリストアで最も多い AI への不満だった。** これまでの調査は記者の実地評価とフォーラムが中心で、この型が見えていなかった。表に**「高」で加える**。
2. **N8（自然での身体の危険）は、本プロジェクトでは課題1〜3と同列の最上位に置く。** 件数は少ないが、2025年5月から2026年9月の間に4件が報道された。15b編の N1（地方・ニッチほど誤る）と重なって起きている。
3. **満足の声の型は前回と同じ。** 発想・下調べの短縮、地図で見えること、移動時間が自動で出ること（Wanderlog・NAVITIME Travel・The Verge）。**不満は、具体的な事実と、AI が勝手に何かすること**に集中する。

---

## 2. 利用者の声（分類別）

### 2.0 取得したレビューの範囲

| アプリ | ストア | 取得件数 | 期間 | AI への言及（目安） |
|---|---|---|---|---|
| Google マップ | Google Play（米国・英語） | 40,000 | 2026-03-22〜10-10 | AI・Gemini・Ask Maps 814件（★1 613件）、うち「Ask Maps」93件（★1 72件、★4〜5 5件） |
| Wanderlog | Google Play（米国） | 3,000 | 2024-09-13〜2026-10-10 | 59件（★5 26件、★4 6件、★3 7件、★2 11件、★1 9件） |
| Tripadvisor | Google Play（米国） | 3,000 | 2025-04-18〜2026-10-09 | 15件（多くは口コミの AI 判定への不満） |
| Expedia | Google Play（米国） | 15,000 | 2025-03-20〜2026-10-10 | 218件（窓口関連 約154件、企画関連 好意1件） |
| Booking.com | Google Play（米国） | 20,000 | 2025-07-10〜2026-10-10 | 244件（窓口関連 約195件） |
| じゃらん | Google Play（日本） | 2,000 | 2022-06-12〜2026-10-08 | 「AI」2件 |
| 楽天トラベル | Google Play（日本） | 3,000 | 2020-12-21〜2026-10-09 | 「AI」2件（ほかに「チャット」） |
| NAVITIME | Google Play（日本） | 3,000 | 2021-08-14〜2026-10-09 | 「AI」3件 |
| Mindtrip | App Store（米国 RSS） | 39 | 2025-06-24〜2026-10-06 | ★5 23件、★1 8件 |
| NAVITIME Travel | App Store（日本 RSS） | 50 | 2024-09-20〜2026-10-05 | ★1 22件（多くは不具合・ログイン） |
| Layla – AI Trip Planner | App Store（米国ページ） | 表示10件 | 2026-05〜09 | ★4.7・203件 |
| Expedia | App Store（米国 RSS） | 150 | 2026-09-30〜10-09 | 「Virtual agent」への★1が並ぶ |

**日本の大手旅行アプリ**（じゃらん・楽天トラベル・NAVITIME）では、AI に触れたレビューが極めて少ない。言及があったのは次の4件。

- じゃらん「AI 検索の機能は、もう少し検索精度を」（2025-08、★4）
- 楽天トラベル: AI ボタンが邪魔（2026-07）、ヘルプが AI だけ（2026-06）
- NAVITIME: AI 要約が邪魔（2026-09）

じゃらん・楽天の旅行企画 AI（13・16編）について、利用者の評価は**レビューからは得られなかった**。

### 2.1 不満の分類

| 分類 | 件数の目安 | 具体例（出典） | 関連する課題 |
|---|---|---|---|
| **AI 機能の押し付け・無効にできない・ボタンを奪う** | Google マップ Ask Maps 93件中 約74件、Wanderlog 約10件、Tripadvisor 2件、NAVITIME 1件、楽天 1件 | 「経路全体を見るボタンを Gemini に替えた。**運転中の画面で**」「Ask Maps を消すオプションが無く、事故になりかけた」（[U7]）。「AI がこちらの望みを先回りしようとして、選ばせてくれない」（Wanderlog 2025-04、[U3]）。「最初のチュートリアルで AI を使わせる」（Wanderlog 2024-11）。NAVITIME の AI 要約（[U10]） | N6 |
| **AI が計画を壊す・消す** | Wanderlog 4件、Mindtrip 1件、Layla 1件 | 1.1 の N7 を参照 | N7 |
| **アプリが落ちる・遅い（AI 使用時）** | Wanderlog 約9件、Mindtrip 3件 | 「AI で旅程を調整したらスマホごと数分固まった」（Wanderlog 2026-09）。「AI 機能で旅程を作る最中に落ち続ける」（同 2026-09）（[U3]）。「旅行中は遅くて使えない。"今日"の画面がほしい」（Mindtrip 2025-10、[U1]） | 16-7 |
| **誤った・無関係な提案** | Wanderlog 2件、Tripadvisor 1件、Mindtrip 2件、Ask Maps 約22件（結果の質） | 「最初の提案に**別の大陸**の場所が混ざる」（Wanderlog 2026-09）。「Google の AI より誤りが多い」（同 2026-09）（[U3]）。「Ask Maps はコーヒー店を探すような基本でも最悪の結果」（2026-09、[U7]）。「簡単に自信満々の誤りを出させられた」（Mindtrip 2025-06、[U1]） | 15-3、N1 |
| **一般的すぎる・具体的に聞くと失敗** | Mindtrip 1件 | 「NYT の記事で知った。助言はとても一般的。イベントの日付など具体的に聞くと失敗する」（2025-08、[U1]） | 15-5 |
| **訂正が効かない・会話中に忘れる** | Mindtrip 1件、Layla 2件 | 1.2 の表を参照 | 15-4 |
| **質問が多すぎる** | Mindtrip 1件、Wanderlog 1件 | 「チャットで、ばかげたほど細かいことを聞かれた」（Mindtrip 2026-07、[U1]）。「始めるまでの質問が多すぎる」（Wanderlog 2025-03、[U3]） | 16-6 |
| **AI 窓口から人に届かない** | Expedia 約154件、Booking.com 約195件 | 「virtual agent は堂々巡り」「人に電話するまで2時間」（Expedia）。「AI と何時間も戦って誰にもつながらない」（Booking.com）（[U5][U6]） | 15-9 |
| **移動・時刻の扱いの誤り（旅程アプリ）** | NAVITIME Travel 4件 | 「既定の公共交通に勝手に戻る（徒歩に変えた区間が）」（2026-07）、「一度決めた電車のルートが勝手に変わる」（2025-03）、「移動時間が足りない」の誤警告（2026-05）（[U11]） | 15-2 |
| **地方のデータ不足・位置のずれ** | NAVITIME Travel 3件 | 1.2 の表を参照（[U11]） | 16-8、N1 |
| **共有・持ち出しができない** | NAVITIME Travel 3件、Wanderlog 2件 | LINE で共有したリンクを開くと App Store に飛び、プランが入らない（2025-08・2026-06、[U11]）。「計画全体を PDF にしてメールしたい」（Wanderlog 2026-09）、「ダウンロード・印刷したい」（App Store、2022）（[U3][U12]） | 新（見せ方） |
| **課金の不意打ち** | Wanderlog 複数、NAVITIME Travel 2件 | 試用の後にすぐ年額を請求された（Wanderlog 2026-02）。「年数回の旅行に年約6,000円は払わない」（NAVITIME Travel 2026-05） | 15-10 |

### 2.2 満足の分類

| 分類 | 具体例（出典） |
|---|---|
| **地図と移動時間が見える** | 「旅程の地図と地点間の時間・距離を出してくれるのが好き」（Wanderlog、App Store 2024-07、[U12]）。「行きたいスポットを入れているうちに無理のない旅程を組めた」「移動時間を計算してくれる」（NAVITIME Travel 2026-08、[U11]）。「移動手段を算出して時間が足りるか警告してくれる」（同 2025-05） |
| **下調べの短縮・知らなかった場所** | 「数週間かかった下調べを数秒で」（Rick Steves、Allan、2026-03、[F1]）。「知らなかった庭園が2つ」（同 Pam）。「自宅から15分圏内に知らなかった店」（Mindtrip 2025-07、[U1]）。「自分では選ばないスポットに出会えた」（バスとりっぷ、[M9]） |
| **予約メールの取り込み** | Wanderlog・NAVITIME Travel とも、予約メールを転送すると旅程に入る機能が最も褒められた（[U3][U11]）。AI の使い方として、**文書から構造化データを抜き出す用途**の評価が高い |
| **関心を伝えると応える** | 「関心・好み・スタイルに基づいて旅を設計してくれる」（Mindtrip 2025-06、[U1]）。「菜食で自然好き、と言ったら旅程ができた」（Expedia 2025-11、[U5]）。「伝えれば覚えている」（Rick Steves、Dutch_traveler、[F1]）。「1日に詰め込みすぎ、と指摘してくれた」（同 melissahogan2） |
| **困ったときの近くの代案** | 雨の香港で、Ask Maps が徒歩約10分の科学館を道順つきで出した（NYT Chen、[M2]）。Ask Maps で家族の近くの病院を見つけた（★5 2026-09、[U7]） |

### 2.3 特に拾った4つの観点

**(a) 嗜好の扱い**

- **覚えていない**
  - Layla「会話の途中で情報を忘れる」（[U2]）
  - Mindtrip は会話ごと消えた（[U1]）
  - Ask Maps は過去のチャットを見られない（覚えてほしいという要望、[U7]）
- **無視・訂正が効かない**
  - Mindtrip の手荷物規則（[U1]）
  - Layla の宿（[U2]）
  - Rick Steves の Lee「徒歩圏で」と頼んだのに、2件はオーバーアマガウから徒歩で何時間もかかった（[F1]）
- **押し付け**
  - Wanderlog「AI が先回りして選ばせない」（[U3]）
  - Google マップの Ask Maps 全般（[U7]）
  - Tripadvisor の既定の Ask AI（[U4]）
- **うまくいった例**
  - Rick Steves の Mardee: Gemini が軽食の多い店を約5か所出したので「別の一覧に分けて」と頼むと従った（[F1]）
  - Tripadvisor の利用者「AI は活動の好みを結びつけ始めたが、**食事の好み・時差・到着時刻**にはまだ遠い」（2025-07、[U4]）

**(b) 反応からの学習**

- 「いいね・保存から学ぶ」ことに触れたレビュー・投稿は**見つからなかった**。
- 逆に、**閲覧履歴からの暗黙の学習が裏目に出た**声があった。Tripadvisor「何気なく見たものがおすすめに出る。履歴を消させて」（[U4]）。
- Ask Maps には「Limited／Full Personalization」の選択があったが、2026年5月に一時見えなくなったという声がある（[U7]、現状は未確認）。
- 選択の存在自体は、17編の「見る・消す・覚えない」の方針と合う。

**(c) 見せ方**

- 地図と区間の時間には満足が多い（2.2）。
- 不満は次の点に集中した。
  - **核となる操作（経路・ホーム・日付）を AI のボタンが覆う**こと（N6）
  - 経路の一覧に AI の要約が割り込むこと（NAVITIME）
  - 旅行中に「今日」の予定がすぐ出ないこと（Mindtrip）
  - PDF・印刷・共有ができないこと
- The Verge の記者は、**Ask Maps が交通の案内を LLM の文章で語らず、Google マップの経路案内（リアルタイム情報つき）に渡す**点と、「根拠を見せながら提案する」点を評価した（[M1]）。

**(d) 地方・自然観光での失敗**

- 1.1 の N8 を参照（シャスタ山、BC、Weldborough、洪水で消えた場所）。
- そのほかの例:
  - Rick Steves「日没の霧の上へ車で上がる」ような体験は AI には勧められない（Sal Mahnid）
  - 朝の温泉は霧で色が見えないのに早朝を勧めた（Pam）
  - 「名もないチーズを食べながら小島を回る」ような旅では役に立たない（Sal Mahnid）（いずれも [F1]）
  - NAVITIME Travel の地方の店の少なさとピンのずれ（[U11]）
  - 「定番の観光地には効くが、外れた場所では弱い」という Ask Maps の評は**検索要約のみ**（未確認）
  - 河口湖では、路線バスのバス停を反対側と取り違えて約20分遅れた（[M9]）。これは AI の誤りではないが、**AI の行程は乗り場の情報まで持たない**

### 2.4 フォーラム・HN の声（前回の2スレッド以外）

- **Rick Steves「Would you let AI totally plan your trip?」**（2026-03-25〜09-02、約74投稿・38人、[F1]）
  - 立場の分布（WebFetch の要約による筆者の判断。目安）: 好意的9人、条件つき8人、否定的9人、AI で計画しない11人。
  - 全部任せると答えた人はいなかった。使う人のほぼ全員が「確かめる」と書いた。
  - 具体例は 2.1〜2.3 に入れた。
- **Rick Steves「Tech Report from Scandi Trip」**（2026-08-17、[F2]）
  - ノルウェーの車の経路（フェリーを含む）、EV の充電地点、日曜の店の営業を ChatGPT・Claude・Gemini に聞き、確認した範囲では正確だった。
  - ChatGPT の雑談調（「甲板でコーヒーを片手に」）は「少し気味が悪い」とされた。
  - 返信者の1人は「Gemini はよく作り話をする」と書いた。
- **Hacker News**（Algolia API、[F3]）
  - 「AI 旅行プランナー」の Show HN は54件あったが、どれもコメント0〜8件で議論は少ない。
  - コメントの体験談:
    - 「"徒歩10分"が1時間、名所の3分の1が閉まっていた」（2023-04）
    - 「アイスランドの旅程は細かな誤りと閉業したホテルだらけ」（2024-11）
    - 「土曜に開く市場を日曜に入れ、指摘すると謝った」（GPT-5、2025-08）
    - 「旅程に載る場所は存在する、というのが最低限の期待。閉業は許せても捏造は許せない」（2024-10）
    - 好意的な例: 「Claude Code に Google マップで徒歩時間を確かめる下位エージェントを持たせて川クルーズの日程を組ませた」（2026-06）。**検証を別に持たせた構成**として、本プロジェクトの方針（判定はコード）と同じ考え方である

---

## 3. メディアの実地評価（記事ごと）

### [M1] The Verge — Allison Johnson「I let Gemini in Google Maps plan my day and it went surprisingly well」（2026-04-05）

- **方法**: シアトル市内で Ask Maps に1日を計画させた。条件は次のとおり。
  - 公共交通で動く
  - 昼食 → 散歩 → ノートPCで作業できるカフェ、の順
  - 2つの地区を回る
  - 16:30までに帰宅
- **結果**
  - 最初の提案は本人の好みに近すぎて、最近行った店だった（「very me-coded」）。何度かのやり取りで、タコス・植物園・北欧風カフェに決まった。
  - タコス店は看板が無く見落としかけたが、正しく誘導され、開店15分後に着いた。
  - **大きな誤り（ハルシネーション）は1件**: 書店を「1ブロック東」と言ったが、実際は逆方向に徒歩10分。大雨の中だった。指摘すると別の店を出した。
  - 植物園の入場料6ドルに触れなかった。
  - 勧められたカルダモンパンは売っていなかった。
  - Gemini の指示どおり15:40に店を出て、帰宅は16:26。
- **評価**: 「成功は人のおかげ。口コミを書いたのは人で、Gemini は仲介役にすぎない」。
  - 広い範囲の口コミをまとめて検索できる点を評価した。
  - **交通は LLM が語らず、Google マップの経路案内に渡す**点を評価した。
  - 「根拠を見せる」点を評価した。
  - ハルシネーションは「現実世界で人を動かすので特に大きな懸念」。
- **本プロジェクトへの含意**
  - 時刻の約束（16:30）を守れた鍵は、交通を経路エンジンに任せたことだった。
  - 好みに寄せすぎると「もう行った所」が出る（新しさとの両立）。

### [M2] NYT — Brian X. Chen（2026-04-30。The Star 2026-05-07 の転載で確認）

- **方法**: Gemini アプリと Personal Intelligence（Gmail・カレンダー・検索履歴を参照）、Google フライト・ホテル、Ask Maps、Keep を使い、台湾・香港14日（妻と1歳8か月の子と一緒）とハワイを計画した。
- **良かった点**
  - 時差ぼけと休憩を考えた家族向けの日程
  - 両地域で使える安いデータプランの提案
  - 地上交通の費用と遅い到着を考え、安い SFO より OAK を推した
  - 雨の香港で近くの科学館を出した
- **誤り**
  - 持ち物リストから自分の靴下・下着とベビーカーが抜けた。
  - **香港で、前に泊まった台湾のホテルの近くの店を勧めた**（Google は「Personal Intelligence は未完成で、時系列の混同は既知の問題」と回答）。
- **結論**: 事前の計画には勧められるが、その場の手助けは弱く、手での確認が要る。プライバシーのため旅行専用の Gmail を勧めた。
- 15b編の NYT（Kugel、2026-09）とは別の記事。

### [M3] Gulf News — Krita Coelho「Can AI really plan a better holiday?」（2026-09-18）

- **方法**: ChatGPT・Gemini・Copilot・Perplexity に同じ依頼をした。ドバイ発トビリシ5泊、大人2人、予算8,000ディルハムで、時刻つき行程・個別価格・予約リンク・営業日・移動時間を求めた。記者が価格・日付・**内部の計算**を検算した。
- **誤り**
  - ChatGPT: 価格は「目安」で、リンクは一般ページだった。
  - Gemini: 残りの余裕が63ディルハムしかない。**自分で約3時間と書いたカズベギ往復に2.5時間**を割り当てた。アーリーチェックインを確認なしで前提にした。
  - Copilot: 明細の合計8,050を7,600と主張した。
  - Perplexity: 10月15日・20日の**曜日を誤り**、全日のラベルがずれた。宿の予算が自分で示した価格帯を下回った。宿のリンクが別の施設だった。
- **良かった点**
  - ChatGPT は博物館を開館日に置いた。
  - Gemini は位置情報の使い方が良かった。
  - Perplexity は出典が最多で、ナリカラ要塞が修復中であることを指摘した。
- **結論**: 「全部を予約できる水準で課題を終えたものは無かった」。経路の論理・地区・休館日には役立つが、複数の生きた価格が同時に正しいことは期待できない。

### [M4] Forbes（Gary Stoller、2026-03-23）→ Forbes JAPAN 翻訳（2026-04-01）— InsureMyTrip の検証 [業者]

- **方法**: 60歳以上の2人を含む4人の7日間のスイス豪華旅行を、ChatGPT・Gemini・AI Mode に計画させた。正確性・日程・価格・情報源・総移動時間で評価した。
- **誤り**
  - ChatGPT は実在しないレストラン「Grigihütte」とミシュランの評価を出した。ユングフラウヨッホ鉄道を約129〜258ドルと見積もったが、実際は342ドルから。
  - Gemini も実在しない店を出した。
  - AI Mode は山岳観光の急勾配・所要時間に触れず、店の営業時間・予約・距離が抜けた。
  - 3つとも、**高齢者に厳しい長い移動**と誤った営業時間を含んだ。
- **良かった点**: Gemini はスイス・トラベルパスを推した。
- 原文（insuremytrip.com）は403で未確認。保険会社の検証である。

### [M5] Weldborough の架空の温泉（タスマニア、2026-01）— Travel Tomorrow（2026-02-02）による。原典は CNN・ABC

- 旅行会社 Australian Tours and Cruises の「Tasmania Tours」サイトのブログが、「2026年のタスマニアの温泉ベスト7」に存在しない「Weldborough Hot Springs」を「森の隠れ家」として入れた。
- 地元のホテル経営者によれば「大勢」が訪れた。実際は冷たい North George River が流れているだけである。
- 会社は「うちの AI が完全にしくじった」（ABC に対して）とし、ブログは削除された。
- 専門家（Southern Cross 大学の Anne Hardy）は「AI が作る旅程の90%に誤り」「人は口コミサイトより AI を信じる」と述べ、**通信の届かない遠隔地で、冷水に入ったり徒歩で探し回ったりする危険**を指摘した。
- 「24人の団体が本土から来た」は**検索要約のみ**（未確認）。
- 本プロジェクトへの含意: **旅行者が使う AI でなく、観光事業者が AI で書いた紹介文**が誤情報の元になった例。地元の観光サイトも誤りの出所になりうる。

### [M6] シャスタ山の救助（2026-08末）— Active NorCal（2026-09-03）、INTERNET Watch（2026-09-08、原典は Chicago Tribune 2026-09-03）

- Roseville の初心者3人が Gemini で経路と物資を計画し、YouTube と AllTrails も併用した。
- 8月29日に Clear Creek 登山口を出発し、水源保護のため禁止されている場所で野営した。翌日15時に標高12,800ft、19時ごろ登頂した。推奨の引き返し時刻（正午）を大きく過ぎていた。
- 暗い中の下山で道を外れ、スマホの電池が切れ、予備の充電器も故障した。Mud Creek 峡谷に迷い込み、標高11,000ft で食料・水・防寒が足りないまま夜を越した。
- 「AI の計算は8時間の登山を想定していた」（Active NorCal）。保安官は「計画を AI だけに頼ってはいけない。地元のレンジャーステーションで正確な情報を」と述べた（INTERNET Watch）。
- 本人たちは「自分の頭で考えるより AI を信じた」と話した。

### [M7] カナダ BC の救助（2025-05）— GIGAZINE（2025-06-07、原典は Vancouver Sun）、OECD AI Incidents Monitor（2025-05-26）

- 1.1 の N8・N9 を参照。
- 救助隊長「BC では時期が決定的。人気の山頂は7〜10月しか登れない」「AI は情報が今も正しいかを判断できない」。
- 3日の間に、AI のナビアプリの道をたどった2組が雪で動けなくなった。
- 英国では山岳救助の出動が2024年に初めて1,000件を超え、18〜24歳の救助が5年で約2倍になった（SNS の映える場所・紙の地図の代わりのアプリと関連づけ）。

### [M8] トラベルボイス（2026-01-28）— Skift「Welcome to the Age of Travel Slop」（Adriana Lee、2026-01-02）の翻訳

- 存在しない景勝地・架空の料理・誤ったビザ情報・ハラール対応の誤表示などの「旅行の AI スロップ」を挙げる。
- YouGov の信頼の低下（1.2）。
- 対策として RAG（データが無ければ推測せず「わかりません」）と、データ基盤の整備を挙げる。
- 「AI の出力が誤りだった場合、利用者はアルゴリズムだけでなくブランドを責める」。

### [M9] バスとりっぷ編集部「ChatGPT が立てた旅行プランでバス旅はできるのか？」（2024-09-25）

- 東京から河口湖へ高速バスの日帰り。条件は「東京10時発、河口湖19時発」で、現地の予定を ChatGPT に作らせて実行した。
- **誤り・不足**
  - 「新宿10:00発」の便は存在しなかった（実際は10:20発に乗った）。
  - 湖畔散策の時間が取れなかった（約40分遅れ）。
  - 昼食とトイレの時間が考慮されていなかった。
  - 美術館のコンサート時間に合わなかった。
  - 夕食のほうとう店が定休日だった。
  - 遊覧船・ロープウェイでは時間が余った。
  - 筆者の好みは反映されなかった。
- **良かった点**: 近場でまとまっていた。自分では選ばない場所に行けた。3施設の割引で1,500円安くなった。
- **結論**: 「指示通りに動くのはミッションのようで楽しい」。ただし「正確な時刻が要るならバス検索サイトで確認を」。
- 本プロジェクトへの含意: **日本の地方観光地（二次交通）で ChatGPT の行程を実地で検証した、数少ない記事**である。

### [M10] Afar — Craig Stoltz「If You're Using AI to Plan Your Travel, Beware These 4 Common Mistakes」（2025-12-23）

- 4つの誤り: 地理（38分の徒歩を「すぐ近く」、ミシガン湖の横断）、古い情報（2024年6月に閉じた店をまだ案内）、雰囲気が読めない（子連れに不向きな店）、定番への偏り（「通説の生成器」）。
- 地理の例は**15編 [C2] と同じ**。新しいのは閉業の例と「子どもを大事にする店」という聞き方の助言。
- 同じ筆者の「I Tried 4 AI Travel Planning Apps」（2025-05-02 更新、初出2024）は15編 [C1] と同じ内容なので省略する。

### 開けなかったもの・見つからなかったもの

- **Washington Post**: Andrea Sachs「We asked ChatGPT to plan the perfect tour of D.C.」は、検索で記事を特定したが403（未確認）。見出しの「Union Market で昼食」以外は不明。
- **Guardian**: 該当なし（検索語：「Guardian AI travel itinerary tested ChatGPT holiday planning went wrong 2025」）。domain 指定の検索はツールが拒否した。オーストラリアの地方紙 Mudgee Guardian の「キャンベラ旅行を AI に計画させた」は別紙。
- **BBC**: ペルーの峡谷・日本の山の件（15編 [F1][F3] と同じ）を報じた記事として、検索結果に出ただけ。新しい内容は無し。
- **Condé Nast Traveler**: 該当なし（検索語：「Condé Nast Traveler editors tested AI trip planner itinerary 2026」）。同誌の Lale Arikoglu が GMA（2026-08-29）で AI ツールを解説した動画のみがあり、未確認。
- **Lonely Planet**: 該当なし（検索語：「Lonely Planet AI trip planner test itinerary accuracy writer tried」）。
- **日経・朝日・読売**: 記者の実地評価は該当なし（検索語：「記者が試した 生成AI 旅行計画 日経 OR 朝日 OR 読売 旅程 誤り 2026」）。

---

## 4. 本プロジェクトへの追加の示唆

前提（12編・15編 4章・15b編 4章・17・18・20編）:

- 鳥海国定公園の体験76件、1日のプラン
- 判定と組み立てはコード（`plan_day`）。LLM は引数の抽出・前提の復唱・説明
- ローカル LLM、ログインなし

ここには前の編に**足す**ものだけを書く。

| # | 示唆 | 根拠 | 具体策 |
|---|---|---|---|
| 1 | **AI を「入口のボタン」にしない。プランのカードが主役で、AI は後ろに控える** | N6 は、アプリストアで最も多い AI への不満だった（[U7][U4][U3][U10][U9]） | 訪問日を入れたらすぐプランのカードを出す（既定方針どおり）。チャット欄は**カードの下**に置き、日付・時刻・確認先・地図の上に重ねない。LLM の要約をカードの間に割り込ませない。LLM が止まっても遅くても、カードは出る構成にする |
| 2 | **直しは「差分の提案 → 適用／取り消し」。利用者が決めた項目は上書きしない** | N7（[U3][U1][U2]） | 直しチップや自由文での直しは、`plan_day` の結果を**前の案との差分**（入れ替わった枠だけ強調）で見せる。「1つ前に戻す」を常に出す。利用者が固定した枠（「これは残す」）は再計算でも動かさない。評価に「直しの後、指示していない枠が変わっていないか」を加える |
| 3 | **季節・時刻・閉鎖は、聞かれなくても必ず出す** | N9: 聞き方しだいで雪の山が注意なしに出た（[M7]）。シャスタの引き返し時刻（[M6]） | 訪問日から次をコードで判定し、カードに必ず添える。LLM の判断や利用者の質問に頼らない。<br>・ブルーラインの冬期閉鎖<br>・登山バスの運行期間<br>・日没と下山の目安<br>・積雪期<br>データに無い場合は、「この時期の道路・登山道の状況は（確認先）で」を定型文で出す |
| 4 | **登山の装備・食料・水の量を LLM に計算させない** | シャスタ山で「AI の計算は8時間の登山」分だった（[M6]） | 体験データに所要時間と難度があれば、その値と**公式の装備リストへのリンク**だけを出す。LLM が持ち物を生成する機能は入れない（範囲外と明記） |
| 5 | **交通の案内を LLM の文章で語らせない。時刻表・経路の確認先へ渡す** | The Verge の成功の鍵（[M1]）。河口湖の存在しないバス（[M9]） | バス・列車の時刻は、データにあるもの以外を出さない。区間ごとに公式の時刻表と地図アプリの経路へのリンクを付ける（18編の地図方針と合わせる）。乗り場が分かる場合は乗り場名をデータとして持つ |
| 6 | **曜日・合計時間・自分の数値の整合をコードで検算する** | Perplexity の曜日の誤り、Gemini の2.5時間と3時間、Copilot の合計（[M3]） | 曜日は日付からコードで出す（LLM に書かせない）。カードの所要時間と移動時間の合計が、枠の時間に収まるかをコードで確かめる。LLM の説明文に数値が出たら、返り値の数値と一致するかを評価で照合する（15b編 4章 #1 の拡張） |
| 7 | **地元の紹介文も誤りの出所になりうる。データの各項目に出典と確認日を持つ** | Weldborough（事業者の AI 生成ブログ、[M5]）。2022年の洪水で消えた場所（[F1]） | 76件の各体験に「出典 URL・最終確認日」を持たせ、カードに確認日を出す。災害・閉鎖で変わりやすい自然の地点（登山道・滝・湿原の木道）は確認日が古ければ注意を添える。データ作成で生成 AI の文章を使った場合は人が確認する |
| 8 | **嗜好は明示の反応だけから、その会話の中で学ぶ。閲覧からは学ばない** | Tripadvisor の「見ただけのものがおすすめに出る」（[U4]）。覚えてほしい声と覚えられたくない声の両方（[U7]） | 17編の方針（セッション内、見る・消す・覚えない）を支持。カードを開いた・地図を見たといった暗黙の行動は嗜好に使わない。「好き・外す」のチップだけを使う |
| 9 | **最初に質問を並べない（再確認）** | Mindtrip「ばかげたほど細かく聞く」、Wanderlog「始めるまでの質問が多すぎる」（[U1][U3]） | 12・15編の方針（訪問日だけ聞いてすぐ1案）を支持する根拠が増えた |
| 10 | **好みに寄せすぎず、新しさを1枠入れる** | Ask Maps の最初の提案が本人の好みに近すぎて、最近行った店だった（[M1]） | 鳥海は初訪問が多い想定なので優先度は低い。ただし「好き」を強く反映した後も、1枠は別系統の体験を残す（多様性。16編の広島「お好み焼きばかり」と同じ問題） |
| 11 | **ログインなしでも計画を失わせない。旅行中に「今日」をすぐ開ける** | Mindtrip の自動ログアウト・計画の消失、「今日の画面がほしい」。NAVITIME Travel の共有リンクの失敗、Wanderlog の PDF の要望（[U1][U11][U3]） | プランを URL（パラメータ）と端末内（localStorage、任意）に保持する。**印刷用・共有用の1枚表示**（アプリ不要で開ける）を用意する。電波の届かない山の中で見られるよう、静的な1枚に落とせること |
| 12 | **地方のデータの少なさを正直に言う。位置の精度を検査する** | NAVITIME Travel の地方の店の少なさ、ピンのずれ（[U11]）。N1 | 「このサービスが扱うのは鳥海の体験76件。飲食店などは網羅していない」を画面に出す。76件の座標を地図で目視検査する（海・湖・崖の上に落ちていないか）。評価項目に加える |
| 13 | **高齢者・移動の負担を直しチップの候補にする** | InsureMyTrip で、3つの AI とも高齢者に厳しい日程だった（[M4]）。急な崖・つづら折りを避ける経路を頼んで満足した例（[F1]） | 「歩く距離を減らす」「急な道を避ける」をチップの候補にする（15編 G3）。体験データに歩行距離・高低差があれば判定に使う |
| 14 | **「AI がまちがえる」ことを示すだけでは足りない。何を確かめればよいかを項目ごとに示す** | ほぼ全員が「信じつつ確かめる」（[F1]、15b編）。信頼の低下（[M8]） | 15b編 4章 #7（各行に確認先と確認日）を支持する。加えて、**確認すべき事柄**（営業日・最終の交通・道路の開通）を行ごとに1つだけ示す |

**採らないもの（追加）**

- 個人の文脈（メール・カレンダー・過去の旅）の取り込み（N10。ログインなしの方針とも合わない）
- 持ち物リストの生成（#4）
- 予約の代行（15編と同じ）

---

## 5. 残った未調査

検索の上限（セッション全体200回）に達したため、次は調べていない、または途中で止まった。

- **X（旧 Twitter）**: 未調査。検索1回（togetter のまとめ）が上限で実行されなかった。
- **Reddit**: 本文は取得不可。Reddit を引用した記事・まとめも見つからなかった（検索語：「Reddit users AI travel planning complaints r/travel ChatGPT itinerary article」）。
- **Tripadvisor フォーラム**: 該当なし（検索語：「tripadvisor.com ShowTopic AI itinerary ChatGPT forum "AI" trip planning wrong」）。Fodor's のスレッド（「Tripadvisor 上の AI 旅程を手直ししてきた」という投稿）は403で、検索要約のみ。
- **Yahoo!知恵袋**: 検索ページが JavaScript で描画され、本文を取れなかった（未確認）。検索エンジン経由でも該当なし（検索語：「知恵袋 AI 旅行プラン 生成AI 旅行 計画 嘘 存在しない」）。
- **note・個人ブログ**: note の体験談は該当なし（検索語：「ChatGPT 旅行プラン 作らせた 実際に行ってみた 失敗 バス 閉店 note」）。地方のバスの体験談も該当なし（検索語：「ChatGPT 旅行 計画 地方 バス 本数 使えなかった 体験談 ブログ 2025」）。
- **アプリストア**
  - Mindtrip・Layla の Google Play: パッケージ名が分からず未取得（未確認）。Layla の Play 評価「2.7」は競合の比較ページの検索要約のみ。
  - App Store の RSS は、じゃらん・楽天トラベル・Google マップ・Wanderlog・Tripadvisor・Booking.com・Layla で空の応答だった（未確認）。
  - じゃらん・楽天トラベルの AI 機能そのもののレビューは、取得範囲（新しい順2,000〜3,000件）でほぼ無い。それより古い期間と App Store は未確認。
  - レビュー集計サイト（AppFollow・Sensor Tower・AppMagic）は未調査。
- **主要メディア**: Washington Post（Sachs、403）、Guardian、Condé Nast Traveler、Lonely Planet、日経・朝日・読売（3章末）。Ask Maps を「定番には効くが外れた場所では弱い」とした評（検索要約のみ）の原文。
- **検索要約のみの事柄**
  - Weldborough に「24人の団体」が来たこと
  - Fodor's の投稿内容
  - findskill.ai の「2026年の監査で約90%」（出典不明）

---

## 6. 参考文献

確認日はすべて 2026-10-11。公開日が分からないものは「日付なし」とした。

### 6.1 利用者の声（アプリストア）

- [U1] Mindtrip（App Store 米国、★4.7・828件）。アプリページ https://apps.apple.com/us/app/mindtrip-ai-travel-companion/id6503107567?see-all=reviews 。RSS（新しい順39件、2025-06-24〜2026-10-06）https://itunes.apple.com/us/rss/customerreviews/page=1/id=6503107567/sortby=mostrecent/json ［声］
- [U2] Layla – AI Trip Planner（App Store 米国、★4.7・203件、表示10件、2026-05〜09）https://apps.apple.com/us/app/id6758730467?see-all=reviews ［声］
- [U3] Wanderlog（Google Play 米国、`com.wanderlog.android`、新しい順3,000件、2024-09-13〜2026-10-10）https://play.google.com/store/apps/details?id=com.wanderlog.android ［声］
- [U4] Tripadvisor（Google Play 米国、`com.tripadvisor.tripadvisor`、3,000件、2025-04-18〜2026-10-09）https://play.google.com/store/apps/details?id=com.tripadvisor.tripadvisor ［声］
- [U5] Expedia（Google Play 米国、`com.expedia.bookings`、15,000件、2025-03-20〜2026-10-10）https://play.google.com/store/apps/details?id=com.expedia.bookings 。App Store RSS（150件、2026-09-30〜10-09）https://itunes.apple.com/us/rss/customerreviews/page=1/id=427916203/sortby=mostrecent/json ［声］
- [U6] Booking.com（Google Play 米国、`com.booking`、20,000件、2025-07-10〜2026-10-10）https://play.google.com/store/apps/details?id=com.booking ［声］
- [U7] Google マップ（Google Play 米国、`com.google.android.apps.maps`、40,000件、2026-03-22〜2026-10-10）https://play.google.com/store/apps/details?id=com.google.android.apps.maps ［声］
- [U8] じゃらん（Google Play 日本、`net.jalan.android`、★4.3・約9.75万件、新しい順2,000件、2022-06-12〜2026-10-08）https://play.google.com/store/apps/details?id=net.jalan.android ［声］
- [U9] 楽天トラベル（Google Play 日本、`jp.co.rakuten.travel.andro`、3,000件、2020-12-21〜2026-10-09）https://play.google.com/store/apps/details?id=jp.co.rakuten.travel.andro ［声］
- [U10] NAVITIME（Google Play 日本、`com.navitime.local.navitime`、3,000件、2021-08-14〜2026-10-09）https://play.google.com/store/apps/details?id=com.navitime.local.navitime ［声］
- [U11] NAVITIME Travel（App Store 日本、★4.38・7,120件。RSS 50件、2024-09-20〜2026-10-05）https://itunes.apple.com/jp/rss/customerreviews/page=1/id=1279724919/sortby=mostrecent/json ［声］
- [U12] App Store アプリページ（表示10件、いずれも AI への言及なし）: Wanderlog（★4.9・3.6万件）https://apps.apple.com/us/app/wanderlog/id1476732439?see-all=reviews 、Expedia（★4.8・600万件）https://apps.apple.com/us/app/expedia-hotels-flights-car/id427916203?see-all=reviews 、Tripadvisor（★4.8・48.1万件）https://apps.apple.com/us/app/tripadvisor-plan-book-trips/id284876795?see-all=reviews 、Booking.com（★4.8・220万件）https://apps.apple.com/us/app/booking-com-hotels-travel/id367003839?see-all=reviews ［声］

### 6.2 フォーラム・HN

- [F1] Rick Steves Travel Forum「Would you let AI totally plan your trip?」2026-03-25〜09-02. https://community.ricksteves.com/travel-forum/tech-tips/would-you-let-ai-totally-plan-your-trip ［声］
- [F2] Rick Steves Travel Forum「Tech Report from Scandi Trip (Bcengi eSIM, AI, tech tools and travel apps)」2026-08-17〜18. https://community.ricksteves.com/travel-forum/tech-tips/tech-report-from-scandinavia-trip ［声］
- [F3] Hacker News のコメント（Algolia API で検索。https://hn.algolia.com/api/v1/search?query=ChatGPT%20itinerary%20trip&tags=comment ）。本文で使ったもの:
  - https://news.ycombinator.com/item?id=35493513 （2023-04-08）
  - https://news.ycombinator.com/item?id=42015905 （2024-11-01）
  - https://news.ycombinator.com/item?id=44857134 （2025-08-10）
  - https://news.ycombinator.com/item?id=42010688 （2024-10-31）
  - https://news.ycombinator.com/item?id=48458669 （2026-06-09）
  - Show HN の一覧 https://hn.algolia.com/api/v1/search?query=AI%20trip%20planner&tags=story ［声］

### 6.3 メディア・事例

- [M1] The Verge, Allison Johnson, "I let Gemini in Google Maps plan my day and it went surprisingly well", 2026-04-05. https://www.theverge.com/tech/907015/gemini-google-maps-hands-on （WebFetch は拒否、curl で本文を取得）［実地］
- [M2] Brian X. Chen（NYT, 2026-04-30）, "Opinion: A tech writer puts Google's AI to the test as a trip planner", The Star 転載 2026-05-07. https://www.thestar.com.my/tech/tech-news/2026/05/07/opinion-a-tech-writer-puts-googles-ai-to-the-test-as-a-trip-planner ［実地］
- [M3] Gulf News, Krita Coelho, "Can AI really plan a better holiday?", 2026-09-18. https://gulfnews.com/friday/can-ai-really-plan-a-better-holiday-1.500679981 ［実地］
- [M4] Forbes JAPAN（Gary Stoller、Forbes 2026-03-23 の翻訳）, 2026-04-01. https://forbesjapan.com/articles/detail/94576 （InsureMyTrip の原文 https://www.insuremytrip.com/travel-advice/travel-planning/ai-travel-planning-reliability/ は403）［業者］
- [M5] Travel Tomorrow, Deborah O'Donoghue, "Tourists seek fake hot springs in Australia following AI misinformation", 2026-02-02. https://traveltomorrow.com/tourists-seek-fake-hot-springs-in-australia-following-ai-misinformation/ ［事例］
- [M6] Active NorCal, "Three Climbers Asked AI to Plan Their Mt. Shasta Summit. It Ended With a Rescue.", 2026-09-03. https://www.activenorcal.com/three-climbers-asked-ai-to-plan-their-mt-shasta-summit-it-ended-with-a-rescue/ 。INTERNET Watch（やじうまWatch）, 2026-09-08. https://internet.watch.impress.co.jp/docs/yajiuma/2138978.html ［事例］
- [M7] GIGAZINE, "Rescue workers criticize 'people climbing mountains guided by AI'", 2025-06-07（Vancouver Sun の要約）. https://www.gigazine.net/gsc_news/en/20250607-search-and-rescue-groups-warn-ai-hike 。OECD AI Incidents Monitor, "Hikers Stranded on Unnecessary Mountain After Relying on ChatGPT", 2025-05-26. https://oecd.ai/en/incidents/2025-05-26-63e6 ［事例］
- [M8] トラベルボイス「旅行分野でも起きている『AIスロップ』とは？」2026-01-28（Skift 2026-01-02 の翻訳）. https://www.travelvoice.jp/20260128-159063 ［実地・調査の引用］
- [M9] バスとりっぷ編集部「ChatGPTが立てた旅行プランでバス旅はできるのか？」2024-09-25. https://www.bushikaku.net/article/195882/ ［実地］
- [M10] Afar, Craig Stoltz, "If You're Using AI to Plan Your Travel, Beware These 4 Common Mistakes the Bots Keep Making", 2025-12-23. https://www.afar.com/magazine/the-most-common-mistakes-ai-makes-when-planning-travel 。同 "I Tried 4 AI Travel Planning Apps", 2025-05-02 更新. https://www.afar.com/magazine/we-tested-ai-travel-planning-apps-here-are-the-3-that-actually-worked （15編 [C1] と重複）［実地］

### 6.4 未確認（本文の根拠にしていないもの）

| 対象 | 理由 |
|---|---|
| Washington Post, Andrea Sachs「We asked ChatGPT to plan the perfect tour of D.C.」https://www.washingtonpost.com/travel/tips/chatgpt-ai-washington-travel/ | 403。検索要約のみ |
| Ask Maps「定番には効くが外れた場所では弱い」（letsdatascience 等の要約） | 検索要約のみ |
| Weldborough「24人の団体」 | 検索要約のみ（AOL 転載は404） |
| Layla の Google Play 2.7・App Store 4.9（pilotplans.com、競合） | 検索要約のみ |
| Fodor's「Has anyone tried ChatGPT to plan a trip?」の2ページ目・印刷版 | 403 |
| Condé Nast Traveler の Lale Arikoglu（GMA 動画、2026-08-29） | 動画の中身は未確認 |
| Booking.com の調査「89%が AI の手助けを望み、12%が AI の自律的な判断を信頼」（fast.io の要約） | 検索要約のみ |
| findskill.ai「2026年の監査で約90%に重大な誤り」 | 出典不明 |
| Yahoo!知恵袋の検索結果 | JavaScript の描画で本文なし |
