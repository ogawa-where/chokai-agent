# 海外の AI 旅行企画サービスの課題調査 — 嗜好の扱いと「反応からの学習」を中心に

- ステータス: 調査報告（Stage 2 の設計検討用）
- 作成日: 2026-10-11（出典の確認日はすべて 2026-10-11）
- 関連: `docs/12_stage2_requirements.md`（5章 改訂1）、`docs/13_travel_service_survey.md`（前回のサービス調査）、`docs/14_travel_planning_research.md`（先行研究）
- 前回（13編）との関係: 13編は「入力の負担を減らす設計パターン」を国内外で調べた。本編は**海外サービスを広げ、各サービスの課題（失敗・不満・批判）を集めること**に絞る。13編と重なるサービス（Google、Mindtrip、Booking.com、Tripadvisor、Expedia Romie、Wanderlog）は、課題の補強に限って書く。

## 0. 調査の方法と限界

- 対象を6つ（大手IT／OTA 2群／専業スタートアップ／出張・終了サービス／嗜好の引き出しと学習）に分け、Web 検索で候補を探し、**ページを WebFetch で開いて本文を確かめた内容だけ**を本文に書いた。開けたが中身が欠けていたページや、検索結果の要約にしか出てこない事柄は 5.2 節「未確認」に分けた。
- 出典の性格を区別した。**[公式]** 企業の発表・宣伝、**[実地]** 記者・評価者が実際に使った結果、**[声]** Trustpilot・App Store などの利用者の投稿、**[事例]** 事故データベースや報道で記録された出来事、**[競合]／[業者]** 利害のある企業が書いた記事、**[学術]** 論文。[公式] は「そう主張している」以上の意味を持たない。
- **調査の網羅性の限界（重要）**:
  - 調査の途中で Web 検索の回数上限（セッション全体で200回）に達した。このため次は**未調査**である: Apple（Apple Intelligence・マップ）、Meta（Meta AI・Ray-Ban）、Perplexity Comet、Viator、Hotels.com、Traveloka、Klook の旅程機能、GetYourGuide の ChatGPT アプリ、Tripnotes、Holiday／Inspirock の現状、Spotnana の AI の詳細。
  - Reddit は WebFetch が拒否され、**本文を確認できたスレッドは0件**。利用者の声は Trustpilot・App Store・AlternativeTo・まとめサイト経由に限られる。Trustpilot は不満を持つ人が書きやすく、評点は代表値ではない。
  - The Verge、NYT、Washington Post、Wired の実地記事は開けなかった。
- 私自身は各サービスを操作していない。
- 学習の有無について: 「反応から学習しない」と書いたものは、**確認したページに学習の記述が無い**という意味である。機能が無いとは限らない。

---

## 1. 要約

### 1.1 共通する課題トップ10

頻度 = 本調査で確認できた事例を持つサービス・出典の数の目安（高: 6以上、中: 3〜5、低: 1〜2）。深刻度 = 旅行者が受ける被害の大きさ（高: 身体の危険・金銭の損失・旅程の破綻／中: 時間の浪費・不満／低: 手間）。

| # | 課題 | 頻度 | 深刻度 | 代表例（出典） |
|---|---|---|---|---|
| 1 | **時間に関わる事実の誤り**（閉業・営業時間外・最終便・終わったイベント・季節営業） | 高 | 高 | ChatGPT 旅程100件の24%が閉業施設、52%が営業時間外の訪問（[F12]）。東京で1年以上前に閉業した旅館を推薦（ChatGPT、[A17]）。弥山で最終ロープウェイの時刻を誤り夫婦が山頂に取り残された（[F3]）。Mindtrip が既に終わった崖飛び込み大会を中心に5,000ドルの旅程を組んだ（[C4]）。Gemini が季節で変わるレストランの営業時間を見落とした（[A6]） |
| 2 | **移動が成り立たない行程**（距離・所要時間の無視、逆戻り、詰め込み） | 高 | 高 | 旅程の25%に逆戻り、朝食のために12マイル迂回（[F12]）。高速道路沿い38分の徒歩を「すぐ近く」、キャンピングカーでミシガン湖を横断する経路（[C2]）。Tripadvisor が Palm Springs のブランチと Oceanside の活動を同じ時間帯に置いた（[B23]）。ハノイからの日帰りに往復1,400km（[F6]）。Mindtrip が動物園と美術館を1日に詰め込み（[C3]）。先行研究でも LLM 単独の成功率 0.6%（[G1]） |
| 3 | **存在しない場所・別の場所・説明の取り違え** | 中 | 高 | ペルーの架空の「Sacred Canyon of Humantay」へ旅行者が向かった（[F1][F2]）。Layla がエッフェル塔を北京に置いた（[F6]）。Wonderplan がステーキハウスを美術館と説明し、モンタナ州の公園をインディアナポリスの近場として出した（[C3]）。iPlan.ai がノースカロライナの代わりにヒューストンを出した（[C20]） |
| 4 | **嗜好の無視・会話の途中で忘れる・修正が効かない** | 高 | 中 | 「娯楽に興味なし」と伝えた高齢者に遊園地を先頭に出し、条件を変えても「全く同じ旅程」（iPlan.ai、[C20]）。「前の指示をよく忘れる」（Layla、[C10]）。「中心部で300ドル未満」を何度直しても「一度も正しくならなかった」（Mindtrip、[C1]）。「人の少ない穴場」に下北沢（ChatGPT、[A17]）。10往復で嗜好に従う割合が10%未満に落ちる（[G13]） |
| 5 | **定番・汎用的すぎる提案**（人気地点への偏り） | 高 | 中 | ChatGPT・DeepSeek・Manus の旅程がどれも Tripadvisor 的な定番（[A17]）。Kayak・Tripadvisor は観光客向けに偏る（[B23]）。Roam Around は「ChatGPT とほぼ同じ」（[C4]）。GPT 系は有名観光地に強く偏る（[G18]）、利用者実験でも人気地点への依存が批判された（[G16]） |
| 6 | **当日の状況を考えない**（祝日・大型イベント・天候・工事） | 中 | 中〜高 | Mindtrip がインディ500の当日にスピードウェイ博物館へ家族を送った（[C3]）。Gemini が悪天候の徒歩と鉄道工事の遅延を見落とした（[A6]）。Mindtrip が旅行日を過去と誤認（[C1]） |
| 7 | **自社在庫・提携先への誘導と、順位の不透明さ** | 高 | 中 | Tripadvisor の旅程は自社の Viator・TheFork にだけリンク（[B19]）。Roam Around のリンクはほぼすべて Viator（[C4]）。Layla は「ホテルを押し付ける」（[C10]）。MakeMyTrip Myra は1件の順位つき結果で予約へ誘導し、自社優遇が「見えにくい形」になると指摘（[B42]）。Operator は直販サイトでエラーが出ると OTA へ逃げた（[A15]）。Expedia の Layla 買収後に中立性が保たれるかは不明（[C9]） |
| 8 | **要約が危険情報を薄める・別の施設の情報が混ざる** | 中 | 高 | Tripadvisor の AI レビュー要約が、食中毒の訴え102件があるホテルを「清潔」と要約し、チャットボットも食中毒は「かなり起こりにくい」と答えた（Which?、[B20][B21][B22]）。Gemini が評価4.7の宿に「血のついたシーツ」「虫」と別施設の情報を混ぜて要約（[A7]） |
| 9 | **AI の窓口で行き詰まり、人や確かな情報源に届かない** | 高 | 中 | Hopper・Priceline・Booking.com・Airbnb・Expedia・Navan の利用者評価で「人間につながらない」「ボットが堂々巡り」（[B29][B41][B46][D2]）。予約まで任せる型は、日付選択・電話番号・CAPTCHA・決済で人に差し戻される（[A5][A14][A15][A18]） |
| 10 | **記憶・個人データへの不信と、課金の不意打ち** | 中 | 中 | ChatGPT の記憶の96%はシステムが一方的に作り、28%が個人データを含む（[G14]）。利用者は覚えられていた内容を知って「期待を裏切られた」と感じた（[G15]）。Romie が扱うデータの使い道は説明されていない（[B1]）。Layla・Wanderlog・iPlan.ai は試用からの年額課金の苦情が多数（[C10][C11][C20]） |

補足（トップ10の外）: 「予約まで AI に任せる」型は旅行者自身も望んでいない。Global Rescue の会員調査（2025年10月、1,600人超）で、承認なしの AI 予約に79%が不安、自動の振替を約60%が望まない（[F9]）。AI の情報を「別の情報源で確かめてから信じる」が約60%、「完全に信じる」は0%（[F10]）。

### 1.2 良い設計パターン（課題の裏返しとして確認できたもの）

| # | パターン | 根拠 |
|---|---|---|
| G1 | **提案の元を自前の確かなデータに限る**（LLM に地名を作らせない） | Trip.com は「確認済みの掲載」と実在の価格・空室で組むと説明（[B33]、[公式]）。Kayak は実在の価格で答え、所要時間の見積もりが最も信用できたと評価（[B23]）。13編の NAVITIME も地点データと照合 |
| G2 | **先に案を出し、反応（批評）で直させる** | 批評型推薦の研究で、案を見せてから「もっと安く」等の批評で絞る方式が有効（[G8][G9]）。旅行者は事前に要望を言えず、案を見て好みが出てくる（[G7]） |
| G3 | **直し方を提案として示し、自由文と併用する** | システムが示す批評（例「歩く距離を減らす」）と利用者の自由な批評の併用が最も確信度・再利用意向が高い（[G9]）。Stippl・Trip Planner AI は「1タップで差し替え」（[C32][C23]、[公式]） |
| G4 | **反応は意味の明確な二択にする** | Netflix は5段階評価を「親指の上下」に替え、評価の件数が200%増えた（[G5]、[公式]） |
| G5 | **選んだ理由を項目ごとに示す** | Google マップの「あなたへのおすすめ度」は数値をタップすると理由の一覧を出す（[G3]）。理由が無いと旅行者は自分で調べ直す（[G7]）、利用者実験の提言も「なぜその地点か」の説明（[G16]） |
| G6 | **嗜好は見える・消せる形で持つ** | Priceline Penny は「Penny が参照するデータを見て管理できる」と説明（[B35]、[公式]）。記憶の不信の研究は可視化と制御を求める（[G15]） |
| G7 | **項目ごとに代わりを添える** | Airial は各項目に代替案を並べる（[C24]、[公式]）。Rakuten AI（13編）も取れないときに似た候補 |
| G8 | **誤りの可能性と確認先を明示し、人・公式に戻れる道を残す** | Kayak は「AI は間違えることがあります」と常時表示（[B27]）。Booking.com の AI 窓口は人へ引き継ぐ（[B10]）。逆に人へ戻れない窓口は最も不満が多い（課題9） |
| G9 | **安全に関わる情報は要約で薄めない** | Tripadvisor は死亡・薬物・暴行の警告があると要約を出さない設定（[B22]）。ただしそれ以外の健康被害は薄めていた（課題8） |
| G10 | **学習はその場の会話の中で行い、長期の記憶は持たない／持つなら見せる** | Airbnb は「計画は1回で終わらない」として直近21日の閲覧を使い、少ないが確かな効果（[G6]）。長期記憶は不信を招く（[G14][G15]） |

