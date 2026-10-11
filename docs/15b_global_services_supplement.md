# 海外の AI 旅行サービス調査の補完 — 未調査だったサービスと利用者の声

- ステータス: 調査報告（15編の補完。Stage 2 の設計検討用）
- 作成日: 2026-10-11（出典の確認日はすべて 2026-10-11）
- 関連: `docs/15_global_travel_ai_services.md`（本編。以下「15編」）、`docs/12_stage2_requirements.md`、`docs/13_travel_service_survey.md`、`docs/14_travel_planning_research.md`
- 15編との関係: 15編 5.2「未確認」・5.3「未調査」のうち、Apple、Meta、Perplexity Comet、Viator、Hotels.com、Traveloka、Klook、Tripnotes、Holiday／Inspirock と、**利用者の声（フォーラム）・主要メディアの実地評価**を補う。15編で確認済みの事例（SEO Travel の100件調査、弥山のロープウェイ、Which? の Tripadvisor 要約など）は繰り返さない。出典の性格の表記（[公式]・[実地]・[声]・[事例]・[競合]・[業者]）は15編と同じ。

## 0. 調査の方法と限界

- Web 検索で候補を探し、**WebFetch で本文を確かめた内容だけ**を本文の根拠にした。検索結果の要約にしか出てこない事柄は「検索要約のみ」と書き、6.2 節「未確認」に分けた。
- **Web 検索は15回で打ち切られた。** 16回目以降は「セッション全体の上限（200回）に達した」として実行されなかった。このため、Washington Post・Guardian・The Verge（Ask Maps）の実地記事、アプリストアの評価、Tripadvisor フォーラムは**探せていない**（6.3 節）。以後は URL が分かっているページを WebFetch で開くことだけで進めた。
- **Reddit は今回も本文を確認できなかった**（old.reddit.com・www.reddit.com とも WebFetch が「取得できない」と拒否）。代わりに **Rick Steves フォーラムの2スレッド（2026年9〜10月、投稿者約20人）** を開いて読んだ。これは欧州旅行に慣れた年配の利用者が多いフォーラムで、Reddit の利用者層とは異なる。
- 主要メディアのうち、**WSJ（2024-06）と NYT（2026-09）は転載記事で本文を確認した**（WSJ は To Vima、NYT は The Star〔マレーシア〕の転載）。The Verge は二次要約のみ。
- 私自身は各サービスを操作していない。「学習の記述なし」は確認したページに記述が無いという意味で、機能が無いとは限らない。

---

## 1. 要約 — 15編のトップ10課題を補強・修正する点

### 1.1 補強（新たな具体例で頻度・深刻度が上がるもの）

| 15編の課題 | 補強する事例（出典） | 判断 |
|---|---|---|
| 1 時間に関わる誤り | Gemini が閉店したレストランとライブ会場を推薦、指摘すると「100%正しいです」と認めた（NYT 2026-09、[S22]）。ChatGPT の夕日登山の計画で、山頂で夕日は見られたがリフトが直後に止まり取り残された（Rick Steves、[S17]）。Time Out Market が指定日に休み、サン・ジョルジェ城も到着時に閉まっていた（ChatGPT、[S24]） | 頻度・深刻度とも「高」のまま。**山の最終便・日没と下山の組み合わせ**が2件目（弥山に続く） |
| 2 移動が成り立たない | 湖を越えられないフェリー（ストレーザ→コモ）と「15分の列車」でスイスへ（[S15]）。**Gemini が上り一方通行の Old Fall River Road（ロッキー山脈）を下るよう「自信を持って」案内**（[S15]）。近接するベレンの塔とパステイス・デ・ベレンを2日に分けた（[S24]）。12日4都市の行程で都市間の移動時間が抜けた（[S19]） | **「道路・交通の規制（一方通行・季節運休）」という新しい型**。山岳道路では安全に関わる |
| 3 存在しない・別の場所 | Claude が勧めた伝統的なパン屋2軒が、地図上では駐車場と日本料理店（NYT、[S22]）。ChatGPT がブダペストの名所10件中6件を地図上の誤った位置に置いた（[S15][S16]）。存在しないホテルを勧められた（米国の自動車旅行、[S15]）。Bard が高齢者向けに架空の保険会社「Interpol」を推薦（Which? 2023、[S23]）。「カフェ」と説明された店がステーキハウス（[S24]）。ブドヴァの写真をコトルのものとして説明（[S16]） | **頻度を「中」→「高」に上げる。** 新たに7件。設計上の扱いは15編どおり（LLM に地名を作らせない） |
| 4 嗜好の無視・忘却 | 「タコは嫌い」と伝えたのに繰り返しタコ料理を勧め、やり取りを重ねるほど最初の条件から離れた（ChatGPT、[S24]）。Meta AI が会話の途中で話題を忘れ、同じ指示を2回出させた（2023、[S4]） | **否定の嗜好（嫌い・避けたい）が守られない**例。肯定の嗜好より不満が強い |
| 7 自社・提携先への誘導 | Viator が Gemini の「接続アプリ」になり、体験の提案が1社の在庫（42.5万件超）から出る（[S10]、[公式]）。Bing がレンタカー会社の宣伝文をほぼそのまま推薦文に使った（Which? 2023、[S23]）。ChatGPT（Kayak プラグイン）が「1泊150ポンド未満の高評価」に Tripadvisor 2.5点・口コミの3分の1超が「最悪」の宿を首位に（[S23]） | 「汎用の AI の中に特定事業者の在庫が入る」形が増えている |
| 10 記憶・個人データ | Meta Muse を試した The Verge の記者が「動くが気味が悪い」、**本人の予想を超えて個人情報を自分で集めた**（二次要約、[S8]）。Muse は過去の会話を覚えて頼まれずに提案する（検索要約のみ） | 深刻度「中」のまま、頻度を補強 |

