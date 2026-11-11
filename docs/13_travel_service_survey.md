# 既存のAI旅行企画サービスの調査 — 利用者の負担を少なく旅行プランを示す設計

- ステータス: 調査報告（Stage 2 の設計検討用）
- 作成日: 2026-10-11（すべての出典の確認日も 2026-10-11）
- 関連: `docs/12_stage2_requirements.md`（S3 利用者から受け取る条件、S4 機能の範囲）

## 0. 調査の方法と限界

- 各サービスについて Web 検索で候補を探し、**実ページを開いて確認できた内容だけ**を本文に書いた。検索結果の要約にしか出てこない事柄は「未確認」として 2.4 節に分けた。
- 公式の発表・ヘルプと、実際に使った記事（ハンズオン）を分けて書いた。公式の発表は「できる」と書いていても、実際の挙動は確かめていない。
- 開けなかったページ: Tripadvisor AI Assistant（403）、Layla 公式（429）、Expedia 公式ニュースルーム（429）、JR東日本の報道発表 PDF（403）、The Verge の Ask Maps 実地記事（原文は未取得）、Android Authority（403）、Axios（403）。これらに頼る記述は本文に入れていない。
- 私自身は各サービスを操作していない。「質問の仕方」「提示の形」は、公式の説明と第三者の記事から読み取れた範囲で書いた。

---

## 1. 要約 — 共通して採られている設計パターン

| # | パターン | 内容 | 採っているサービス（確認できたもの） |
|---|---|---|---|
| P1 | **自由文の一言で始めさせ、必須項目は最小にする** | 最初の画面で項目を並べない。「行き先」「日付・日数」以外は文中にあれば使い、なければ聞かずに進める | Google AI Mode Canvas（「どんな旅行か伝えて Create Canvas」）、Gemini（行き先と日付が基本、他は文脈から）、Booking.com AI Trip Planner、Mindtrip、ChatGPT の Expedia／Booking.com アプリ、NAVITIME Travel AI チャット、るるぶ＋AIチャット |
| P2 | **入力を「選ぶだけ」の2〜3項目に絞る**（フォーム型） | 自由文の代わりに、少数の選択肢で始める。既定値を置いて残りをAIが決める | NAVITIME Travel（日帰り／1泊2日＋地域を選ぶだけ、2025年）、NAVITIME Travel AI（出発地・目的地＋テーマ選択、2024年）、Japan Travel by NAVITIME（出発地・目的地・日数3〜10日）、Tripadvisor（2023年版: 行き先・日付・同行者・好きな活動） |
| P3 | **聞く前にまず案を出し、あとで直させる** | 足りない条件があっても質問攻めにせず、1つ案を出してから会話や操作で修正する | Google AI Mode Canvas、Gemini、Booking.com、Mindtrip、Tripadvisor、NAVITIME（3機能とも）、Japan Travel by NAVITIME |
| P4 | **行程は1案、候補は複数** | 1日・数日の行程は「1案」を示し、宿などの候補は一覧で複数示す | Japan Travel by NAVITIME（「提案されるプランは1つ」）、Tripadvisor（日ごとの行程1つ）、Mindtrip（日ごとのテーマつき行程）／複数候補: Rakuten AI（宿を最大30軒一覧・地図）、ChatGPT の Expedia／Booking.com アプリ |
| P5 | **行程の形は「日ごと・順番つきの立ち寄り先＋地図」。分単位の時刻表は経路エンジンを持つところだけ** | 多くは「1日目: ○○、△△…」の順序リストと地図。移動時間・滞在時間を計算して時刻を出すのは、経路探索を自前で持つ NAVITIME など | 順序＋地図: Mindtrip、Google Canvas（地図つきサイドパネル）、Ask Maps（地図・経路・到着予想時刻）、Wanderlog（日ごとの色分け地図、区間の距離と所要時間）、NAVITIME（リスト＋地図）／時刻の計算: NAVITIME（時刻表・IC・滞在時間を加味した巡回経路探索） |
| P6 | **制約（移動時間・営業時間）は LLM でなくデータと経路計算に任せる** | 営業時間・移動は地点データベースや経路エンジンで照合する。LLM の文章生成に任せたものは誤りが報告されている | NAVITIME（地点データと照合して営業時間を含む実在スポットを表示、巡回経路探索）、Google（Maps の場所データ、Gemini が時刻と場所を照合）、Wanderlog（経路最適化）／誤りの報告: Mindtrip が旅行日を「過去」と誤認（Afar）。先行研究でも LLM 単独の制約充足は低い（TravelPlanner: GPT-4 で成功率 0.6%） |
| P7 | **修正は「会話」と「直接操作」の両方を用意する** | 「もっと○○」は会話で、並べ替え・削除・滞在時間は画面で直す | 会話: Google Canvas、Gemini、Booking.com、Mindtrip／直接操作: NAVITIME（滞在時間と訪問順を手動編集）、Tripadvisor（保存・編集・共有）、Wanderlog（経路最適化ボタン、時刻の手入力） |
| P8 | **天気は計画時でなく「旅行中の注意と屋内の代わり」として扱う。多くは扱っていない** | 予報を行程に組み込むサービスは確認できなかった。雨なら屋内の代わりを出す、という見せ方が一部にある | Mindtrip（雨の予報を知らせ屋内の活動を提案する例を公式ページに掲示）、Expedia Romie（天気が予定を乱しそうなら知らせ代替を出す、と発表）、安中市 観光AIコンシェルジュ（天候を踏まえて提案、と報道）／記載なし: NAVITIME、Google Canvas・Ask Maps、Tripadvisor、Booking.com |