### 1.3 「反応から学習するか」についての結論

- **提案への反応（いいね・保存・差し替え）から嗜好を学習すると、仕組みを含めて説明しているサービスは、確認できた範囲に無かった。** Mindtrip は「使うほど好みを学ぶ」と宣伝する（[C17][C19]）が、仕組みと効果を示す第三者の資料は無い。Wanderboat も同様（[C25]）。
- 学習として確認できたのは、**過去の予約・閲覧の履歴**（Priceline [B35]、Airbnb 検索 [G6]、Navan の保存された好み [D4]）と、**会話・他サービスのデータからの推測**（Gemini の Personal Intelligence [A2]、ChatGPT の記憶 [G14]）である。いずれも反復利用者を前提とする。
- 古い例では、Google マップの「おすすめ度」（2018年）が訪れた場所・評価・保存から点数を出し、理由を見せていた（[G3][G4]）。現行の扱いは確認できなかった。

---

## 2. サービス一覧表

凡例: 「—」は確認したページに記載が無いこと（機能が無いとは限らない）。課題欄の番号は 1.1 の課題番号。

### 2.1 大手IT

| サービス | 嗜好の扱い | 反応からの学習 | 見せ方・修正 | 主な課題 |
|---|---|---|---|---|
| Google 検索 AI Mode（Canvas・予約） | 自由文。追加の質問でトレードオフを詰める（[A1]） | — | サイドパネルに日ごとの行程、航空・ホテル・Maps の写真と口コミ。会話で修正、リンクで共有（[A1][A3]） | 月250ドルのプランでも予約は人に差し戻し、「事前に電話を」と逃げ腰（9、[A5]）。計画が Google 内で完結し外部へのクリックが減る懸念（7、[A4]、[業者]） |
| Gemini | 会話＋Gmail・フォト・過去チャット（Personal Intelligence）。「覚えて」と頼める（[A2]） | 反応からの学習は記載なし。他サービスのデータから推測 | 地区ごとにまとめた行程、Google Doc に書き出し（[A2]） | 季節の営業時間・悪天候の徒歩・鉄道工事を見落とし（1・6、[A6]、原文は WSJ で未確認）。口コミ要約に別施設の内容が混入（8、[A7]） |
| Google マップ（Ask Maps・Gemini の店舗回答） | 自由文 | — | 地図・経路 | 英国の店舗の64%で少なくとも1つ誤った事実（郵便番号など。業者の調査、[A8]）。位置の誤りの実地報告は未確認 |
| ChatGPT（素の対話） | 自由文、記憶機能 | 記憶はシステムが一方的に作る（[G14]） | 文章 | 現金のみの店、閉業旅館、穴場に下北沢、定番ばかり（1・4・5、[A17]）。架空の名所・ロープウェイの時刻（1・3、[F1][F3]） |
| ChatGPT agent／Operator | 曖昧な依頼に日程・予算・設備を聞き返す（[A12]） | — | 複数サイトを比べて予約画面へ | 航空券を10分探して予約に届かず（[A13]）。予約に8分、時刻選択を4回やり直し（[A14]）。日付選択を20回失敗、エラー時は OTA へ逃げる（7・9、[A15]、[業者]） |
| ChatGPT アプリ（Expedia・Booking.com 等） | 自由文で呼び出す | — | 候補5件のリンク、地図での絞り込み不可。予約は各社サイトで入力し直し（[A13]） | 接続済みのアプリを「使えない」と答え、押し返すとようやく使う（9、[A16]） |
| Microsoft Copilot（Actions） | 自由文 | 未調査 | 提携サイトで代行 | Action モードで現在地をシカゴと誤認、電話番号と SMS 認証は手入力、「自分でやる方が速い」（9、[A18]） |
| Perplexity（旅行・ホテル予約） | 自由文（Travel 回答モード） | — | Selfbook で予約、Tripadvisor の口コミ（[A19][A20]） | 「初期段階で不具合が多い」、複雑な条件に弱い（[A19]、有料記事のため詳細未確認） |
| Amazon Alexa+（Expedia 連携） | 音声。「好みを分析」と説明（[A21]、[公式]） | 保存方法の説明なし | 会話で比較・予約・変更 | 実地評価なし |
| Apple／Meta | 未調査 | 未調査 | 未調査 | 未調査 |

### 2.2 OTA・旅行会社

| サービス | 嗜好の扱い | 反応からの学習 | 見せ方・修正 | 主な課題 |
|---|---|---|---|---|
| Expedia（Romie・Trip Matching・アプリ内チャット） | グループチャットの会話から拾う。Instagram のリールを送ると旅程化（[B1][B4]） | 「早めのチェックイン等を覚える」と主張（[B1]、[公式]） | チャット→下書きの旅行に自動保存（[B3]）。DM で旅程と予約リンク（[B4]） | 「ChatGPT を差し込んだだけ」で条件に沿った推薦なし（[B3]、2023年の実地）。検索画面に引き継ぐと条件が消える（[B8]、[競合]）。Romie が扱うデータの使い道が不明（10、[B1]）。Romie の現状は不明 |
| Booking.com（AI Trip Planner・Smart Filter 等） | 自由文を絞り込み条件に変換（[B9]） | 宿側の自動返信は「過去のやり取りから学ぶ」。旅行者側は記載なし（[B10]） | 候補一覧。Trip Planner は「旅の相棒」へ組み込みつつある（[B10]） | 「計画はできるのに予約はできない」（[B8]、[競合]）。「人と話せない」「チャットボットは役立たず」（9、[B29]） |
| Airbnb | 同行者と場所に合わせて体験・サービスを提案（[B16]） | 検索は直近の閲覧履歴で個人化（[G6]） | 予約後に旅程タブ（自社予約のみ） | 旅行計画の AI は「幻覚率が高いと困る」として後回し（CEO、[B14][B15]）。窓口のボットで人に届かない（9、[B29]）。提案は自社在庫のみ（7、[B16]） |
| Tripadvisor（AI 旅程・Ollie・AI 要約） | 行き先・日付・同行者・活動の4項目（2023年、[B18]） | — | 日ごとの行程1つ、保存・編集・共有 | 要約とチャットが食中毒・セクハラの訴えを薄めた（8、[B20]〜[B22]）。旅程の移動を無視、観光客向けに偏る（2・5、[B23]）。リンクは自社の Viator・TheFork のみ（7、[B19]） |
| Kayak（AI Mode→Ask AI） | 自由文、予算からの行き先探し（[B25][B26]） | 記載なし | 実在の価格・予約可。「AI は間違えることがあります」と表示（[B27]） | 所要時間は最も信用できたが活動は汎用的（5、[B23]）。仏メディアの否定的評価は未確認 |
| Trip.com（TripGenie・Trip.Planner） | 行き先・日数・旅のスタイルの3問、または画像1枚（[B32][B33]） | 不明 | 予約リンクつき行程、地図上で経路編集・差し替え、人の担当者に仕上げを依頼可（[B32]） | 独立した実地評価が見つからない。提案は自社の予約可能な在庫に限る設計（7、[B30][B33]、[公式]） |
| Priceline（Penny、2026年に Claude で再構築） | 自由文＋過去の予約。今回の目的と普段の好みを分ける（[B35][B36]） | **過去の予約を使うと明示**。参照データを利用者が確認・管理できる（[B35]、[公式]） | 「Penny's Pick」として1件を推す、会話に連動する地図（[B35]） | 自社の在庫と決済に閉じた「囲い込み」（7、[B36]、[業者]）。電話窓口が全自動で人に届かない（9、[B46]） |
| Hopper（HTS Assist） | — | — | 音声・チャットで払い戻し・振替まで自動 | 人への引き継ぎ経路が無い（[B40]）。「ヘルプチャットは何も解決せず連絡先も出さない」（9、[B41]）。窓口がアップセル（追加販売）の場を兼ねる（7、[B40]） |
| MakeMyTrip（Myra） | 音声・文字。月・予算・避けたい交通手段（[B43]） | 「実際のやり取りでモデルを改善」（[B43]、[公式]） | 1つの会話で価格・行程・予約 | 1件の順位つき結果で予約へ誘導、順位が不透明、自社優遇の懸念（7、[B42]）。音声データの同意が不明（10、[B44]） |
| Agoda | 部屋選びで朝食・チェックイン時刻などを会話で（[B34]） | — | 「ベストピック」を強調 | 選ぶ基準（価格か利幅か）が非公開。旅程機能は未提供 |
| Skyscanner（Savvy Search・ChatGPT アプリ） | 自由文で「10月の安い欧州都市」 | — | 行き先候補を最大3件、航空券検索へ（[B47][B48]） | 実地評価なし |
| Klook／GetYourGuide／Viator／Traveloka／Hotels.com | 未調査（検索上限） | — | — | Klook・Trip.com の Trustpilot・App Store の1ページ目に AI への言及なし（[B49]） |

### 2.3 専業スタートアップ