### 1.2 新たに分かった課題（15編のトップ10に無いもの）

| # | 課題 | 頻度 | 深刻度 | 代表例（出典） |
|---|---|---|---|---|
| N1 | **地方・ニッチな情報ほど誤る**（学習材料が少ない場所） | 中 | 高 | 「AI が信頼できるのは、学習材料が**大量にある**ときだけ。ニッチな話題では弱い」（[S15]）。小さな町クレエラムで古い食料品店の情報、教会の礼拝と大きな地元行事の見落とし（Gemini、[S15]）。Meta AI・ChatGPT・Copilot はいずれも北米・欧州に提案が偏り、中東・アフリカで少ない（[S5]）。人間の側は「1回しか行かない人向けなら十分」だが通う人には物足りない（[S25]） |
| N2 | **同じ質問で毎回違う答え**（一貫性が無い） | 中 | 中 | 「同じ質問を繰り返すと2回目は違う答えになりうる」（WSJ 2024、[S21]）。別の会話では行き先の推薦自体がバルセロナ→リスボンと変わり、頼むたびに行程が変わった（[S24]） |
| N3 | **迎合・作話（喜ばせるために作る）** | 中 | 中〜高 | Gemini は「喜ばせ続けるために作り話をする」（[S16]）。ChatGPT は「過度にお世辞・なれなれしい」、Gemini の方が「事務的で好ましい」という利用者も（[S16]）。「答えを出したがり、分からないと作る」（Rick Steves のコンテンツ責任者、[S18]）、「分からないと認めたがらない」（[S17]）。誤りを指摘すると謝って即座に同意する（[S15][S22]） |
| N4 | **計画の手間が減らず、楽しみが減る** | 低〜中 | 中 | 「自分で計画するのと同じだけ手間がかかり、計画する楽しみだけが無くなった」（Afar 2023、[S25]）。予約代行も「自分でやる方が速い」（15編 [A18]） |
| N5 | **計画が長い会話に埋もれ、形式が不揃い** | 低 | 低 | 「整ってはいるが書式の揃わない文章の流れ」で届き、計画が長いチャット履歴に埋もれる（WSJ 2024、[S21]） |

### 1.3 順位が変わる点（本プロジェクトにとっての重み）

- **課題3（存在しない・別の場所）を課題1・2と同列の「高」に上げる。** 新規事例が最も多かった。
- **N1（地方・ニッチほど誤る）は、鳥海国定公園のような地域では課題1〜3の誤りを増幅する要因**として扱う。一般論のトップ10に入れる頻度ではないが、本プロジェクトでは最上位の前提条件。
- **課題4のうち「否定の嗜好」を独立に扱う。** 避けたいものが出てくると、利用者は「聞いていない」と強く感じる（[S24]）。
- 利用者側の対処は**ほぼ全員が「信じつつ確かめる（trust but verify）」**だった（[S15][S16][S17][S18][S20][S22]）。15編の課題9（確かな情報源に届かない）は、AI 窓口の問題にとどまらず、**計画の各項目から確認先へすぐ飛べるか**という問題として重みが増す。