補足（入力を減らす別の手）: 既存の情報を取り込んで入力を省くサービスも多い。Gemini（Gmail の予約確認メール）、NAVITIME「AI会話インポート」（ChatGPT 等との会話を貼るだけ）、Expedia Trip Matching（Instagram のリール）、Mindtrip「Start Anywhere」（ブログ・動画のリンク、スクリーンショット）、Rakuten AI（予約履歴から「いつもの宿」）。本プロジェクトには取り込む元が無いので対象外とする（3.4 節）。

---

## 2. サービス別の調査結果

### 2.1 一覧表

凡例: 「—」は確認したページに記載がないことを示す（機能が無いとは限らない）。

| サービス（版・日付） | 最初に聞くこと／必須 | 質問の仕方 | 提示の形 | 修正の仕方 | 制約（移動・営業時間） | 天気 |
|---|---|---|---|---|---|---|
| **Google 検索 AI Mode Canvas**（2025-11-17 公開、2026-04-17 時点で米国全ユーザー） | 「どんな旅行で、何を勧めてほしいか」を自由文で | 自由文1回→案 | サイドパネルに行程。航空・ホテル候補と地図上の観光地 | 追加の質問で調整。履歴から再開 | ホテルからの移動時間で活動を比べる例 | — |
| **Google マップ Ask Maps**（2026-03-12 発表、米国・インド） | 自由文の質問 | 自由文 | 地図＋経路・到着予想時刻・利用者の口コミ。保存・予約・ナビ開始 | — | 経路と到着予想時刻。営業時間は記載なし | — |
| **Gemini アプリ**（旅行計画の解説 2026-08-06、Gemini 3 の視覚的レイアウト 2025-11-18） | 行き先と日付が基本、好みは文中から。Gmail 等の個人情報も参照可 | 自由文。事前の質問の有無は記載なし | 地区ごとにまとめた行程。視覚的レイアウトでは写真つきの「雑誌風」行程 | 会話で調整（Afar の実地: 文字だけの行程を会話で直す） | 「時刻と場所を照合してから予定に入れる」と記載 | Spark が天気を調べる役は担うが、行程への反映は記載なし |
| **ChatGPT の Expedia／Booking.com アプリ**（2025-10 開始） | 「Expedia, 10月12〜15日のニューヨークのホテル」のように日付と行き先 | 自由文。アプリ名で呼ぶか、ChatGPT が提案 | 価格・写真・空室の一覧（複数候補）。予約は各社サイトへ | — | — | — |
| **Expedia Romie**（2024-05 発表、アルファ版） | グループチャットの会話・メールから拾う。ホテルの条件（早めのチェックインなど）を記憶 | 会話を聞いて提案 | — | — | — | 天気が予定を乱しそうなら知らせ、代替を出す（発表のみ） |
| **Booking.com AI Trip Planner**（2023-06 ベータ、解説 2023-08-25） | 自由文。「詳しく書くほど正確」と案内 | 自由文。質問するかは記載なし | 行き先・宿の候補、都市や地域の行程 | 会話でその場で調整 | — | — |
| **Tripadvisor AI 旅程**（2023-07-19 発表） | 行き先・日付・同行者・好きな活動 | 4項目（入力形式は記載なし） | 日ごとの行程1つ（数秒で生成） | 保存・編集・共有 | — | — |
| **Mindtrip**（公式ページ・FAQ 2026、実地記事 2025-02-03、Afar 2025-05-02） | 自由文。初回に「旅の好みについていくつか質問に答える」設定あり | 自由文が主。好み・予算・同行者などを話すよう案内 | 日ごとのテーマつき行程、地図、各地点のリンク、印刷・カレンダー表示 | 会話で修正、日単位で変更・削除 | Afar の実地で日付を過去と誤認する誤り | 雨の予報を知らせ屋内の活動を提案する例を掲示 |
| **Wanderlog**（公式ページ、日付なし） | 日付と行き先（旅行の詳細として） | 手作業が主。AI アシスタントに相談 | 日ごと・カテゴリ別の色分け地図。区間の距離と所要時間 | 経路最適化（順番の自動並べ替え）、手作業 | 区間の所要時間を地図に表示 | — |
| **Airbnb**（2026-10-01 報道の秋の更新） | 自由文・音声で検索 | — | 物件の比較、AI の説明文 | — | — | — |
| **NAVITIME Travel AI**（2024-03-29） | 出発地・目的地＋テーマを選ぶ | 選択式 | 立ち寄り先を「最適な順番で巡れる1日分のプラン」 | — | 順番の最適化 | — |
| **NAVITIME Travel AI チャット**（2024-11-29） | 自由文で質問・要望 | 自由文 | スポット候補。作成中のプランを考慮 | 気に入った候補をプランに追加 | — | — |
| **NAVITIME Travel 定番スポットから自動作成**（2025-02-28） | 日帰り／1泊2日を選ぶ＋地域を選ぶ | 選択式（2項目） | 公共交通・車・自転車・徒歩ごとに比較できるプラン | 編集可 | 位置関係と移動手段を考慮したルート。予約済みの特急券も反映 | — |
| **NAVITIME AI会話インポート**（2026-09-16） | 他の生成AIとの会話を貼るだけ | 入力欄なし | 公共交通・車それぞれ「1日で現実的に回れる」プランを自動提案。リスト＋地図、画像で共有 | 滞在時間と訪問順を手動編集 | 時刻表・駅・IC・滞在時間を加味した巡回経路探索。地点データと照合し営業時間を含む実在スポットを表示 | — |
| **Japan Travel by NAVITIME**（2024-09-26） | 出発地・目的地・滞在日数（3〜10日） | 対話形式 | 移動手段を考慮した**1案**。日ごとに観光地・ホテル・飲食店 | 自由にカスタマイズ可（方法は記載なし） | 移動手段を考慮 | — |
| **Rakuten AI（楽天トラベル）**（2026-05-01） | 宿泊日・設備・重視点を自由文で | 自由文 | 宿の複数候補（最大30軒、一覧・地図） | 取れないときは近い価格帯・似た部屋を提案 | — | — |
| **るるぶ＋AIチャット**（2025-02-07） | 「どこに行こうかな」のような曖昧な相談で可 | LINE 上のキャラクターとの会話 | るるぶ情報版・るるぶDATA に基づく情報 | — | — | — |
| **JR EAST Travel Concierge**（実証 2024-07〜、第2弾 2025-08〜2026-01） | 滞在期間・興味・行きたいスポット・嗜好（第2弾の長期プラン） | チャット | スポット提案→選んだ場所を含む旅程を生成。第2弾で「スキマ時間」の短時間プラン | 対話で絞り込み | — | — |
| **HIS AIアバター**（2026-09-01 報道） | 店頭スタッフと話すように | 自然な会話 | 旅行プランの提案 | — | — | — |
| **安中市 観光AIコンシェルジュ**（2026-01 開始、2026-02-13 報道） | — | 会話形式、ブラウザでQRから | 飲食店・体験・立ち寄り先の提案 | — | 滞在時間・移動条件を踏まえる（報道） | 天候を踏まえる（報道、扱いの詳細は記載なし） |