| サービス | 嗜好の扱い | 反応からの学習 | 見せ方・修正 | 主な課題 |
|---|---|---|---|---|
| Mindtrip | 自由文が主、旅のスタイルの初期質問、SNS・記事からの取り込み（[C17][C30]） | 「使うほど良くなる」と宣伝（[C17][C19]、[公式]）。仕組みの説明なし | 会話＋地図＋カード、リスト・カレンダー表示、共同編集（[C16]） | 終わったイベントを中心に旅程（1、[C4]）。祝日・イベント無視、詰め込み（2・6、[C3]）。旅行日を過去と誤認、「中心部で300ドル未満」を直せず（4、[C1]）。会話を無期限保存し提携先に匿名化した会話履歴を渡しうる（10、[C18]） |
| Layla（Roam Around を吸収、2026-07 Expedia が買収） | 会話のみ、短い紹介動画（[C9]） | — | 日ごとの下書き、実在の価格。ドラッグ操作・共同編集なし（[C9]） | エッフェル塔を北京に（3、[F6]）。ない設備を「ある」と言う（[C4]）。鉄道旅で空港へ誘導、100マイル先のホテル（2、[C10]）。指示を忘れる、90分使っても使える旅程にならない（4、[C10]）。試用からの年額課金・解約できない（10、[C10]） |
| Roam Around（終了、Layla へ統合） | 自由文 | — | 旅程 | 「ChatGPT とほぼ同じ」、リンクはほぼ Viator（5・7、[C4]） |
| Wanderlog | 手作業が主、AI は補助（「1日を自動で埋める」は未確認） | — | 地図つき行程表、経路最適化は有料（[C12]） | Web の自動生成ページで「入場無料」の誤り、別の町の会場（3、[C11]）。「無料と言うが年39.99ドル」（10、[C11]）。項目が増えると重くなる（[C12] が Reddit を引用） |
| iPlan.ai | 決まった行き先一覧から選ぶ＋日付（[C20]） | — | 自動の時間枠つき行程 | 嗜好を無視、条件を変えても同じ旅程（4、[C20]）。自動で入れた5時間の枠と重なり活動を追加できない、提案を削除できない（[C20]）。空港到着が行程に無い（[C5]） |
| Wonderplan | 日付・同行者・活動の種類のフォーム。自由文での修正不可（[C3]） | — | 並べ替え・追加・削除、PDF | 5製品中最下位。店を美術館と説明、他州の公園（3、[C3]）。説明で幻覚（[C5]） |
| Trip Planner AI | スタイル・予算・時間（[C23]、[公式]） | — | 時刻・経路・予算を1画面、「1クリックで差し替え」 | 独立した評価なし。予約は提携先（Skyscanner・Booking.com・GetYourGuide） |
| Vacay | 自由文 | — | — | ラゴスで「結果なし」、無料版は広告（[C5]）。2026-10-11 時点で公式ドメインが売りに出ている（[C29]、終了の発表は未確認） |
| GuideGeek（Matador） | WhatsApp・Instagram・Messenger 上の会話 | — | 文章 | 実地の批判は見つからず。収益は観光局向けの専用版（70超の観光局）で、契約した地域が有利になりうる（7、[C27]） |
| Airial | 食事制限で飲食店を絞る、案を見てから嗜好を直せる（[C24]、[公式]） | — | 段階→日ごとの行程→乗り換え・待ち時間つきの地図、各項目に代替案 | 独立した評価なし |
| Wanderboat | 「使い方から好みを学ぶ」と主張（[C25]、[公式]） | 仕組み不明 | 会話、コミュニティ | 「酒に偏る」「大都市以外は反応しない」「広告なしと言うのに飲食の広告」（5・7、[C26]、利用者1人） |
| Stippl | 行き先・日付・予算・食事＋旅のスタイル4択（[C32]、[公式]） | — | 1タップで日を編集、何でも差し替え | 独立した評価なし |
| Roameo | グループでスワイプ（右で賛成）（[C33]） | スワイプの一致から行程 | 経路最適化した行程 | 公開から約7か月で評価0件。効果の根拠なし |

### 2.4 出張向け

| サービス | 嗜好の扱い | 反応からの学習 | 主な課題 |
|---|---|---|---|
| Navan（Ava・Navan Edge） | 部屋の条件・ホテルチェーン・座席を保存し自動適用、会員番号を考慮（[D4]） | 保存された好み。個人の予約履歴を使うかは記載なし | Trustpilot 3.2。大人4人を1人で予約し約1,600ユーロの追加負担、会員番号が保存されない、問題が起きると窓口が機能しない（9、[D2]）。AI 窓口は変更・取消のような複雑な件を解決できない（[D5]） |
| Perk／SAP Concur／Amex GBT（Egencia）／Ramp／Brex | 社内規程を読んで予約に適用、座席・会員ランクを記憶（[D6]〜[D11]、すべて [公式]） | 「個人の好みを知っている」と主張 | 独立した評価は未確認。Brex は「検索結果に影響させるためにお金を受け取らない」と中立を主張（[D11]） |

---

## 3. 課題の詳細

### 3.1 事実の誤り — 時間に関わるもの（課題1）

- **[実地・調査] SEO Travel による ChatGPT-3.5 の旅程100件（2024-05）**: 90%に少なくとも1つ誤り。24%に閉業施設（ベルリンのペルガモン博物館＝2026年まで閉館、Café Einstein）。52%で営業時間外の訪問。毎晩ホテルを替えさせる例も（[F12]）。
- **[実地] Bloomberg Opinion（Thorbecke、2025-08）**: 台湾で「カードが使える牛肉麺店」を頼むと現金のみの店。東京で1年以上前に閉業した旅館を推薦（[A17]）。
- **[事例] 弥山（広島）**: ChatGPT が最終ロープウェイの時刻を誤り、山頂に着いたときには運行が終わっていて夫婦が取り残された（AI Incident Database に登録、[F3]。報道は「とされる」という表現で、人物名と時刻の詳細は本調査で裏を取れなかった）。
- **[実地] CX Foundation（2025-10-07）**: Mindtrip がポリニャーノ・ア・マーレの崖飛び込み大会を軸に3週間・5,000ドルの旅程を組んだが、大会は既に終わっていた。指摘すると誤りを認めた（[C4]）。
- **[実地・二次要約] WSJ の旅行記者による Gemini の試験（2026-03）**: 季節で変わるレストランの営業時間、悪天候時の徒歩、鉄道工事の遅延の3つを見落とした（[A6]。WSJ 原文は未確認）。
- **[実地] TVREV（2025-09）**: ChatGPT・Gemini・Claude・Grok を3週間の旅で使い、「存在しないレストラン」「閉まっている美術館」に当たった（[C28]）。
- **[調査] Greetwell（2026-09、AI 利用者485人）**: 16%が存在しない場所に送られ、55%が少なくとも1回は外れの推薦を受けた。最も多い失敗は価格・営業時間・詳細の誤り（27%）、予約不可・売り切れ（21%）、嗜好とずれた提案（17%）（[F13]）。
- **[調査] Afar（2025-12-23）「AI の4つのよくある誤り」**: 地理、古い情報（2024年6月に閉店したパリの店を推薦）、雰囲気の取り違え、混雑地への誘導（[C2]）。

### 3.2 移動が成り立たない行程（課題2）

- 逆戻り25%、ドバイで朝食のために12マイル迂回（[F12]）。
- Perplexity が高速道路沿いの38分の徒歩を「とても近い」、ChatGPT がキャンピングカーでミシガン湖を横断（[C2]）。
- Tripadvisor が Palm Springs のブランチと Oceanside の活動を移動を考えずに同じ枠へ（[B23]）。対照的に Kayak は「信じられる運転時間」とラッシュ時の注意を出した（同）。
- Notion AI の旅程でハノイ発バーナーヒルズ日帰り＝往復1,400km（[F6]）。
- Layla が鉄道旅なのに空港へ誘導、車旅で100マイル先のホテル（[C10]）。
- Mindtrip が動物園と美術館（Newfields）を1日に詰め込み（[C3]）。
- 学術: 利用者実験（N=30、60旅程）で時間の一貫性の評価が最も低く（5点中3.65〜3.78）、時間を使い切らない計画も出た（[G16]）。

### 3.3 存在しない・別の場所（課題3）

- **ペルー「Sacred Canyon of Humantay」**: 存在しない名所を探して旅行者2人が約160ドルを払い、標高約4,000mへ向かいかけた。地元ガイドが「この種の誤情報はペルーでは危険」と証言（[F1][F2][F14]）。出典は当のガイド1人で、異論もある（OECD.AI は身体的・経済的被害の事例として登録）。
- Layla がエッフェル塔を北京に、ChatGPT がリスボンの架空の「Palácio do Mago」（[F6]）。
- Wonderplan: ステーキハウス St. Elmo を美術館と説明、モンタナ州の公園をインディアナポリスの近場のハイキングとして提示、美術館のリンクが汎用ページ（[C3]）。
- 参考（旅程AIではない）: マレーシアで、AI 生成の偽ニュース動画が存在しないロープウェイ「Kuak Skyride」を宣伝し、高齢の夫婦が約300km移動した（[F4][F5]）。

### 3.4 嗜好の無視・忘却・修正が効かない（課題4）

- iPlan.ai（App Store の声）: 「娯楽に興味なし」と伝えた高齢者に遊園地が先頭。「選択を変えても全く同じ旅程」「99%同じ」（[C20]）。
- Layla（Trustpilot、2026-09-11）: 「前の指示をよく忘れる」。よく作った Perplexity への指示の方が良い（[C10]）。
- Mindtrip（Afar）: 「中心部で300ドル未満のホテル」を何度直しても「一度も正しくならなかった」（[C1]）。
- ChatGPT（Bloomberg）: 「人の少ない穴場」に下北沢（[A17]）。
- 学術: PrefEval（ICLR 2025、10モデル）で、嗜好を述べてから10往復（約3,000トークン）で嗜好に従う割合が10%未満。指示の工夫や検索でも解消しなかった（[G13]）。
- 学術: 旅行者は「自然」を選んだのに海辺ばかり出た（「海辺を自然に数えたのかも」）。分類の名前の解釈がずれる（[G7]）。

### 3.5 定番・汎用的すぎる（課題5）

- ChatGPT・DeepSeek・Manus の旅程は Tripadvisor にあるような定番ばかり（[A17]）。
- Kayak は「冒険より便利さ寄り」、Tripadvisor は観光客向けで間合いが悪い（[B23]）。
- Roam Around は「ChatGPT と大差ない」（[C4]）。Wonderplan は「偏った、汎用的な日」（[C3]）。Wanderboat は「大都市以外では反応しない」（[C26]）。
- 学術: GPT 系はチェコの地域で有名地に強く偏り、知られていない場所をほとんど出さない（[G18]）。地域性の点数を足すと新規性・網羅性が上がった（[G19]）。反対の証拠として、Google 検索ではフィルターバブル効果は見られず、検索する場所の違いの方が大きかった（[G20]）。

### 3.6 当日の状況を見ない（課題6）

- Mindtrip がメモリアルデーの週末（インディ500の当日）にスピードウェイ博物館を勧め、航空・車の情報も無かった（[C3]）。
- Gemini の悪天候・鉄道工事の見落とし（[A6]）。
- 13編で見たとおり、天気予報を行程に組み込むサービスは確認できず、本調査でも見つからなかった。

### 3.7 予約誘導・囲い込み（課題7）と収益モデルの影響

| 収益の形 | 提案への影響として確認できたこと |
|---|---|
| **自社在庫の手数料（OTA）** | 提案が予約できる自社在庫に限られる。Tripadvisor の旅程は Viator・TheFork（自社）へ、ホテルは広告枠なので除外（[B19]）。Airbnb は自社の体験・サービスだけを提案（[B16]）。Trip.com・Priceline・Myra も自社の在庫・決済で閉じる（[B33][B36][B42]） |
| **「1件だけ推す」形式** | Penny's Pick、Agoda の「ベストピック」、Myra の1件の順位つき結果。比較の手間は減るが、順位の基準が見えない（[B35][B34][B42]） |
| **提携先へのアフィリエイト** | Roam Around のリンクはほぼすべて Viator（[C4]）。Trip Planner AI は Skyscanner・Booking.com・GetYourGuide（[C23]）。Mindtrip は Priceline・Viator・Sabre 経由、取り分は非公開（[C16]） |
| **買収による所有者の変化** | Layla は 2026-07 に Expedia が買収。推薦が中立のままか、Expedia の在庫に寄るかは不明（[C7][C8][C9]） |
| **観光局からの収入** | GuideGeek は観光局向けの専用版で稼ぐ。契約した地域が有利になりうる（[C27]）。本プロジェクトに最も近い形であり、注意が要る |
| **窓口をアップセルの場に** | Hopper の AI 窓口は追加販売の成約率15%を売りにする（[B40]） |
| **広告** | Vacay の無料版は広告（[C5]）。Wanderboat は「広告なし」と表示しながら飲食の広告（[C26]） |
| **中立の主張** | Brex「検索結果に影響させるためにお金を受け取らない」（[D11]）。Lola は「出張者は自分に合わない有料の宣伝に苛立つ」として個人に合わせた順位を掲げた（[E6]）。いずれも主張で、検証はない |
| **予約の代行（エージェント）** | Operator は直販サイトでエラーが出ると OTA へ流れた（[A15]、ホテル向け業者の記事）。大手 OTA が読みやすい形を持つため優遇され、独立系の宿が見落とされるとの論評（[A12]） |