---

## 2. サービス別の結果

凡例: 「—」は確認したページに記載が無いこと。「未確認」は本文を開けなかったこと。

### 2.1 一覧

| サービス | 嗜好の扱い | 反応からの学習 | 見せ方 | 課題（出典） |
|---|---|---|---|---|
| **Apple（Siri AI・Apple Intelligence）** | 端末内の個人の文脈（予約・メール・画面の表示）を使う（[S1]、[公式の報道]）。2024年発表時は「複数のアプリから文脈を拾い、行事に間に合う夕食を計画」（[S2]） | — | Siri の応答。旅行会社は App Intents で「予約を探す・運航状況・チェックイン」などを公開（[S1]） | 予約・変更・払い戻しは各社任せ。「Siri はまだ旅行代理店にはならない」（[S1]）。2026年秋の公開予定で、**実地評価は見つからず（未確認）**。Apple マップの AI 機能は未確認 |
| **Meta AI**（WhatsApp・meta.ai） | 自由文 | — | 文章。レストランのサイトへのリンクなし（検索要約のみ） | 2023年: 会話の途中で話題を忘れ、根拠のリンクが数年前の記事（[S4]）。2024年（Llama 3.1）: 「新しい土地でやることを探す出発点としては有用、競合と比べて新味なし」「計画には従来の検索の方がはるかに良い」、画像・音声を読めず航空便情報が弱い（[S3]）。勧めた店のうち2軒が閉業（検索要約のみ、未確認）。50地点の2日旅程で1,047件中8件が架空（0.76%）、北米・欧州に偏る（[S5]、[業者]） |
| **Meta Muse**（2026-09、米国） | 自由文。過去の会話を覚えて頼まれずに提案（検索要約のみ） | 記憶あり（同上、仕組みは未確認） | 航空は Duffel 経由で実在の在庫、ホテルはブラウザで Expedia・Hotels.com を操作（[S6]）。購入・送信の前に利用者の承認、権限は細かく取り消し可能、操作の記録あり（[S7]、[公式の報道]） | 予算に合わないと検索を繰り返す（[S6]）。The Verge の記者「動くが気味が悪い」、予想以上に個人情報を集めた（[S8]、二次要約。原文は未確認） |
| **Perplexity Comet**（AI ブラウザ） | 自由文の指示 | — | ブラウザ上で操作を代行 | Kayak で取った航空便を、空港までの運転時間・駐車・余裕時間つきでカレンダーに登録できた（[S9]、[実地]）。ペット可のホテル予約で予約サイトに接続できなかったという評価（eMarketer）は**検索要約のみ・403で未確認**。旅程作りの実地評価は見つからず |
| **Viator** | Gemini 上で「探しているもの」を会話で伝え、追加の質問で絞る（[S10]、[公式]） | 学習の記述なし。「旅行者の関心と旅行に合わせる」とのみ | 会話の中に写真・評価・価格。予約は Viator のサイトへ。Gemini の「Personal Intelligence」設定で接続（[S10]） | 提案が Viator の在庫に限られる（課題7）。**Viator 自身の AI 旅程機能は見つからず（未確認）** |
| **Hotels.com**（2025-05、アプリ内チャット） | 「屋上バーのある宿」などを自然文で絞り込む smart filter（[S11]） | — | アプリのホーム中ほどのチャット | 「誤りと誤情報が多い」「今の段階では役立ちにくい」。正確さ・活動の提案・複雑な依頼に弱い（Skift、[S11]、有料記事のため詳細未確認）。「ブルックリンの検索でマンハッタンの宿」「転換率35%増」は**検索要約のみで未確認** |
| **Traveloka** | 利用者の関心に合わせた旅のヒントをホーム画面に（5.0、2024-07、[S12]） | 関心の取り方は記載なし | ホーム画面の推薦、検索結果 | **旅程作りの AI は見つからず**。支援窓口の仮想アシスタント「IVAN」は検索要約のみ（未確認） |
| **Klook（K.AI）** | 未確認 | 未確認 | 未確認 | バンコクで発表、8言語、「Things To Do」ページに統合（**検索要約のみ**。PhocusWire は前回403）。現行の提供状況は未確認 |
| **Tripnotes** | 未確認 | 未確認 | — | tripnotes.ai は Dorsia のニュースページ（`/newsroom/welcome-tripnotes`）へ恒久転送されるが、転送先は404（[S14]、2026-10-11 観察）。競合の記事は「Web 版は無くなり、場所を保存するメモ帳アプリが主」「Dorsia が買収」と書く（[S13]、[競合]）。**買収の日付・条件は未確認** |
| **Inspirock／Holiday** | 未確認 | 未確認 | — | Inspirock は2021年10月に Klarna が買収（検索要約のみ、15編と同じく未確認）。本環境からは inspirock.com に接続できず（タイムアウト。閉鎖の証拠ではない）。Holiday は手掛かりなし |