### 2.2 要点（海外）

**Google（検索 AI Mode Canvas／Ask Maps／Gemini）**
- 入口は一貫して自由文1回。Canvas は「旅行の種類と勧めてほしいもの」を伝えて Canvas を作る。必須項目の一覧は示されていない。
- 案は先に出し、追加の質問で直す。Canvas は進行を自動保存し、後から再開できる。
- 提示は「サイドパネルの行程＋地図」。Ask Maps は地図・経路・到着予想時刻を返し、保存・予約・ナビに直結する。
- 制約は Maps の場所データ（3億件の場所と口コミ）と経路計算に頼る。Gemini の解説記事は「時刻と場所を照合してから予定に入れる」と書く。営業時間・天気の扱いは確認したページに記載がない。
- Afar の実地評価（2025-05-02）では、Gemini は旅行専用の画面を持たず文字だけの行程だったが、事実とリンクの正確さは4製品中で最も安定していた。

**OpenAI（ChatGPT の Expedia／Booking.com アプリ）**
- 日付と行き先を含む一文で呼び出し、価格・写真・空室の複数候補を会話内に出す。予約は各社サイトで完了する。行程づくりの機能は確認できなかった。

**Expedia（Romie）**
- 2024-05 に発表したアルファ版。グループチャットやメールから好みを拾い、入力させない設計。天気が予定を乱しそうなら知らせて代替を出す、と発表している（実際の挙動は確認できない）。