なお、**推薦が手数料の高い順に偏っていることを測った独立の研究は見つからなかった**（[B24] も「スポンサーの選択肢が優先されているかは流暢な回答からは分からない」と書くにとどまる）。

### 3.8 要約が危険情報を薄める（課題8）

- **Which?（2026-07-02）による Tripadvisor の AI 要約**（[B20][B21][B22]）:
  - カーボベルデの Riu Palace Santa Maria: 2026年3月の口コミに食中毒の訴え102件、1〜2点の口コミ32件中14件が重い体調不良、412人以上の集団訴訟。それでも要約は「清潔そのもの」。AI チャットボット（Ollie）は食中毒の危険を「かなり起こりにくい」と答えた。
  - カンクンの Garza Blanca は体調不良の訴えがあるのに「申し分ない清潔さ」。ドミニカの Occidental Caribe は下水の臭い・カビ・断水の口コミに対し「豊富な設備」。アンタルヤの Kaia Coracesium は従業員によるセクハラの口コミがあるのに「親切な接客、少数が不備を指摘」。
  - 同じ質問に Google の AI 概要は体調不良の危険を警告した。
  - Tripadvisor は反論: 要約は過去12か月の口コミを月1回まとめ、評価の高低で重みを変えない。死亡・薬物・暴行の警告があれば要約を出さない。
  - → **「多数派の印象」を要約すると、少数だが重大な安全情報が消える**。評点を平均する設計の副作用。
- Gemini が米ワシントン州の評価4.7の宿について「血のついたシーツ」「虫」「失礼な経営者」と要約。近隣・類似名の施設や2007年の古い口コミの混入と、経営者は推測している（[A7]）。

### 3.9 AI 窓口の行き詰まりと予約代行の失敗（課題9）

- Trustpilot の声（2025〜2026年）: Hopper「ヘルプチャットは何も解決せず、別の連絡先も出さない」「ライブのはずが約2時間待ち」（[B41]）。Priceline「電話窓口がすべて AI で、人の担当者に届かない」（[B46]）。Booking.com「人と話せない、最高に役立たずの AI アシスタント」（[B29]）。Airbnb「オンラインのチャットはボットで役に立たない」（[B29]）。
- Hopper の HTS Assist は人への引き継ぎ経路を設けていない（[B40]）。Airbnb の CEO は「幻覚率が高いと困る」として旅行計画より先に窓口へ AI を入れた（[B14][B15]）。
- 予約代行の実地: AI Mode（[A5]）、ChatGPT agent（[A13][A14]）、Operator（[A15]）、Copilot（[A18]）のいずれも、日付選択・電話番号・SMS 認証・CAPTCHA・決済で人に差し戻すか失敗した。人がやる方が速いという評価が多い。

### 3.10 記憶・個人データ・課金（課題10）

- ChatGPT の記憶（80人・2,050件）: 96%がシステムによる一方的な作成、28%に個人データ、52%に心理的な推測（[G14]）。20人への聞き取りで、多くが覚えられていた内容を知って「期待を裏切られた」と感じ、可視化と制御を求めた（[G15]）。
- Mindtrip のプライバシーポリシー（2026-09-16 更新）: 会話と音声の書き起こしをアカウントがある限り保存。埋め込み先の提携先に匿名化した会話履歴を渡しうる。広告識別子を収集し Do Not Track に応じない（[C18]）。
- Romie は支払い情報にアクセスできるが、データの使い道・学習への利用の説明がない（[B1]）。Myra は音声データ収集の同意が不明（[B44]）。Wanderlog で「名前と写真が同意なく Web に載った」（[C11]、1件の申し立て）。
- 課金: Layla（試用3日→年額49ドル、確認なしの課金、解約方法が無い、返金は最初半額）、Wanderlog（「無料と言うが年39.99ドル」）、iPlan.ai（「使う前に5ドル」）（[C10][C11][C20]）。

### 3.11 終了・撤退したサービスと理由

| サービス | 終了・変化 | 理由（確認できたもの） |
|---|---|---|
| Google Trips | 2019-08-05 にアプリ終了 | 理由は公表されていない。機能はマップと google.com/travel へ統合（[A9][A10][A11]） |
| Hipmunk | 2020-01-23、SAP Concur が終了 | 出張・経費の統合に注力（SAP の説明を AFAR が要約、[E2]）。創業者の買い戻しの申し出も断られ、理由は「不明」（[E1]） |
| Lola | 2015 個人向けコンシェルジュ→2017 出張向け→2020 経費管理→2021 Capital One へ売却 | 初年度利用者の約80%が出張者で、出張者の方が定着した。AI＋15人の人の担当者（[E4][E6]）。コロナで売上がゼロ（[E3]）。Amex GBT が5年契約を3年で打ち切り（[E5]） |
| Mezi | 2016 買い物→旅行に転換、2018 Amex が買収 | 旅行の依頼が買い物の3倍の速さで伸びた。AI が候補を出し人が予約を仕上げる（[E7][E8]） |
| Yahoo Radar | 2016-12、開始から約6か月で終了 | Yahoo Mail から旅行を拾う仕組み。理由は「製品群の見直し」のみ（[E9]） |
| Facebook M | 2018-01 終了 | 人の担当者が作業の多くを担い、規模を広げられなかった（[E10]） |
| Utrip | 2019-05 終了 | 小口の法人顧客約80社では高価な推薦エンジンを支えられず、買収が直前に破談（[E11]）。特許問題・営業より技術に投資したとの二次情報（[E12]） |
| Roam Around | 2024-02 Layla が買収し、ブランドを段階的に廃止 | 失敗ではなく吸収（[C6][C34]） |
| Pana | 2020-04 に18人解雇 | コロナの影響（[E13][E14]）。その後の買収・終了は未確認 |
| Humane AI Pin | 2025-02-28 終了 | 低評価・返品・発火の警告・身売りの失敗（[E15]）。旅行予約のデモについては未確認 |
| Vacay | 2026-10-11 時点で公式ドメインが売り物 | 終了の発表は未確認（[C29]） |
| ChatGPT プラグイン（Expedia・Kayak） | GPTs→アプリに置き換え | 終了の日付・理由は OpenAI のページが開けず未確認 |
| Kayak.ai | 2025-10 に本体へ統合、2026-04 に「Ask AI」へ改名 | 別サイトから本体の機能へ（[B26][B27]） |
| Booking.com AI Trip Planner | 「旅の相棒」へ組み込みつつある | 単体の計画機能から本体への統合（[B10]） |

**共通点（本調査の解釈）**: (1) 人の担当者に頼る AI アシスタントは採算が合わない（Facebook M、Mezi、Lola）。(2) 単体の旅行計画アプリは本体に吸収される（Google Trips→マップ、Kayak.ai→本体、Booking.com Trip Planner→相棒、Roam Around→Layla→Expedia）。**「計画だけ」の単体アプリは、予約収益か本体の集客に結びつかないと残っていない。** 本プロジェクトは収益を目的としないので、この圧力からは自由である。

---

## 4. 本プロジェクトへの示唆

前提（12編 5章）: 体験76件・1地域・1日。訪問日だけ聞いてすぐ1案、午前・昼・午後の3枠、同じ地域でまとめ移動時間は含まない、直し方は「もっと楽に」「雨の日版」「車なしで」。判定と組み立てはコード（`plan_day`）、LLM は引数の抽出・前提の復唱・説明。

### 4.1 避けるべき失敗

| 失敗（課題番号） | 本プロジェクトでの扱い |
|---|---|
| 閉業・時間外・終わったイベント（1） | 提案は76件のデータからだけ選び、LLM に地名を作らせない（すでに方針どおり）。開催期間・予約締切・入山締切は訪問日でコード判定。**データの確認日を説明に出す**（例「2026年○月時点の情報」）。行事・祝日の混雑はデータが無いので扱わず、「当日の行事・混雑は確認先へ」と添える |
| 移動が成り立たない（2） | 同じ地域でまとめ、移動時間は含まないと明記（12編どおり）。**1日に入れる体験の数の上限をコードで持つ**（詰め込みの失敗 [C3]） |
| 存在しない場所（3） | LLM の応答に出た体験名が `plan_day` の返り値に含まれるかをコードで照合する（評価にも入れる） |
| 嗜好の無視・忘却（4） | **嗜好は会話の履歴でなく、構造化した状態としてコードが持ち、毎ターン `plan_day` に渡す**（PrefEval [G13]: 10往復で10%未満）。修正のたびに、先に聞いた嗜好が残っているかをコードで確認する（14編の Flex-TravelPlanner と同じ） |
| 汎用的すぎる（5） | LLM の人気偏り（[G18]）は、選定をコードが行うことで避けられる。そのうえで、同点なら知られていない体験を1つ混ぜる程度の多様性を入れる（任意） |
| 安全情報を薄める（8） | **クマ・警報・噴火警戒・入山締切などの注意は、要約・言い換えの対象にしない。** コードが決めた定型文をそのまま出す。LLM の説明文で「大丈夫」「起こりにくい」と言わせない（Tripadvisor の失敗 [B20]） |
| 予約誘導・囲い込み（7） | 予約を勧めない。特定の事業者を優先する順位を入れない。提案の順位の理由を出す。観光局系の案内として、**掲載の有無や順位に契約・広告が関わらないこと**を明記できるようにしておく（GuideGeek 型への疑念 [C27]） |
| AI で行き詰まる（9） | 体験ごとに公式の問い合わせ先・確認先を必ず添える。分からないことは「分からない」と言って確認先へ |
| 記憶・個人データ（10） | **会話をまたぐ嗜好の記憶は持たない。** 1回きりの来訪者が主で、長期記憶は不信を招く（[G14][G15]）。課金・アカウントも無いので課金の不満は起きない |
| 長い質問票・単一のペルソナ（4・関連） | 初めに質問票を出さない。旅行者は事前に要望を言えない（[G7]）、質問が増えるほど離脱（[G23]）、1人が平均3.9のペルソナを選ぶ（[G17] が引く Gretzel） |
| 予約代行・自動の振替 | 範囲外のまま（旅行者も79%が承認なしの予約に不安 [F9]） |