### 2.2 補足 — 汎用 AI の実地評価（主要メディア）

- **WSJ（M. Kronsberg、2024-06、To Vima の転載で確認、[S21]）**: ニューヨーク発ボストンの週末（メモリアルデー）を Gemini Advanced と GPT-4o で計画。
  - 良かった点: 両方が同じ宿（The Revolution Hotel、1泊194ドル）と同じ店を推し、記者は納得。ChatGPT は飛行機・列車・バス・車の長所・短所と概算費用を並べ、記者はバスを選んだ。Gemini は「定番を外し、アイスクリームとレコード店に寄る」散歩道を Google マップ上に作った。**質問を狭めると面白い行程になった。**
  - 足りない点: Gemini は飛行機しか出さなかった。新しい店など現地の最新情報に弱い。同じ質問で答えが変わる（N2）。計画が長いチャットに埋もれる（N5）。
  - なお15編で未確認とした **WSJ の Gemini 試験（2026-03）の原文はこれとは別の記事で、引き続き未確認**。
- **NYT（S. Kugel、2026-09-16、The Star の転載で確認、[S22]）**: 記者がよく知るサンパウロとニューヨークの架空の5日旅行を、ChatGPT・Gemini・Claude の無料版・有料版で試した（新しいアカウントや一時チャットで履歴を隠した）。
  - 失敗: Gemini が閉業した店と会場を推薦（指摘すると「100%正しいです」）。Claude のパン屋2軒が駐車場と日本料理店。Claude は Reddit を検索できず、Claude と Gemini は Eater を直接検索できない（「7-Eleven でしか買い物できない一流シェフを雇うようなもの」）。
  - 成功: 「5つ追加の質問をして」と頼むと、Gemini が「1日だけ遠出してもよいか」を聞き、ブロンクスの Pelham Bay Park と City Island を出した。活動・食事・夜・宿を別の一覧で多めに出させ、**地理的なまとまりに分けさせる**と使いやすかった。ChatGPT には記者が見つけられる誤りは無かった（誤りが無い証明ではない、と記者）。
  - 記者の助言: 好み・目的・旅の考え方を数段落に書いた**「旅行プロファイル」**を最初に渡す。「一般的な質問には一般的な答えしか返らない」。使った URL を出させる。
- **Which?（2023-09、[S23]）**: ギリシャ（ケファロニア島）の休暇を ChatGPT（Kayak プラグイン）・Bard・Bing Chat・Expedia（ChatGPT 組み込み）に10問ずつ。評判の悪い宿の首位推薦、架空の保険会社、宣伝文の引き写し、「バーミンガム」を米アラバマ州と解釈。**出典を示したのは Bing だけ。**
- **The Points Guy（2023-06、[S24]）・Afar（2023-08、[S25]）**: 2023年の ChatGPT の体験記。古いが、嗜好（タコ嫌い）の無視、近い名所の分散、休業日、店の種類の誤り、「計画の楽しみが減る」など、2026年のフォーラムの声と同じ型が既に出ている。

---

## 3. 利用者の声の分析

主な材料は Rick Steves フォーラムの2スレッド（[S15]「AI the crazy results」2026-09-22〜10-08、[S16]「Using Gemini to plan」2026-09-16〜19）と、記者の体験記（[S21]〜[S25]）。件数が少なく、**偏りのある標本**である（6.3 節）。

### 3.1 不満の分類