**Booking.com AI Trip Planner**
- 自由文。公式の使い方は「できるだけ詳しく書く」「自然な文で」「行程を直接頼む」。入力の負担を利用者側に置く説明になっている。

**Tripadvisor**
- 2023年版は「行き先・日付・同行者・好きな活動」の4項目で、日ごとの行程を数秒で出し、保存・編集・共有できる。現行の AI Assistant ページは開けず、未確認。

**Mindtrip**
- 自由文で始め、好み・予算・同行者などを話すよう案内する。初回の「好みの質問」（オンボーディング）もある。
- 行程は日ごとのテーマつきで、地図・リンクつき。Afar の実地では、地図で距離が分かり、日単位で変更・削除できる点が評価された一方、日付を過去と誤認する誤りがあった。Travel Awaits の実地（2025-02-03）では、最初の案が混雑する定番を含み、追加の一言で直った。Mindtrip が事前に質問したという記述はない。
- DMO 向けにも提供している（Visit Anaheim、2026-01-27）。観光局のサイト上で AI が質問し、体験を勧め、行程を作る。

**Wanderlog**
- AI はおまけで、手作業で組む行程表と地図が主。区間の距離と所要時間を地図で見せ、「経路最適化」で順番を並べ替える。

**Airbnb**
- 2026 年秋の更新は自由文・音声での検索と物件比較が中心で、行程づくりは確認できなかった。

**Layla**
- 公式ページを開けず、確認できなかった。

### 2.3 要点（日本）

**NAVITIME（最も参考になる）**
- 入力を減らす工夫を段階的に重ねている。(1) 出発地・目的地＋テーマを選ぶ（2024-03）、(2) 自由文チャットで候補を探しプランに追加（2024-11）、(3) **日帰り／1泊2日と地域を選ぶだけ**で定番スポットからプランを作る（2025-02）、(4) 他の生成AIとの会話を貼るだけでプランにする（2026-09）。
- どの版も**1日分（または日ごと）の順番つきプランを1つ**出し、リストと地図で見せる。
- 制約は自社の経路技術で解く。「時刻表データ、駅や高速道路のIC情報、滞在時間を加味した巡回経路探索」で訪問順を決め、抽出したスポットを地点データと照合して営業時間を含む実在の情報を出す（2026-09-16）。LLM はスポットの選定と説明、経路と時間はコード、という分担。
- 修正は手動（滞在時間と訪問順の編集）。移動手段ごと（公共交通・車・自転車・徒歩）に比較できる。
- 天気の扱いは確認したどの記事にも記載がない。

**楽天トラベル（Rakuten AI）**
- 宿泊に特化。宿泊日・設備・重視点を伝えると複数候補を一覧・地図で出す。取れない場合は近い価格帯や似た部屋を代わりに出す（代替の提示）。行程づくりは確認できなかった。

**JTB／るるぶ**
- JTB 本体の生成AI旅行プランサービスは確認できなかった。JTBパブリッシングの「るるぶ＋AIチャット」（LINE、2025-02-07）は「週末どこに行こうかな」という曖昧な相談に応じる。情報源をるるぶ情報版とるるぶDATAに限っている。キャラクター紹介に「たまに間違ったことを教えちゃう」と書き、誤りの可能性を前もって伝えている。

**じゃらん（リクルート）**
- 確認できたのは 2024-03 の「テーマ検索」と「旅程管理」の試験提供で、生成AIではなく**キーワードを選ぶ**方式（エリア・宿・スポット・体験を探し、地図で位置関係を見ながら旅程として管理）。生成AIの対話機能は二次情報しか見つからず、確認できなかった。

**HIS**
- 「HIS AIアバター」（韓国旅行向け、2026-09-01 報道）。店頭スタッフと話すように会話してプランを出すとされるが、質問の内容や提示の形は記載がない。