### 4.2 取り入れるべき設計 — 嗜好の扱い

1. **入口は12編どおり（自由文＋訪問日だけ聞く）**。嗜好は文中から拾い、拾えなかった項目は既定値で組む。
2. **前提と嗜好を毎回1行で見せる**（12編の「前提を1行で」を拡張）。例: 「車・大人・体力ふつう・**自然中心**として組みました」。嗜好も「見える・直せる」状態にする（G6）。
3. **曖昧な嗜好語は具体例で解釈を示す**（[G7] の「自然→海辺」の失敗）。例: 「自然」→「湿原の散策・滝・高山植物のどれを中心にしますか」とは**聞かず**、まず1案を出し、説明で「『自然』を湿原と滝の散策として組みました」と解釈を明示する。違えば一言で直せる。
4. **各体験に「なぜ選んだか」を1句添える**（G5）。どの嗜好・条件に対応するかを、コードが返す理由（判定結果・合致した属性）から作る。LLM の作文に任せない。
5. **嗜好の項目は、データの属性で判定できるものに限る**。データに無い軸（「おしゃれ」「映える」など）は、受け取ったことを認めたうえで「この点は判断材料がありません」と書く。分類の不一致（嗜好の無視）を作らないため。

### 4.3 取り入れるべき設計 — 反応からの学習（最小構成）

既存サービスで「反応から学習する」ことの効果を示した資料は無く（1.3節）、作り込むと機能が増える。**学習は「その会話の中だけ」「属性の付け替えとして」行う**のが、利用者体験と簡潔さの両方に合う。

| 反応 | 処理（コード） | 利用者への見せ方 |
|---|---|---|
| 直しチップ「もっと楽に」「雨の日版」「車なしで」 | 嗜好の状態の該当項目を1段変え、最初から組み直す（12編どおり） | 「体力を『ゆっくり』に変えて組み直しました」と**何を変えたか**を1行で |
| 「○○はいらない」「○○を別のに」（差し替え） | **その体験を除外リストに入れるだけ**。属性の一般化（「山はいらない」と推測）はしない | 代わりの体験と、その理由 |
| 同じ方向の差し替えが2回続いた（例: 屋外の長い体験を2回外した） | 一般化の**候補**として「歩く時間の長い体験を控えますか？」と1回だけ確かめる。了承されたら嗜好の状態に反映 | 確認の一文。勝手に学習しない |
| 自由文の新しい条件（「子どもは小学生」） | 嗜好の状態に追加し、規則で判定し直す | 前提の1行に追加して示す |

理由:
- **1回の反応を一般化しない**: 嗜好は計画中に変わり（[G7]）、1回の差し替えの理由は多様。過学習の直接の証拠は無いが、推測で外すと「嗜好の無視」（課題4）と同じ不満になる。2回目で確かめるのは、批評型推薦の「システムが批評を提案する」形（[G9]）に当たる。
- **確かめる問いは1つだけ、必要なときだけ**（[G11][G12]: 良い質問1つの効果は大きいが、簡単な場面では聞かない）。
- **意味の明確な二択**（[G5]）: いいね／保存ボタンを新たに作るより、「差し替え」と「直しチップ」の2種類に意味を絞る。いいね・保存は**採用しない**（意味が曖昧で、1日・1案では使い道が少ない）。
- **会話をまたいで覚えない**（4.1）。同じ会話の中では、ページを再読み込みしない限り嗜好の状態を保つ。
- **学習した内容は常に前提の1行に表示**し、「元に戻す」は一言（「最初の条件で」）でできるようにする。

### 4.4 採用しないもの（機能を増やしすぎないために）

| 機能 | 判断 | 理由 |
|---|---|---|
| 初回の嗜好クイズ・旅のスタイル選択 | 採用しない | [G7][G17][G23]。Mindtrip の質問は効果の証拠なし |
| スワイプ型の選択 | 採用しない | 効果の証拠なし（Roameo は評価0件 [C33]）。76件なら直し方で足りる |
| いいね・保存・星評価 | 採用しない | 4.3 のとおり |
| 長期記憶・アカウント | 採用しない | 1回きりの来訪者、不信（[G14][G15]） |
| 複数案の並列表示 | 採用しない（13編どおり1案） | 批評型推薦では複数案が初回の決定精度を上げる（[G8]）が、読む負担と画面の改修が増える。代わりに「入れなかった体験」と直し方で選択肢を見せる |
| 予約・決済・振替 | 範囲外 | 実地でほぼ全滅（3.9）、旅行者も望まない（[F9]） |
| 口コミの要約 | 採用しない | 口コミのデータを持たない。持つとしても安全情報が消える（3.8） |

### 4.5 評価への追加（12編 S8・14編 4章に足すもの）

- **嗜好の保持**: 嗜好を述べてから3〜5回修正したあとも、最初の嗜好（例: 車なし、子ども連れ）が守られているか（PrefEval [G13]・Flex-TravelPlanner の観点）。
- **差し替えの局所性**: 1件を差し替えたとき、他の体験と嗜好の状態が変わっていないか。
- **一般化の確認**: 同じ方向の差し替え2回で確認の問いが出るか、1回では出ないか。
- **安全の定型文が言い換えられていないか**（警報・クマ・入山締切）。
- **体験名の照合**: 応答中の体験名がすべて `plan_day` の返り値に含まれるか（存在しない場所の検出）。

---

## 5. 参考文献

確認日はすべて 2026-10-11。[公式]=企業の発表・宣伝、[実地]=実際に使った評価、[声]=利用者の投稿、[事例]、[競合]／[業者]=利害のある企業、[学術]。日付が無いものは「日付なし」。

### 5.1 確認できたもの

**A. 大手IT**
- [A1] Google, "New ways to plan travel with AI in Search"（AI Mode Canvas）, 2025-11-17. https://blog.google/products/search/agentic-plans-booking-travel-canvas-ai-mode/ [公式]
- [A2] Google, "How Gemini plans custom trips with detailed itineraries", 2026-08-06. https://blog.google/products-and-platforms/products/gemini/how-gemini-plans-trips/ [公式]
- [A3] Droid Life, AI Mode reservations / link sharing, 2025-08-22. https://www.droid-life.com/2025/08/22/ai-mode-reservations-link-sharing/
- [A4] Engine, "Google's Travel AI Upgrade Reviewed", 2025-12-19（2026-10-06 更新）. https://engine.com/blog/inside-googles-travel-ai-upgrade-ai-mode-canvas-conversational-flight-deals-and-review-summaries-in-maps [業者]
- [A5] SE Ranking, "Agentic AI Mode is just a $250 restaurant finder—for now", 2025-09-11. https://seranking.com/blog/agentic-ai-mode-test/ [実地]
- [A6] Let's Data Science, "Travel Writer Tests Gemini Travel Itinerary"（WSJ 記事の二次要約）, 2026-03-28. https://letsdatascience.com/news/travel-writer-tests-gemini-travel-itinerary-3be9b23e [実地・二次]
- [A7] Google AI Developers Forum, "Gemini repeatedly making mistakes with review of our Inn", 2025-10-29. https://discuss.ai.google.dev/t/gemini-repeatedly-making-mistakes-with-review-of-our-inn/108477 [声]
- [A8] Relevant Audience, "AI answers: business locations often wrong", 2026-07-22. https://www.relevantaudience.com/seo/ai-answers-business-locations-often-wrong/ [業者]
- [A9] AlternativeTo, "Google's travel planning app Trips is shutting down on August 5th, 2019", 2019-06-05. https://alternativeto.net/news/2019/6/google-s-travel-planning-app-trips-is-shutting-down-on-august-5th-2019
- [A10] Silicon UK, "Google Announces Closure Of Popular Trips App", 2019-06-05. https://www.silicon.co.uk/mobility/mobile-apps/google-closure-trips-app-260403
- [A11] TechCrunch, "Google is shutting down its Trips app", 2019-08-05. https://techcrunch.com/?p=1864838
- [A12] Jetsetter Guide, "Autonomous ChatGPT agent books Rome hotel in minutes", 2025-07-25. https://jetsetterguide.com/news/autonomous-chatgpt-agent-books-rome-hotel-minutes [実地・二次]
- [A13] MBI Deep Dives, "First impression of ChatGPT Agent, and apps on ChatGPT", 2025-10-09. https://www.mbi-deepdives.com/first-impression-of-chatgpt-agent-and-apps-on-chatgpt/ [実地]
- [A14] SE Ranking, "ChatGPT Agent isn't magic", 2025-07-24. https://seranking.com/blog/chatgpt-agent-digital-marketing-review/ [実地]
- [A15] Triptease, Operator test, 2025-04-25. https://triptease.com/resources/agentic-ai-operator-test [実地・業者]
- [A16] Skift, "The Hidden Hurdle in AI Travel Planning: Chatbots That Ignore the App", 2026-07-06. https://skift.com/2026/07/06/chatgpt-apps-claude-connectors-travel-hands-on-test/ [実地]
- [A17] Qatar Tribune（Bloomberg Opinion 転載, C. Thorbecke）, "Will AI help or wreck your summer vacation?", 2025-08-03. https://www.qatar-tribune.com/article/187899/opinion/will-ai-help-or-wreck-your-summer-vacation/amp [実地]
- [A18] Yahoo Tech（PCMag 転載, M. Muchmore）, "Let Microsoft Copilot book dinner", 2025-08-12 更新. https://tech.yahoo.com/ai/articles/let-microsoft-copilot-book-dinner-132703543.html [実地]
- [A19] Skift, "Perplexity Can Now Book Hotels: What Our Tests Show", 2025-03-27（有料記事、一部のみ）. https://skift.com/2025/03/27/perplexity-now-handles-hotel-bookings-what-our-tests-show/ [実地]
- [A20] Triptease, Perplexity AI hotel search agent, 2025-03-27. https://www.triptease.com/resources/perplexity-ai-hotel-search-agent [業者]
- [A21] Travolution, "Amazon expands Alexa+ with four partners, including Expedia", 2026-01-06. https://www.travolution.com/news/technology/amazon-expands-alexa-with-four-partners-including-expedia/ [公式の報道]