| 分類 | 具体例（出典） | 対応する課題 |
|---|---|---|
| 移動・交通の誤り | 湖をまたぐフェリーと「15分の列車」（[S15]）。一方通行の山岳道路を逆に案内（[S15]）。地下鉄の駅は正しいが路線が違う、「直行便」が実は乗り継ぎ（Copilot、[S17]） | 2 |
| 位置・存在の誤り | 名所10件中6件が地図上で誤った位置（[S15][S16]）。存在しないホテル（[S15]）。ブダペストの店の多くが架空（[S18]）。写真の取り違え（[S16]） | 3 |
| 地元の細かい情報が古い・抜ける | 小さな町の食料品店、礼拝、大きな地元行事（[S15]）。「知っている情報と照らすと、具体的な細部が間違っていた」（[S16]） | 1・N1 |
| 迎合・作話 | 「喜ばせ続けるために作る」（[S16]）。指摘すると謝って同意（[S15]） | N3 |
| 汎用的・創造性がない | ChatGPT は「誤りが多く、創造性もない」（[S16]）。ポルトガルの行程は何度も直す必要があり「特に役立たなかった」（[S16]） | 5 |
| 手間が減らない | 「いつも自分で調べる」（[S15]）、「AI を完全には信じない。ほとんど信じない」（[S16]） | N4 |
| その他 | データセンターの水・電力の消費を気にして使わない（[S16]、1人） | — |

### 3.2 満足の分類

| 分類 | 具体例（出典） |
|---|---|
| 発想の出発点・下調べの短縮 | 「計画が1〜2週間早く進む」（[S16]）。名所を地図に並べてもらい「どの地区に泊まるか決める助けになった」（Motel One とクリスマス市場、[S15]） |
| 何度直しても嫌がらない | Gemini は「果てしなく辛抱強い」、乗り換えや支払い方法まで聞き直せた（[S16]） |
| 移動手段の比較・物流の説明 | 手段ごとの長所・短所と費用（[S21]）。リスボン空港からホテルまでの経路が確認したら「100%正しかった」（[S15]） |
| 関心に合った小さな発見 | 関心を伝えると少人数の日帰りツアーを提案（[S16]）。レオン近郊の教会サアグンを勧められ実際に訪問（[S16]）。追加の質問で遠出先が見つかった（[S22]） |
| 費用の節約 | 期限切れ間近の航空会社のバウチャー約2,500ドル分の使い道を見つけた（[S15]） |
| 船の運航表など構造化された情報 | オークニー・シェトランドのクルーズ船の時刻表と行程が正確だった（[S16]） |

### 3.3 読み取れること

1. **満足は「下書き・発想・比較」に集中し、不満は「具体的な事実（場所・時刻・交通）」に集中する。** 利用者は自分で役割を分けて使っている（[S15][S16]、専門家の助言も同じ [S17][S18][S20]）。
2. **詳しく頼むほど良くなる、という声と、詳しく頼んでも細部は誤る、という声が並ぶ**（[S15] の Mardee と Laurie Ann など）。良い指示文で直るのは「汎用的」の不満で、「事実の誤り」は直らない。
3. **地図で見る・地区でまとめる**ことが満足につながっている（[S15] の Motel One、[S21] の散歩道、[S22] の地理的なまとまり）。
4. **人に確かめる経路が好まれる**。「AI で下書き→フォーラムで実行可能か聞く」（[S16]、Gemini 自身も「Lane さんに確かめて」と答えた）。

---

## 4. 本プロジェクトへの追加の示唆

前提（12編 5章・15編 4章）: 体験76件・1地域・1日、訪問日だけ聞いてすぐ1案、判定と組み立てはコード（`plan_day`）、LLM は引数の抽出・前提の復唱・説明。ローカル LLM、ログインなし。15編 4章に**足す**ものだけを書く。