**JR東日本 JR EAST Travel Concierge（実証）**
- 訪日客向け。「スポット提案→行きたい所を選ぶ→その場所を含む旅程を生成」の3段構成（2024-07）。第2弾（2025-08〜2026-01）で、観光の合間に使う「スキマ時間」の短時間プランを追加。入力項目の詳細と提示の形は、開けた記事に記載がなかった。

**自治体・DMO・観光庁**
- 安中市 観光AIコンシェルジュ（2026-01 開始）: ブラウザ型でアプリ不要、QR から入る。興味・滞在時間・天候・移動条件を踏まえ、飲食店・体験・立ち寄り先を会話で提案すると報じられている。天候の反映方法の詳細は記載なし。
- 東京ナビゲーションAI（東京都、2026-04-01 更新）: 観光案内・ルート紹介・交通アクセス・イベントの会話型案内。旅程作成機能は記載がない。
- 青森県 オールインクルーシブAI観光コンシェルジュ: 2026 年度に構築を公募中。仕様の詳細は募集要項（未確認）。
- 京都・嵐山の実証（2024-10-04 報道）: 生成AIでルートを提案したが、(1) 電車移動の負担を上回る動機づけが要る、(2) ルート提案のたびに生成AIを動かすので利用者が増えると費用が大きい、という課題が出た。
- 観光庁「観光地・観光産業の生成AIの効果的な活用に向けて」（2025-05-20 更新）: 掲載された活用例は業務効率化（社内FAQ、問い合わせ回答案、アンケート集計、口コミ分析、宿泊プラン案）が中心で、旅行者向けの旅程提案の事例は見当たらなかった。

### 2.4 先行研究（制約の扱いの根拠として）

- **TravelPlanner**（Xie ほか, ICML 2024 Spotlight, arXiv:2402.01622, 2024-02-02 初版）: 予算・営業・移動などの制約を満たす旅行計画のベンチマーク。最も強い GPT-4 でも成功率 0.6%。言語エージェントは課題からの逸脱、ツールの誤用、複数制約の追跡が苦手。
- **LLM-Modulo**（Gundawar ほか, arXiv:2405.20625, 2024-05-31）: 同じベンチマークで、外部の検証器（批評器）が LLM の案を検査して差し戻す構成にすると、GPT-4 Turbo で基準の 4.6 倍、GPT-3.5 Turbo で 0%→5% に改善。

→ 「判定はコードで行い、LLM に委ねない」（01編 原則1）は先行研究とも NAVITIME の分担とも合う。

### 2.5 未確認事項（本文の根拠にしていないもの）

- The Verge の Ask Maps 実地記事（2026年春）で「タコス店に開店の約15分前に着いた」「場所の誤りが1件」とされる点。検索結果の二次要約にしか出てこず、原文を開けなかった。
- Tripadvisor 現行 AI Assistant の「追加の質問で絞り込む」「日の並べ替え・立ち寄り先の追加削除」。検索結果にのみ出て、ページは 403。
- Layla の「天気予報・リアルタイムデータ連携」。公式ページが 429。
- Wanderlog の「日を自動で埋める（Auto-fill day）」。第三者の記述のみ。
- じゃらんnet の生成AI対話機能（「じゃらんnetチャット」）の内容と提供状況。

---

## 3. 本プロジェクトへの適用提案

前提: 体験76件（開催期間・予約締切・難易度・体力・交通手段は全件、`duration_band` 65件、`duration_minutes_*` 45件、`indoor_outdoor` と `weather_dependency` は全件、`alternatives` は全件で `bad_weather` 理由の代替が29件）。移動時間のデータは無い。天気・クマ・道路は値を持たない（01編 D2）。

### 3.1 方針（一言で）

**「訪問日だけ聞いて、すぐ1案を出す。直したければ一言で」。** NAVITIME の「選ぶ項目は2つだけ」「1日分の順番つきプランを1つ」「経路と時間はコード」と、Google・Mindtrip の「自由文で始めて会話で直す」を組み合わせる。

### 3.2 対話の流れ