**B. OTA・旅行会社**
- [B1] BGR, "Expedia's Romie wants to be your AI travel agent", 2024-05-14. https://bgr.com/tech/expedias-romie-wants-to-be-your-ai-travel-agent/
- [B2] TechCrunch, "Expedia starts testing AI-powered features for search and travel planning", 2024-05-14. https://techcrunch.com/2024/05/14/expedia-starts-testing-ai-powered-features-for-search-and-travel-planning
- [B3] Hospitality Net（J. Jain）, "Trip Planning Battle – Expedia, Kayak, ChatGPT, Bing Chat and Google Bard Face Off", 2023-06-09. https://www.hospitalitynet.org/news/4116786.html [実地]
- [B4] Hospitality Net, Expedia Trip Matching（報道発表）, 2025-05-09. https://www.hospitalitynet.org/news/4127119.html [公式]
- [B5] Lindsey Gamble, "Expedia's New Trip Matching Feature…", 5月16日（年の表示なし）. https://www.lindseygamble.com/blog/expedias-new-trip-matching-feature-turns-instagram-reels-into-bookable-travel-itineraries
- [B6] Anavem, Expedia ChatGPT app profile, 2026-10-04 確認. https://www.anavem.com/apps/chatgpt/expedia-chatgpt-app
- [B7] ShortTermRentalz, "ChatGPT launches travel apps with Expedia and Booking.com", 2025-10-08. https://shorttermrentalz.com/news/chatgpt-launches-travel-apps-with-expedia-and-booking-com/
- [B8] Nowah, "How Expedia, Booking.com, and Google Flights Failed the AI Test", 2026-08-03. https://nowah.xyz/blog/expedia-booking-google-ai-test [競合]
- [B9] Booking Holdings, "Booking.com Enhances Travel Planning with New AI-Powered Features", 2024-10-30. https://www.bookingholdings.com/press-releases/booking-com-enhances-travel-planning-with-new-ai-powered-features-for-easier-smarter-decisions/ [公式]
- [B10] Hospitality Net, "Booking.com Debuts Agentic AI Innovations…", 2025-10-09. https://www.hospitalitynet.org/news/4129287/bookingcom-debuts-agentic-ai-innovations-adding-to-its-robust-suite-of-genai-tools-for-customers [公式]
- [B11] Travolution, "Booking.com launches agentic AI tools", 2025-10-14. https://www.travolution.com/news/booking.com-launches-agentic-ai-tools/
- [B12] TechCrunch, "Airbnb is quietly rolling out an AI customer service bot in the US", 2025-05-02. https://techcrunch.com/2025/05/02/airbnb-is-quietly-rolling-out-an-ai-customer-service-bot-in-the-us/
- [B13] CX Dive, "Airbnb brings AI customer service agent to half of US customers", 2025-05-06. https://www.customerexperiencedive.com/news/airbnb-brings-ai-customer-service-agent-to-half-of-us-customers/747163/
- [B14] CX Dive, "Airbnb, AI-first, expands customer service agent in US", 2025-08-08. https://www.customerexperiencedive.com/news/airbnb-ai-first-expands-customer-service-agent-us/757237/
- [B15] Constellation Research, "Airbnb: A look at its AI strategy", 2025-08-07. https://www.constellationr.com/blog-news/insights/airbnb-look-its-ai-strategy
- [B16] Airbnb Newsroom, "Airbnb 2025 Summer Release", 2025-05-13. https://news.airbnb.com/airbnb-2025-summer-release/ [公式]
- [B17] Airbnb Newsroom, "Expanding access to OpenAI frontier models, including GPT-6 Astra", 2026-09-23. https://news.airbnb.com/expanding-access-to-openai-frontier-models-including-gpt-6-astra [公式]
- [B18] Hotel Dive, "Tripadvisor partners with OpenAI on travel itinerary generator", 2023-07-20. https://www.hoteldive.com/news/tripadvisor-openai-ai-travel-trip-itinerary/688500/
- [B19] Skift, "Tripadvisor Tests AI-Based Experiences and Dining Planner", 2023-07-19（一部有料）. https://skift.com/?p=606832
- [B20] Which?, "Tripadvisor AI tool gives glowing reviews to dangerous hotels, Which? finds", 2026-07-02. https://www.which.co.uk/policy-and-insight/article/tripadvisor-ai-tool-gives-glowing-reviews-to-dangerous-hotels-which-finds-adbnO9E3Dr2O [実地]
- [B21] Euronews, "Tripadvisor AI summaries give glowing reviews to dangerous hotels…", 2026-07-03. https://euronews.com/travel/2026/07/03/tripadvisor-ai-summaries-give-glowing-reviews-to-dangerous-hotels-consumer-watchdog-finds
- [B22] Travel Weekly UK, "Tripadvisor defends AI hotel summaries against claim they can mislead", 2026-07-02. https://travelweekly.co.uk/news/tripadvisor-defends-ai-hotel-summaries-against-claim-they-can-mislead
- [B23] aihustleguy（J. Miksis）, "Best Free AI Trip Planner in 2026 (I Tested 7 Tools)", 2026-09-03 更新. https://www.aihustleguy.com/blog/free-trip-planning-ai-tools [実地・アフィリエイトサイト]
- [B24] The Traveler's Triptych, "AI Travel Planning in 2026: Benefits, Risks & Limits", 2026-07-07. https://thetravelerstriptych.com/ai-travel-planning-2026/ [業者（人による旅行手配）]
- [B25] TechCrunch, "Kayak launches an 'AI Mode' for travel questions, search, and bookings", 2025-10-16. https://techcrunch.com/2025/10/16/kayak-launches-an-ai-mode-for-travel-questions-search-and-bookings/
- [B26] KAYAK, "AI Mode"（2026年4月の「Ask AI」の追記あり）, 2025-10-15. https://www.kayak.com/news/ai-mode/ [公式]
- [B27] KAYAK, AI ページ（kayak.ai の転送先）, 日付なし. https://www.kayak.com/ai/ [公式]
- [B28] Globetrender, "Kayak debuts AI Mode for conversational travel search", 2025-10-17. https://globetrender.com/2025/10/17/kayak-ai-mode-conversational-travel-search/
- [B29] Trustpilot, Expedia（3.4、22,625件）／Airbnb（1.2、18,372件）／Booking.com（1.4、128,449件）／Tripadvisor（1.8）／KAYAK（4.1）, 2026年8〜10月の投稿. https://www.trustpilot.com/review/www.expedia.com ほか同形式 [声]
- [B30] TTG Asia, "Trip.com introduces AI travel assistant TripGenie", 2023-07-26. https://www.ttgasia.com/?p=91465
- [B31] Travolution, "Trip.com introduces TripGenie AI assistant…", 2023-07-28. https://travolution.com/news/marketing/trip.com-introduces-tripgenie-ai-assistant-for-intuitive-travel-planning-and-booking
- [B32] Skift（スペイン語版）, Trip.com の AI 計画（3つの質問で予約できる旅）, 2025-08-28（一部有料）. https://skift.com/es/2025/08/28/trip-com-groups-ai-shrinks-planning-work-answer-three-questions-get-a-bookable-trip/
- [B33] AltexSoft, "Trip.com Launches AI Trip.Planner for Custom Itineraries", 2025-08-29. https://www.altexsoft.com/travel-industry-news/trip-com-launches-ai-trip-planner-for-custom-itineraries/
- [B34] Agoda, "Agoda Launches AI-Powered Room Grid Bot…", 2026-08-17. https://www.agoda.com/press/agoda-launches-ai-powered-room-grid-bot-to-help-travelers-decide-which-room-to-book/ [公式]
- [B35] Hotel Dive, "Where Priceline wants to take travel booking with agentic AI", 2026-06-05. https://www.hoteldive.com/news/priceline-travel-booking-agentic-ai-penny/822647/
- [B36] Stellagent, "Priceline Rebuilds Penny on Claude…", 2026-06-24. https://stellagent.ai/insights/priceline-penny-claude-ai-travel-assistant [業者]
- [B37] Skift, "Priceline Testing OpenAI's Advanced Voice Tech for 'Penny' Chatbot", 2024-10-02. https://skift.com/2024/10/02/priceline-testing-openais-advanced-voice-tech-for-penny-chatbot/
- [B38] Skift, "Booking's 5 AI Experiments — and Why Agoda's Is Next", 2026-09-14（有料、一部のみ）. https://skift.com/?p=838262
- [B39] CNBC Select, "I tested AI to save money on travel…", 2026-09-22 更新. https://www.cnbc.com/select/how-to-use-ai-to-save-on-travel/ [実地]
- [B40] VentureBeat, "Hopper's AI agent can book flights and cancel trips without human help", 2025-10-01. https://venturebeat.com/ai/hoppers-ai-agent-can-book-flights-and-cancel-trips-without-human-help
- [B41] Trustpilot, Hopper（1.3、5,735件）2ページ目, 2026年7〜8月の投稿. https://ca.trustpilot.com/review/hopper.com?page=2 [声]
- [B42] MediaNama, "How MakeMyTrip's AI Assistant Myra Raises New Competition Concerns", 2025-08-11. https://www.medianama.com/2025/08/223-makemytrip-myra-ai-competition-concerns/
- [B43] AltexSoft, "MakeMyTrip Beta-Tests Conversational AI Agent", 2025-08-08. https://www.altexsoft.com/travel-industry-news/makemytrip-beta-tests-conversational-ai-agent
- [B44] MediaNama, "MakeMyTrip Q4FY26: Myra scales to 80,000 daily conversations…", 2026-05-21. https://www.medianama.com/2026/05/223-makemytrip-q4fy26-myra-80000-daily-conversations-transaction-agent/
- [B45] MediaNama, "MakeMyTrip's AI Assistant Doubles Daily Conversations… Q3FY26", 2026-01-22. https://www.medianama.com/2026/01/223-makemytrip-ai-assistant-doubles-daily-conversations-50000-q3fy26/
- [B46] Trustpilot, Priceline（2.3、約97,000件）, 2026年9〜10月の投稿. https://www.trustpilot.com/review/www.priceline.com [声]
- [B47] TTG Asia, "Skyscanner unveils new generative AI travel planning tool", 2024-05-17. https://www.ttgasia.com/2024/05/17/skyscanner-unveils-new-generative-ai-travel-planning-tool/
- [B48] AltexSoft, "Skyscanner Adds Flight Search in ChatGPT…", 2026-03-04. https://altexsoft.com/travel-industry-news/skyscanner-adds-flight-search-in-chatgpt/
- [B49] Trustpilot Trip.com（4.4）https://www.trustpilot.com/review/trip.com ／ Apple App Store Trip.com（4.6）https://apps.apple.com/us/app/trip-com-hotels-flights-trains/id681752345 ／ Trustpilot Klook（4.5）https://www.trustpilot.com/review/www.klook.com （いずれも1ページ目に AI への言及なし）[声]