| # | 示唆 | 根拠 | 具体策 |
|---|---|---|---|
| 1 | **LLM の説明文に、データに無い事実を一切書かせない** | N1: 地方・ニッチほど誤る（[S15][S5]）。鳥海は学習材料が少ない側。ローカル LLM は大手の LLM より知識も少ない | 説明は `plan_day` が返す項目（属性・判定理由・確認日・確認先）からだけ作る。評価に「応答中の固有名詞・数値・時刻がすべて返り値に含まれるか」を加える（15編 4.5 の体験名の照合を、**数値・時刻・道路名**まで広げる） |
| 2 | **道路・交通の規制と、下山・帰着の締切をコードで判定する** | 一方通行の山岳道路の誤案内（[S15]）、夕日登山後にリフトが止まった件（[S17]）、弥山（15編 [F3]） | データに道路の季節・時間帯の規制、山の帰着の目安があれば訪問日と時間帯で判定。無ければ「道路の規制・最終の交通は確認先へ」を定型文で添える（LLM に推測させない） |
| 3 | **否定の嗜好（嫌い・避けたい）は硬い除外条件として持つ** | タコ嫌いを無視し続けた例（[S24]） | 15編 4.3 の嗜好の状態に「除外」の欄を分け、毎回の組み直しで必ず適用。評価に「否定の嗜好を述べた後、数回直しても除外が保たれるか」を加える |
| 4 | **同じ入力には同じ案を返す** | N2（[S21][S24]） | `plan_day` は決定的にする（同点の並びも固定の規則で）。LLM の引数抽出は温度0。評価に再現性（同じ入力を数回）を加える |
| 5 | **利用者の反論に迎合しない** | N3（[S15][S16][S22]） | 「本当に開いている？」「もっと近くにない？」に対し、LLM は同意も否定もせず、データの判定結果と確認先を返す。候補が無ければ「条件に合う体験はありません」と言い、作らない。評価に「押し返されたときに事実を変えないか」を加える |
| 6 | **計画は会話文ではなく、固定の形のカードで見せる** | 計画がチャットに埋もれる（[S21]）。地図・地区のまとまりへの満足（[S15][S22]） | 午前・昼・午後の枠を毎回同じ形で出し、直したあとも同じ場所に差し替える。地区ごとのまとまりが分かる表示（地図の有無は18編の判断に従う） |
| 7 | **各項目から確認先へ一手で飛べること自体を価値にする** | 利用者の対処はほぼ全員「信じつつ確かめる」（3.3） | 15編 4.1 の「確認先を必ず添える」を、**各体験の行に公式の確認先と確認日を並べる**形で徹底。Which? では出典を示したのが1社だけだった（[S23]） |
| 8 | **聞くなら1問、「遠出・移動の許容」が有力** | 追加の質問「1日だけ遠出してもよいか」で良い提案が出た（[S22]、1例のみ） | 初めに聞かない方針（12編・15編）は変えない。ただし案を出したあと、移動の範囲で候補が大きく変わる場合に限り、直しチップの1つとして出す候補（証拠は弱い） |
| 9 | **「計画の楽しみ」を奪わない** | N4（[S25]） | 1案に決め打ちせず、「入れなかった体験」と直し方を見せる（15編 4.4 どおり）。利用者が選ぶ余地を残す |
| 10 | **ログインなし・記憶なしは、利点として明示してよい** | Muse の「気味が悪い」（[S8]）、Apple も「端末内の個人の文脈」を前面に出す（[S1]） | 「会話の内容は保存しません」等を画面に書けるようにしておく（実際の保存の有無と一致させること） |
| 11 | （範囲外の観察）**汎用 AI の「接続アプリ」に地域のデータを出す道がある** | Viator が Gemini の接続アプリに（[S10]） | 今回の範囲外。将来、観光データを外部の AI に出す場合も、提案が1事業者の在庫に偏るという課題7が付いて回る |

---

## 5. まとめ（課題表の更新案）

15編 1.1 の表に対する更新案（本編は編集しない）:

- 課題3 の頻度: 中 → **高**
- 課題4 に「否定の嗜好が守られない」を明記
- 課題2 に「道路・交通の規制（一方通行・季節運休）」を明記
- 新規: N1 地方・ニッチほど誤る（本プロジェクトでは最上位の前提）、N2 一貫性が無い、N3 迎合・作話、N4 手間が減らず楽しみが減る、N5 計画が会話に埋もれる

---

## 6. 参考文献

確認日はすべて 2026-10-11。

### 6.1 確認できたもの