```
① 最初の一言（自由文）
   例:「8月10日に家族で鳥海山のあたりを回りたい」
   └ 画面の空状態にスターター（既存の「スターター」の仕組み）を3つ置く
     「今度の週末、日帰りで」「子ども連れで楽に」「車なしで」

② 足りないのが訪問日だけなら、1回だけ聞く
   「いつ行かれますか？（例: 8月10日、今度の土曜）」
   └ 訪問日以外は聞かない。人数・年齢・体力・車は文中にあれば使う
   └ 訪問日があれば ② は飛ばす

③ suggest_activities（コード）で判定 → 1日プランを1案だけ出す
   ・「午前／昼／午後」の3枠に体験を置く（分単位の時刻は出さない）
       枠の埋め方は duration_band で決める（3.3）
   ・各体験に 判定結果（成立・要確認）と理由、警告（当日の天気・クマ・道路の確認先）
   ・前提を1行で明示：「車で移動、大人のみ、体力はふつう、として組みました」
   ・「入れなかった体験」を短く（例:「○○は予約締切（3日前）を過ぎています。代わりに△△」）

④ 最後に直し方を3つだけ示す（チップ or 文中の例）
   「もっと楽に」「雨の日版」「車なしで」

⑤ 修正は会話で（一言 → 条件を1つ変えて ③ をやり直し、1案を出し直す）
   ・「もっと楽に」→ 難易度・体力の上限を1段下げる
   ・「雨の日版」→ indoor / weather_dependency が低いもの＋ alternatives(bad_weather) に差し替え
   ・「車なしで」→ access_modes に車以外があるものに絞る
   ・「子どもが小学生」など新しい条件 → 年齢規則で判定し直す
```

### 3.3 プランの組み方（シンプル版）

- **時刻でなく時間帯の枠で組む。** 所要時間が分で揃っているのは45件、移動時間は0件なので、分単位の時刻表は出さない（NAVITIME のような経路エンジンが無い）。`duration_band` で枠を割り当てる。
  - `D4_6to12h`（11件）: 1日を占める。他は入れない
  - `D3_3to6h`: 午前か午後の1枠
  - `D1_under1h`／`D2_1to3h`: 残りの枠に1〜2件
  - `duration_band` なし（11件）: 枠に入れず「所要時間は要確認」として候補欄に回す
- **同じ地域でまとめる。** `site_ids` が同じか近い（同じ山麓・同じ市町村）体験だけで1日を組み、移動時間の計算を避ける。移動の分数はデータが無いので書かない。代わりに「同じ地域の体験でまとめています。体験の間の移動時間は含んでいません」と書く。
- **入山時刻などの締切はコードで守る。** `operating_hours.last_entry_deadline`（20件、例: 入山14時まで）がある体験は午前枠にしか置かない。
- **1案だけ出す。** 複数案を並べると読む負担が増える。代わりは「入れなかった体験」と「直し方」で示す。

### 3.4 採用するパターンと採用しないパターン

| パターン | 判断 | 理由 |
|---|---|---|
| P1 自由文の一言で始め、必須は最小 | **採用** | 12編 S3 の「訪問日だけ必須」と一致。Google・Gemini・Mindtrip・NAVITIME チャットで共通 |
| P2 選ぶだけのフォーム | **一部採用**（スターターと修正チップのみ） | 最初にフォームを出すと入力が増える。NAVITIME のように「選ぶだけ」の利点は、既存のスターターと末尾の3チップで取り入れる。旧フロントの初期嗜好パネル（`PlanPreferencePanel`）は戻さない |
| P3 先に案を出し後で直す | **採用** | 質問攻めにしない（12編 S3）。足りない条件は前提として明示し、違えば一言で直してもらう |
| P4 行程は1案 | **採用** | Japan Travel by NAVITIME と同じ。複数案は読む負担が増える |
| P5 分単位の時刻表 | **採用しない**（時間帯の枠で代える） | 所要時間45/76件、移動時間データなし。NAVITIME の時刻計算は自前の経路エンジンが前提 |
| P5 地図表示 | **採用しない**（当面） | フロントの改修が大きい。Wanderlog・Mindtrip の地図は便利だが、1日・同一地域なら文章で足りる |
| P6 制約はコードで判定 | **採用** | NAVITIME の分担、TravelPlanner・LLM-Modulo の結果、01編 原則1 と一致 |
| P7 会話で修正 | **採用** | チャット画面だけで済む |
| P7 画面での並べ替え・削除 | **採用しない** | フロントの部品が要る。1日3枠なら会話で十分 |
| P8 天気予報の取り込み | **採用しない** | 01編 D2。予報を反映するサービス自体が確認できなかった |
| P8 雨の日の代わり | **採用**（求められたときだけ） | Mindtrip・Romie の見せ方。データ（`indoor_outdoor`、`weather_dependency`、`alternatives` の `bad_weather` 29件）で作れる。天気を判定するのではなく「雨の場合の案」として出す |
| 外部情報の取り込み（メール・SNS・他AIの会話） | **採用しない** | 取り込む元が無い。入力欄が増える |
| 好みの記憶・オンボーディング質問 | **採用しない** | 1回きりの来訪者が主。Mindtrip 型の事前質問は負担になる |
| 予約の代行 | **採用しない** | 12編 4章で範囲外 |
| 誤りの可能性の明示 | **採用** | るるぶ（キャラ紹介）・Gemini（「間違えることがあります」）と同じく、当日の状況の確認を毎回促す（12編 S7） |