**C. 専業スタートアップ**
- [C1] Afar, "We Tested AI Travel Planning Apps—Here Are the 3 That Actually Worked", 2025-05-02 更新. https://www.afar.com/magazine/we-tested-ai-travel-planning-apps-here-are-the-3-that-actually-worked [実地]（13編と重複）
- [C2] Afar, "If You're Using AI to Plan Your Travel, Beware These 4 Common Mistakes", 2025-12-23. https://www.afar.com/magazine/the-most-common-mistakes-ai-makes-when-planning-travel [実地]
- [C3] Seven Corners（B. Hart）, "How to Use AI for Planning a Trip + Reviews of Best Free AI", 2025-08-01. https://sevencorners.com/blog/travel-tips/should-you-use-ai-to-plan-your-vacation [実地]
- [C4] CX Foundation（K. Stone）, "AI-Powered Vacations…", 2025-10-07. https://cxfoundation.com/blog/vacations-by-ai [実地]
- [C5] Techpoint Africa, "I tested the 5 best AI for travel planning", 2025-05-06. https://techpoint.africa/guide/best-ai-for-travel-planning/ [実地]
- [C6] TechCrunch, "Travel startup Layla acquires… Roam Around", 2024-02-12. https://techcrunch.com/2024/02/12/travel-startup-layla-acquires-flyr-backed-ai-itinerary-building-bot
- [C7] Skift, "Expedia acquired AI trip planner Layla", 2026-07-31. https://skift.com/2026/07/31/expedia-acquired-ai-trip-planner-layla-exclusive/
- [C8] Hospitality Net, "Expedia Group acquires Layla…"（報道発表）, 2026-08-04 頃. https://www.hospitalitynet.org/news/4133792/expedia-group-acquires-layla-accelerating-its-ai-powered-trip-planning-and-booking-strategy [公式]
- [C9] Endless Travel Plans, "Layla AI review", 2026-08 更新. https://www.endlesstravelplans.com/guides/planning-tools/layla-ai-review
- [C10] Trustpilot, layla.ai（https://www.trustpilot.com/review/layla.ai?page=3 、https://ca.trustpilot.com/review/layla.ai 、https://au.trustpilot.com/review/layla.ai?page=4 ）, 2025〜2026年の投稿 [声]
- [C11] Trustpilot, wanderlog.com（1.9、51件）, 2025〜2026年の投稿. https://www.trustpilot.com/review/wanderlog.com [声]
- [C12] Endless Travel Plans, "Wanderlog review", 2026-07 確認. https://www.endlesstravelplans.com/guides/planning-tools/wanderlog-review
- [C13] Apple App Store, Wanderlog（4.9、約36,000件）, 日付なし. https://apps.apple.com/us/app/wanderlog/id1476732439
- [C14] Stippl, "Stippl vs Wanderlog (2026)", 2026-09-04 更新. https://www.stippl.io/blog/stippl-vs-wanderlog [競合]
- [C15] Upgraded Points, Mindtrip review（経営陣への取材）, 2024-07-08 更新. https://upgradedpoints.com/news/mindtrip-ai-travel-booking-tool/
- [C16] MonkeyTravel, "Mindtrip Review 2026", 2026-07-27（09-08 更新）. https://monkeytravel.app/blog/mindtrip-review-2026 [競合]
- [C17] Mindtrip 公式トップ, 日付なし. https://mindtrip.ai/ [公式]
- [C18] Mindtrip, Privacy Policy, 2026-09-16 更新. https://mindtrip.ai/privacy-policy [公式]
- [C19] Apple App Store, Mindtrip（4.7、828件）, 日付なし. https://apps.apple.com/us/app/mindtrip-ai-travel-companion/id6503107567
- [C20] Justuseapp, iplan.ai reviews（App Store の評価の集約）, 2025-11-12. https://justuseapp.com/en/app/1611716564/iplan-ai-ai-travel-planner/reviews [声]
- [C21] Wonderplan 公式, 日付なし. https://wonderplan.ai/ [公式]
- [C22] iWeaver, "Wonderplan AI Review", 2024-12-26. https://www.iweaver.ai/guide/wonderplan-ai-review-best-ai-travel-planner-alternative/ [競合]
- [C23] Trip Planner AI 公式, 日付なし. https://tripplanner.ai/ [公式]
- [C24] TechCrunch, "Former Meta engineers' Airial travel tool…", 2025-06-30. https://techcrunch.com/2025/06/30/former-meta-engineers-airial-travel-tool-helps-travelers-solve-logistics-planning-with-ai
- [C25] GlobeTrender, "Wanderboat designs adventures using AI", 2024-07-17. https://globetrender.com/2024/07/17/wanderboat-adventures-ai/
- [C26] AlternativeTo, Wanderboat AI（利用者1人の評価）, 2025-05-10. https://alternativeto.net/software/wanderboat-ai/about [声]
- [C27] Wikipedia, "GuideGeek", 日付なし. https://en.wikipedia.org/wiki/GuideGeek
- [C28] TVREV（A. Wolk）, "If You Knew It Was Closed Why Did You Suggest I Go There?", 2025-09. https://www.tvrev.com/news/if-you-knew-it-was-closed-why-did-you-suggest-i-go-there [実地]
- [C29] vacay.io（GoDaddy の売り物ページへ転送）, 2026-10-11 観察. https://www.vacay.io/
- [C30] Mindtrip, Traveler FAQs, 日付なし（© 2026）. https://resources.mindtrip.ai/travelers/help/traveler-faqs.md [公式]（13編と重複）
- [C31] Travolution, "AI trip planning platform Mindtrip adds mobile app to mix", 2025-06-27. https://www.travolution.com/news/ai-trip-planning-platform-mindtrip-adds-mobile-app-to-mix/
- [C32] Stippl, AI Travel Planner, 日付なし（© 2026）. https://www.stippl.io/ai-travel-planner [公式]
- [C33] Product Hunt, Roameo, 公開から約7か月. https://www.producthunt.com/p/roameo
- [C34] Layla Substack, "Roam Around is becoming Layla", 2024-03-07. https://justasklayla.substack.com/p/roam-around-is-becoming-layla [公式]

**D. 出張向け**
- [D1] Skift, "Navan's post-IPO reality…", 2026-04-15. https://skift.com/es/2026/04/15/navans-post-ipo-reality-ceo-defends-strategy-exclusive/
- [D2] Trustpilot, Navan（3.2、480件）, 2026-10-01 までの投稿. https://www.trustpilot.com/review/navan.com [声]
- [D3] Navan, "Navan complaints", 2026-02-16. https://navan.com/blog/navan-complaints [公式]
- [D4] AltexSoft, "Navan Launches AI Travel Agent with In-Chat Bookings", 2026-03-05 更新. https://www.altexsoft.com/travel-industry-news/navan-launches-ai-travel-agent-with-in-chat-bookings/
- [D5] Kimola, Navan consumer research（2,700件超の評価の分析）, 日付なし. https://kimola.com/reports/navan-travel-and-expense-management-platform-consumer-research
- [D6] Perk 公式 https://www.perk.com/ ／ [D7] Spotnana 公式 https://www.spotnana.com/ ／ [D8] SAP Concur AI https://www.concur.com/en-us/ai ／ [D9] Amex GBT 公式 https://www.amexglobalbusinesstravel.com/ ／ [D10] Ramp Travel https://ramp.com/travel ／ [D11] Brex Travel https://www.brex.com/product/travel （いずれも日付なし、[公式]）

**E. 終了・撤退**
- [E1] TechCrunch, "Hipmunk's co-founders tried to buy it back before the shutdown", 2020-01-14. https://techcrunch.com/2020/01/14/hipmunks-co-founders-tried-to-buy-it-back-before-the-shutdown/
- [E2] AFAR, "RIP Hipmunk…", 2020-01-17. https://www.afar.com/magazine/hipmunk-is-shutting-down-heres-everything-you-need-to-know
- [E3] Paul English, "Lola Founding Story", 日付なし. https://paulenglish.com/lolatravel.html （創業者本人の記述）
- [E4] Skift, "Lola Pivots to Business Travel and Rebrands", 2017-09-15. https://skift.com/2017/09/15/lola-pivots-to-business-travel-and-rebrands/
- [E5] Skift, "Amex GBT Breaks Out of Its Partnership With Lola", 2021-09-23. https://skift.com/?p=444308
- [E6] Built In Boston, "Why Lola is focusing its new app on road warriors", 2017-10-04. https://www.builtinboston.com/articles/lola-new-app-business-travelers
- [E7] TechCrunch, "AI-powered virtual assistant Mezi pivots to focus on travel", 2016-11-15. https://techcrunch.com/2016/11/15/ai-powered-virtual-assistant-mezi-pivots-to-focus-on-travel
- [E8] TechCrunch, "Virtual travel assistant Mezi acquired by American Express", 2018-01-30. https://techcrunch.com/2018/01/30/virtual-travel-assistant-mezi-acquired-by-american-express/
- [E9] Fortune, "Yahoo just killed its travel assistant chatbot", 2016-12-20. https://fortune.com/2016/12/20/yahoo-just-killed-its-travel-assistant-chatbot
- [E10] I Programmer, "Facebook Closes M, Its Virtual Assistant", 2018-01-09. https://i-programmer.info/news/105-artificial-intelligence/11448-facebook-closes-virtual-assistant.html
- [E11] Skift, "What Utrip's Tragic Final Year Can Teach Other Travel Startups", 2019-06-25. https://skift.com/?p=346639
- [E12] Failory, Utrip（二次的なまとめ）, 日付なし. https://www.failory.com/cemetery/utrip
- [E13] BusinessDen, "Business travel startup Pana cuts 18 employees", 2020-04-01. https://businessden.com/?p=40633
- [E14] BusinessDen, "Business travel startup Pana raises $3.5M after spring layoffs", 2021-01-07. https://old.businessden.com/?p=100699
- [E15] TechCrunch, "Humane's AI Pin is dead, as HP buys startup's assets for $116M", 2025-02-18. https://techcrunch.com/2025/02/18/humanes-ai-pin-is-dead-as-hp-buys-startups-assets-for-116m/

**F. 事例・調査**
- [F1] Futurism, "AI Endangering Tourists by Sending Them to Nonexistent Landmarks…", 2025-10-04. https://futurism.com/artificial-intelligence/ai-hallucination-landmarks-tourists
- [F2] OECD.AI Incidents Monitor, "AI-Generated Travel Advice Sends Tourists to Non-Existent and Dangerous Destinations in Peru", 2025-09-29. https://oecd.ai/en/incidents/2025-09-29-8b4f [事例]
- [F3] AI Incident Database, Incident 1635（弥山のロープウェイ）, 2025-09-29. https://incidentdatabase.ai/es/entities/dana-yao's-husband-robert/ [事例]
- [F4] AI Incident Database, Incident 1634（Kuak Skyride）, 2025-06-30. https://incidentdatabase.ai/cite/1634 [事例]
- [F5] Gulf News, "Couple duped by AI video…", 2025-07-16 更新. https://gulfnews.com/world/offbeat/video-couple-duped-by-ai-video-embarks-on-300-kilometer-journey-to-nowhere-sparks-online-buzz-1.500200231
- [F6] Stacker（KION 転載）, "Bad travel advice from AI: From bogus bars to visa fails", 2026-10-03. https://kioncentralcoast.com/stacker-travel/2026/10/03/bad-travel-advice-from-ai-from-bogus-bars-to-visa-fails/
- [F7] Kaspersky, "Would you entrust your vacation travel plans to AI?", 2025-08-14. https://www.kaspersky.com/blog/wp-json/wp/v2/posts/54121 [業者]
- [F8] Global Rescue, Fall 2024 survey, 2024-10-28. https://www.globalrescue.com/common/blog/detail/survey-70-of-travelers-using-ai-find-it-useful-for-trip-research-and-custom-itinerary-planning/ [業者・会員調査]
- [F9] Global Rescue, "Travelers' distrust of agentic AI runs deep…", 2026-01-12. https://www.globalrescue.com/common/blog/detail/travelers-distrust-of-agentic-ai-runs-deep-most-reject-ai-trip-planning-but-welcome-help-with-discounts-and-savings/ [業者・会員調査]
- [F10] Global Rescue, international travelers using AI, 2026-09-01. https://www.globalrescue.com/common/blog/detail/international-travelers-using-ai/ [業者・会員調査]
- [F11] Global Travel Media, "AI travel planning jumps 64%…", 2026-08-13. https://eglobaltravelmedia.com.au/2026/08/13/ai-travel-planning-jumps-64-as-traveller-doubts-keep-fading/
- [F12] Travolution, "Survey finds ChatGPT itineraries to be 'riddled with inaccuracies'"（SEO Travel の調査）, 2024-05-10. https://www.travolution.com/news/marketing/survey-finds-chatgpt-itineraries-to-be-riddled-with-inaccuracies/
- [F13] TripProf, "1 in 6 AI trip planners got sent to a place that doesn't exist…"（Greetwell の調査）, 2026-09-16. https://tripprof.com/en/blog/ai-travel-hallucination-survey/ [業者]
- [F14] Resultsense（BBC Travel 2025-09-26 の転載・要約）, 2025-09-30. https://www.resultsense.com/news/2025-09-30-ai-travel-planning-risks-hallucinations/
- [F15] CO/AI, "AI travel tools send tourists to fake, dangerous destinations", 2025-10-06. https://getcoai.com/news/ai-travel-tools-send-tourists-to-fake-dangerous-destinations