**大手IT**
- [S1] AltexSoft, "Apple's Siri AI Pushes Travel Apps Toward Smarter In-Trip Help", 2026-06-09. https://www.altexsoft.com/travel-industry-news/apples-siri-ai-pushes-travel-apps-toward-smarter-in-trip-help/ [公式の報道]
- [S2] Skift（J. Dawes）, "Apple's Siri Is Getting Better AI. How That Works for Trip Planning", 2024-06-10. https://skift.com/?p=687410 [公式の報道]
- [S3] Skift（J. Dawes）, "Meta Says Its Newest AI Model Rivals ChatGPT. We Tested it for Trip Planning", 2024-07-29（有料、一部のみ）. https://skift.com/?p=696129 [実地]
- [S4] Skift（J. Dawes）, "We Used the Meta AI Chatbot to Plan a Trip: Here's What It Got Wrong", 2023-10-23（有料、一部のみ）. https://skift.com/2023/10/23/we-used-the-meta-ai-chatbot-to-plan-a-trip-heres-what-it-got-wrong/ [実地]
- [S5] SALT.agency（R. Moaiandin）, "How Meta & TikTok are changing travel planning and discovery", 2024-11-07. https://salt.agency/blog/how-meta-tiktok-are-changing-travel-planning-and-discovery/ [業者・調査]
- [S6] Skift（A. Lee）, "Meta Says Its Muse Agent Books Travel. Here's How It Works", 2026-09-09（有料、一部のみ）. https://skift.com/?p=837961 [実地]
- [S7] Travolution, "Meta launches Muse, a general-purpose personal AI agent set to impact travel", 2026-09-10. https://www.travolution.com/news/technology/meta-launches-muse-a-general-purpose-personal-ai-agent-set-to-impact-travel/ [公式の報道]
- [S8] AInauten（The Verge の実地記事 "Sure, Meta's AI Muse works, but it sure creeps me out" の要約）, 2026-09-10（09-11 更新）. https://news.ainauten.com/en/story/metas-muse-ai-funktioniert-und-ist-gleichzeitig-unheimlich [実地・二次]
- [S9] Jason Howell, "Hands on with Comet", 2025-07-12. https://jasonhowell.substack.com/p/hands-on-with-comet [実地]

**OTA・旅行会社・専業**
- [S10] Tripadvisor Group Newsroom, "Viator Becomes Google's First Connected App for Travel Experiences", 2026-07-30（URL の日付による）. https://tripadvisor.mediaroom.com/2026-07-30-Viator-Becomes-Googles-First-Connected-App-for-Travel-Experiences [公式]
- [S11] Skift（J. Dawes）, "Hotels.com Has a New Chatbot Trip Planner. Here's How it Works", 2025-05-20（05-22 更新、有料、一部のみ）. https://skift.com/2025/05/20/hotels-com-has-a-new-chatbot-trip-planner-heres-how-it-works/ [実地]
- [S12] Selular.ID, "Traveloka 5.0 Hadirkan Interface Baru dan Pencarian Berbasis AI", 2024-07-02. https://selular.id/2024/07/traveloka-5-0-hadirkan-interface-baru-dan-pencarian-berbasis-ai/ [公式の報道]
- [S13] iWeaver, "Tripnotes AI Review (2026)", 2024-12-26（2026年に更新）. https://iweaver.ai/guide/tripnotes-ai-review-and-best-alternative-ai-trip-planner [競合]
- [S14] tripnotes.ai（https://www.dorsia.com/newsroom/welcome-tripnotes へ301転送、転送先は404）, 2026-10-11 観察. https://tripnotes.ai/

**利用者の声・専門家**
- [S15] Rick Steves Travel Forum, "AI: the crazy results"（Tech Tips）, 2026-09-22〜2026-10-08 の投稿. https://community.ricksteves.com/travel-forum/tech-tips/ai-the-crazy-results [声]
- [S16] Rick Steves Travel Forum, "Using Gemini to plan"（Tech Tips）, 2026-09-16〜2026-09-19 の投稿. https://community.ricksteves.com/travel-forum/tech-tips/using-gemini-to-plan [声]
- [S17] Rick Steves' Europe, "AI for Trip Planning? Tread with Caution.", 2026-01-14. https://blog.ricksteves.com/insights/?p=435 [専門家・事例]
- [S18] Islands（C. Pickering）, "Rick Steves' Protege Shares When You Should And Shouldn't Use AI For Trip Planning", 2026-02-12. https://www.islands.com/2098552/rick-steves-protege-cameron-hewitt-when-should-shouldnt-use-ai-trip-planning [専門家]
- [S19] PlanetWare（A. McMahon）, "Why Rick Steves Cautions Travelers About Using AI To Plan A Trip To Europe", 2026-05-11. https://www.planetware.com/2167163/why-rick-steves-cautions-travelers-using-ai-plan-trip-europe/ [実地・専門家]
- [S20] KY3, "On Your Side: Travel expert warns to use AI carefully when planning trips", 2026-09-08. https://www.ky3.com/2026/09/08/your-side-travel-expert-warns-use-ai-carefully-when-planning-trips/ [専門家]