### 3.5 12編への影響

- 12編 S4 は「(d) 1日の行程を組む」を後回しにしている。本調査からは、**時間帯3枠・同一地域・1案**に絞れば、移動時間データなしで作れる。分単位の時刻表と地図は後回しのままでよい。
- 追加の値は不要。`duration_band` の欠けている11件を埋めると、プランに入れられる体験が増える。
- 嵐山の実証が挙げた「提案のたびに生成AIを動かす費用」は、ローカルLLMなので当てはまらない。ただし修正のたびに LLM の生成が走るので、応答時間は評価で確認したい。

---

## 4. 参考文献

確認日はすべて 2026-10-11。

### 海外
1. Google, "New ways to plan travel with AI in Search"（AI Mode Canvas）, 2025-11-17. https://blog.google/products/search/agentic-plans-booking-travel-canvas-ai-mode/
2. Google, "7 ways to travel smarter this summer, with help from Google", 2026-04-17. https://blog.google/products-and-platforms/products/search/summer-travel-tips-google-search-ai/
3. Google, "Ask Maps and Immersive Navigation: New AI features in Google Maps", 2026-03-12. https://blog.google/products-and-platforms/products/maps/ask-maps-immersive-navigation/
4. Google, "How Gemini plans custom trips with detailed itineraries", 2026-08-06. https://blog.google/products-and-platforms/products/gemini/how-gemini-plans-trips/
5. Google, "Gemini 3 brings upgraded smarts and new capabilities to the Gemini app", 2025-11-18. https://blog.google/products-and-platforms/products/gemini/gemini-3-gemini-app/
6. Google Gemini ヘルプ「Use visual layout or dynamic view in Gemini Apps」, 日付なし. https://support.google.com/gemini/answer/16741341
7. TechCrunch, "Google rolls out new vacation planning features to Search, Maps, and Gemini", 2025-03-27. https://techcrunch.com/2025/03/27/google-rolls-out-new-vacation-planning-features-to-search-maps-and-gemini
8. PCWorld, "Gemini just became your new Google Maps buddy", 2026-03-12. https://www.pcworld.com/article/3086987/gemini-just-became-your-new-google-maps-buddy.html
9. Skift, "ChatGPT Travel Apps Are Now a Thing – Starting with Booking.com and Expedia", 2025-10-06. https://skift.com/2025/10/06/expedia-booking-chatgpt-apps-openai/
10. Upgraded Points, Expedia and Booking.com apps in ChatGPT, 2025-10-07 更新. https://upgradedpoints.com/news/expedia-booking-apps-live-inside-chatgpt/
11. AltexSoft, "ChatGPT Turns into a Travel Hub with Expedia and Booking.com Integrations", 2025-10-13 更新. https://www.altexsoft.com/travel-industry-news/chatgpt-turns-into-a-travel-hub-with-expedia-and-booking-com
12. BGR, "Expedia's Romie wants to be your AI travel agent", 2024-05-14. https://bgr.com/tech/expedias-romie-wants-to-be-your-ai-travel-agent/
13. Booking.com, "How Booking.com's AI Trip Planner Can Inspire Travelers…", 2023-08-25. https://news.booking.com/how-bookingcoms-ai-trip-planner-can-inspire-travelers-to-plan-that-last-minute-summer-vacation/
14. Tripadvisor, "Tripadvisor launches AI-powered travel planning product", 2023-07-19. https://tripadvisor.mediaroom.com/Tripadvisor-launches-AI-powered-travel-planning-product
15. Mindtrip 公式トップ, 日付なし. https://mindtrip.ai/
16. Mindtrip Traveler FAQs, 日付なし（© 2026）. https://resources.mindtrip.ai/travelers/help/traveler-faqs.md
17. Visit Anaheim, Mindtrip との提携発表, 2026-01-27. https://www.visitanaheim.org/articles/post/visit-anaheim-leverages-mindtrips-ai-powered-planning-tool-to-elevate-the-visitor-journey
18. TechCrunch, Mindtrip "Start Anywhere", 2024-07-31. https://techcrunch.com/2024/07/31/travel-startup-mindtrips-new-feature-lets-you-build-an-itinerary-from-a-screenshot-youtube-or-tiktok-video
19. Travel Awaits, "Inside new travel AI Mindtrip"（実地）, 2025-02-03. https://www.travelawaits.com/3005771/inside-new-travel-ai-mindtrip/
20. Afar, "We Tested AI Travel Planning Apps—Here Are the 3 That Actually Worked"（実地）, 2025-05-02 更新. https://www.afar.com/magazine/we-tested-ai-travel-planning-apps-here-are-the-3-that-actually-worked
21. Wanderlog, "Plan a trip", 日付なし. https://wanderlog.com/plan-a-trip
22. Analytics Insight, "Airbnb Adds AI Search, Travel-Sharing Features for Easier Planning", 2026-10-01. https://www.analyticsinsight.net/news/airbnb-adds-ai-search-travel-sharing-features-for-easier-planning
23. ContentGrip, "Airbnb bets on AI-native design…", 2026-02-24. https://www.contentgrip.com/airbnb-ai-native-search-support/