**G. 学術・UX**
- [G1] J. Xie et al., "TravelPlanner", ICML 2024, arXiv:2402.01622, 2024-02-02（v4 2024-10-23）. https://arxiv.org/abs/2402.01622 [学術]（13・14編と重複）
- [G2] Zhang et al., "Ask-before-Plan", EMNLP 2024 Findings, arXiv:2406.12639, 2024-06-18. https://arxiv.org/abs/2406.12639 [学術]
- [G3] 9to5Google, Google Maps "For you" と "Your match", 2018-05-08. https://9to5google.com/?p=225611
- [G4] 9to5Google, "'For you,' & 'Your match' now widely rolling out", 2018-06-25. https://9to5google.com/?p=232999
- [G5] Netflix, "Goodbye Stars, Hello Thumbs", 2017-04-05. https://about.netflix.com/en/news/goodbye-stars-hello-thumbs [公式]
- [G6] Airbnb Engineering, "Personalizing Airbnb search by learning from the guest journey", 日付なし. https://airbnb.tech/ai-ml/personalizing-airbnb-search-by-learning-from-the-guest-journey/ [公式・技術]
- [G7] Sun, Cao, Jiang, Li, Xia, "How Constraints and Preferences Shape Travel Planning: Implications for AI Planning Support", arXiv:2609.26968, 2026-09-22. https://arxiv.org/html/2609.26968v1 [学術]
- [G8] L. Chen, P. Pu, "Critiquing-based recommenders: survey and emerging trends", UMUAI 22(1-2), 2012-04. https://scholars.hkbu.edu.hk/en/publications/critiquing-based-recommenders-survey-and-emerging-trends-2/ [学術]
- [G9] L. Chen, P. Pu, "Interaction design guidelines on critiquing-based recommender systems", UMUAI 19(3), 2009. https://scholars.hkbu.edu.hk/en/publications/interaction-design-guidelines-on-critiquing-based-recommender-sys-2/ [学術]
- [G10] B. Li, A. Tamkin, N. Goodman, J. Andreas, "Eliciting Human Preferences with Language Models"（GATE）, ICLR 2025, arXiv:2310.11589. https://arxiv.org/abs/2310.11589 [学術]
- [G11] Edwards, Schuster, "Ask or Assume? Uncertainty-Aware Clarification-Seeking in Coding Agents", EMNLP 2026, arXiv:2603.26233（v3 2026-09-07）. https://arxiv.org/abs/2603.26233 [学術・旅行以外]
- [G12] Aliannejadi et al., "Asking Clarifying Questions in Open-Domain Information-Seeking Conversations", SIGIR 2019. https://arxiv.org/abs/1907.06554 [学術]
- [G13] Zhao et al., "Do LLMs Recognize Your Preferences?"（PrefEval）, ICLR 2025, arXiv:2502.09597. https://arxiv.org/abs/2502.09597 [学術]
- [G14] Dash et al., "The Algorithmic Self-Portrait: Deconstructing Memory in ChatGPT", WWW '26, 2026-04. https://informatik.rub.de/aisoc/assets/papers/ChatGPT_Memories_WWW_26_CR.pdf [学術]
- [G15] Chen, Molina, Liao, Cho, "AI Never Forgets: Exploring Users' Perceptions of AI Memory and ChatGPT's Memory Feature", CHI '26（ジョージア大学の紹介ページ）. https://grady.uga.edu/?p=33317 [学術・紹介]
- [G16] González-Sanz, Cantador, Bellogín, "LLM-based Generation of Personalized, Context-aware City Tourist Itineraries: A User Study with GPT Trip Planner", RecTour 2025（CEUR Vol-4052）, 2025-09-22. https://ceur-ws.org/Vol-4052/paper6.pdf [学術]
- [G17] J. D. Haskó, "Designing for Group Travel Planning"（修士論文）, Aalborg University, 2025. https://projekter.aau.dk/projekter/files/794038349/Master_Thesis_Janos_Dominik_Hasko.pdf [学術]
- [G18] E. Drápela, "The Algorithm Effect: How AI-Driven Travel Planning Fuels Overtourism", Mendel University Press, 2025. https://doi.mendelu.cz/artkey/doi-990008-5700_THE-ALGORITHM-EFFECT-HOW-AI-DRIVEN-TRAVEL-PLANNING-FUELS-OVERTOURISM.php?l=en [学術]
- [G19] Çelik, Banerjee, Wörndl, "Sustainable Tourism through Locality-Aware Recommendations", UMAP4GOOD 2026（CEUR Vol-4206）. https://ceur-ws.org/Vol-4206/UMAP4GOOD-5.pdf [学術]
- [G20] Gong et al., "Does algorithmic filtering lead to filter bubbles in online tourist information searches?", Information Technology & Tourism 26(1), 2024-03. https://pure.psu.edu/en/publications/does-algorithmic-filtering-lead-to-filter-bubbles-in-online-touri/ [学術]
- [G21] Kuroki et al., "LAPPI: Interactive Optimization with LLM-Assisted Preference-Based Problem Instantiation", arXiv:2512.14138, 2025-12-16. https://arxiv.org/abs/2512.14138 [学術]
- [G22] Wang et al., "CogInstrument…", arXiv:2604.10587, 2026-04-12. https://arxiv.org/abs/2604.10587 [学術]
- [G23] SurveyMonkey（B. Chudoba）, "Does adding one more question impact survey completion rate?", 日付なし（2009〜2010年のデータ）. https://www.surveymonkey.com/curiosity/survey_questions_and_completion_rates/
- [G24] T. Gross, "Group Recommender Systems in Tourism: From Predictions to Decisions", RecTour 2017. https://cml.hci.uni-bamberg.de/publ/recsys17w_rectour_gross_group_recommender_systems.pdf [学術]
- [G25] Jirpongopas et al., "Persuasive or Neutral? A Field Experiment on Generative AI in Online Travel Planning", arXiv:2509.14259, 2025-09-12. https://arxiv.org/abs/2509.14259 [学術]

### 5.2 未確認（本文の根拠にしていないもの）

| 対象 | 理由 |
|---|---|
| BBC Travel "The perils of letting AI plan your next trip"（2025-09-26） | bbc.com を取得できず。内容は [F1][F14] の二次情報で代用 |
| Ask Maps でシアトルの1日を計画した実地記事（2026-04、書店の位置の誤り） | 元記事を開けず |
| The Verge の Ask Maps 実地（13編からの持ち越し） | 未取得 |
| WSJ の Gemini 試験の原文 | URL 不明。[A6] の要約のみ |
| NYT のノルウェー旅行の試験（Mindtrip・Vacay） | FlowingData 経由も 403 |
| USA Today の Romie と Booking.com の比較（2024-06-13） | 取得不可 |
| L'Echo Touristique の Kayak AI の試験（否定的評価） | 403。検索結果の要約のみ |
| Skift「Despegar と Kayak の AI 計画を試験」（2024-03-07） | 有料で本文不可 |
| Elliott Confidential「AI の旅程の約9割に誤り」 | 本文が欠けて取得 |
| TechRadar の Layla 評価（有料でも期待外れ） | 本文が欠けて取得 |
| CTV News の人と AI の旅行比較（1,900ドル対2,179ドル） | 本文なし |
| OpenAI の記憶機能・広告方針・ChatGPT agent・プラグイン終了のページ | 403 |
| Tripadvisor AI Assistant／ChatGPT アプリのページ | 403。「日の並べ替え・ホテル特価」は検索結果の要約のみ |
| Windows Central の Copilot 提携先一覧 | 本文が欠けて取得 |
| PhocusWire（TripGenie、Klook K.AI、Kayak AI Mode、Perplexity×Selfbook、Hipmunk、Mezi） | 403 |
| GeekWire（Utrip、Expedia Trip Matching） | 403 |
| Layla 公式（layla.ai、ブログ） | 429 |
| Expedia ニュースルーム、Romie の現状 | 429／情報なし |
| Mindtrip の「Travel Quiz」、Wanderlog の「1日を自動で埋める」 | 検索結果の要約のみ |
| Klarna による Inspirock 買収（2021年10月）と現状 | 検索結果の要約のみ |
| Pana の Coupa による買収と終了 | 検索結果の要約のみ |
| 弥山の件の人物名と「17:30」という時刻 | 事故データベースの要約と報道の孫引きのみ |
| Traveloka「検索履歴で宿を合わせる」 | 検索結果の要約のみ |
| Fast Company の Navan 記事（Ava が約30%の会話を処理） | 403 |
| G2 の Navan 評価 | 403 |
| Reddit の全スレッド | WebFetch が拒否 |

### 5.3 未調査（検索回数の上限による）

Apple（Apple Intelligence・マップ）、Meta（Meta AI・Ray-Ban）、Perplexity Comet、ChatGPT・Copilot・Gemini の記憶機能の旅行での扱い、Alexa+ の実地評価、Viator、Hotels.com、Traveloka、Klook の旅程機能、GetYourGuide の ChatGPT アプリ、Tripnotes、Holiday／Inspirock、Curiosio、Tern、Polarsteps・TripIt・Sygic の AI、Spotnana の AI の詳細、Rabbit R1・Google Duplex の旅行予約、Hopper の価格予測の精度、Euronews・Phocuswright・Skift の旅行者調査、観光での明示的・暗黙的フィードバックの比較研究、集団の意思決定の研究（Delic ほか）。