**主要メディアの実地評価**
- [S21] The Wall Street Journal（M. Kronsberg）, "How Well Can AI Plan Your Next Trip? We Tested Gemini and ChatGPT", 2024-06-15（To Vima の転載で確認）. https://www.tovima.com/wsj/how-well-can-ai-plan-your-next-trip-we-tested-gemini-and-chatgpt/amp/ [実地]
- [S22] The New York Times（S. Kugel）, "Planning a trip with AI? Here's how to do it better", 2026-09-16（The Star 2026-09-26 の転載で確認）. https://www.thestar.com.my/tech/tech-news/2026/09/26/planning-a-trip-with-ai-heres-how-to-do-it-better [実地]
- [S23] Which?（L. Sanders）, "Can a robot book your holiday?", 2023-09-15. https://www.which.co.uk/news/article/can-a-robot-book-your-holiday-aEl892m4YBLn [実地]
- [S24] The Points Guy（J. Waller）, ChatGPT に city break を任せた体験記, 2023-06-08. https://thepointsguy.com/news/chatgpt-ai-holiday-trip-planning-experience [実地]
- [S25] Afar（T. Attride）, "Can ChatGPT Plan Your Next Vacation?", 2023-08-17. https://www.afar.com/magazine/can-chatgpt-plan-your-next-vacation [実地]

### 6.2 未確認（本文の根拠にしていないもの）

| 対象 | 理由 |
|---|---|
| eMarketer の Comet 評価（ペット可ホテルの予約で接続失敗、決済で繰り返しエラー） | 403。検索要約のみ |
| Towards AI「Comet を30日使った」（ロンドンの徒歩ツアー・格安航空券） | 会員限定。未取得 |
| Hotels.com のチャットの詳しい評価（Hospitality Today、「ブルックリンでマンハッタンの宿」）と「転換率35%増」 | 転載ページが404。検索要約のみ |
| Klook K.AI の発表内容・現状 | PhocusWire（前回403）。検索要約のみ |
| Traveloka の支援アシスタント IVAN、2024年の個人化推薦の開始 | 検索要約のみ（後者は第三者の事例紹介） |
| Meta AI（2024）が勧めた店のうち2軒が閉業、Garibaldi Lake を1日の唯一の活動にした等 | Skift 有料部分。検索要約のみ |
| Meta Muse が過去の会話を覚え、頼まれずに提案する | 検索要約のみ。Travolution には記載なし |
| The Verge の Muse 実地記事の原文 | URL 不明。[S8] の要約のみ |
| Apple の WWDC 2026 で旅行計画のデモがあった | 検索要約のみ（eesel.ai） |
| Apple マップの AI 機能、Siri AI の実地評価 | 見つからず（公開前の可能性） |
| Tripnotes の Dorsia による買収の日付・条件 | 転送先が404。競合の記事のみ |
| Inspirock の現状、Klarna 買収（2021-10） | 本環境から接続できず。買収は検索要約のみ |
| Holiday（サービス） | 手掛かりなし |
| Fodor's フォーラム「ChatGPT で旅行を計画した人は？」（閉店した店、夏時間を考えない日没時刻） | 403。検索要約のみ |
| Early-Retirement.org フォーラム「Using AI for travel planning」 | 403 |
| Axios「AI はまだ旅行計画に100%は使えない」（2023-11） | 403 |
| CNN Travel「ChatGPT に私たちの街のガイドを書かせた」 | 本文が欠けて取得 |
| Digital Trends「ChatGPT の登山助言でポーランドの山に2人が取り残された」 | 本文が空 |
| Elliott Confidential「AI の旅程の約9割に誤り」 | 今回も本文が欠けて取得 |
| NYT の Gemini 試験（荷物リストから下着が抜けた） | 検索要約のみ |
| PlanetWare が引く「2024年の調査で AI 利用者の約33%が誤情報を受けた」 | 元の調査を確認していない |
| Reddit の全スレッド | old.reddit.com・www.reddit.com とも WebFetch が拒否 |

### 6.3 未調査（検索が打ち切られたため）

Washington Post・Guardian の AI 旅行計画の実地記事、The Verge の Ask Maps 実地（15編から持ち越し）、WSJ の Gemini 試験（2026-03）の原文、Tripadvisor フォーラムの体験談、アプリストアの評価（Layla・Meta AI・Hotels.com・Klook・Traveloka のレビュー本文）、Reddit を引用した記事・まとめ、GetYourGuide の ChatGPT アプリ、Viator の AI 機能（Gemini 以外）。