### 日本
24. トラベルボイス, NAVITIME Travel AI 提供開始, 2024-03-29. https://www.travelvoice.jp/20240329-155386
25. トラベルボイス, Japan Travel by NAVITIME 生成AIプラン提案, 2024-09-26. https://www.travelvoice.jp/20240926-156387
26. トラベルボイス, NAVITIME Travel AI チャット形式の旅行相談, 2024-11-29. https://www.travelvoice.jp/20241129-156738
27. トラベル Watch, NAVITIME Travel AI チャット機能, 2024-11-29. https://travel.watch.impress.co.jp/docs/news/1643457.html
28. トラベルボイス, NAVITIME Travel 定番スポットを選ぶだけでAIがプラン提案, 2025-02-28. https://www.travelvoice.jp/20250228-157255
29. トラベルボイス, NAVITIME Travel「AI会話インポート」, 2026-09-16. https://www.travelvoice.jp/20260916-160522
30. トラベルボイス, 楽天トラベル「Rakuten AI」に予約機能, 2026-05-01. https://www.travelvoice.jp/20260501-159736
31. JTBパブリッシング, 「るるぶ＋AIチャット」本格始動（報道発表PDF）, 2025-02-07. https://jtbpublishing.co.jp/attachment/082a1918-24c3-4d04-8336-1cd8e1e3fae5/250207_るるぶ＋AIチャットリリース文案.pdf
32. トラベルボイス, じゃらんnet テーマ検索・旅程管理の試験提供, 2024-03-07. https://www.travelvoice.jp/20240307-155247
33. Travel Voice (English), "HIS offers 'AI Avatar' for Japanese travelers to South Korea", 2026-09-01. https://www.travelvoice.jp/english/his-offers-ai-avatar-for-japanese-travelers-to-south-korea-integrating-knowledge-of-275-his-experts
34. トラベルボイス, JR East Travel Concierge 実証開始, 2024-07-30. https://www.travelvoice.jp/20240730-156065
35. DXマガジン, JR EAST Travel Concierge 第2弾, 2025-08-31. https://dxmagazine.jp/news/2535ko10/
36. 訪日ラボ, JR EAST Travel Concierge 第2弾（本文の大半は会員限定）, 2025-08-21. https://honichi.com/news/2025/08/21/jreast/
37. ネットショップ担当者フォーラム, 安中市「観光AIコンシェルジュ」, 2026-02-13. https://netshop.impress.co.jp/n/2026/02/13/15587
38. 東京都「東京ナビゲーションAI」, 2026-04-01 更新. https://www.gotokyo.org/jp/plan/online-tourist-guide/index.html
39. 青森県, オールインクルーシブAI観光コンシェルジュ 企画提案募集, 2026-04-30 更新. https://www.pref.aomori.lg.jp/soshiki/kanko/kanko/ai_kanko_concierge.html
40. トラベルボイス, 嵐山での生成AI観光案内の実証, 2024-10-04. https://www.travelvoice.jp/20241004-156429
41. 観光庁, 観光地・観光産業における生成AI活用の手引書, 2025-05-20 更新. https://www.mlit.go.jp/kankocho/topics12_00010.html （本文 PDF: https://www.mlit.go.jp/kankocho/content/001888850.pdf ）

### 先行研究
42. J. Xie et al., "TravelPlanner: A Benchmark for Real-World Planning with Language Agents", ICML 2024, arXiv:2402.01622, 2024-02-02（v4 2024-10-23）. https://arxiv.org/abs/2402.01622
43. A. Gundawar et al., "Robust Planning with LLM-Modulo Framework: Case Study in Travel Planning", arXiv:2405.20625, 2024-05-31. https://arxiv.org/abs/2405.20625
