# 計画7：英語フローの補強（設計書）

日付：2026-10-18　前提：設計書 2026-10-17（実地実験に向けた変更）§7（F）と、計画6の最終レビュー（英語の後回し事項の優先順位）。

## 1. 意図と理由

このシステムは日本（鳥海国定公園の道の駅）で使う想定で、英語は「より国際的なシステム」として対応している。国際学会では録画した画面を流して発表する。いまの英語対応は、画面・カード・コードが作る文・安全の注意（計画6）まで。**英語で打った語句の解釈**（日付・時刻・質問の合図・別の日の合図）が日本語だけなので、英語の参加者が素朴に打つ「I want to go on a trip tomorrow, please make a plan」で日付が伝わらず、「The plan did not change」や聞き返しで止まる（計画6 §9 の英語の通しで確認済み）。

計画7は、この**英語の一連の流れ**を日本語と同じ挙動にする：最初の一言 → 時刻の聞き返しに自然文で答える → 英語のプラン → 要望（組み直し）→ 質問（検索して答える）→ 別の日の勧め。録画で途切れなく見せられ、日本に来た英語話者が実際に使える。

## 2. ゴール・やらないこと・やってはいけないこと

**ゴール**
1. 英語の日付の語句が解ける：today / tomorrow / the day after tomorrow / 曜日（this|next Saturday, on Sunday）/ Oct 25・October 25・10/25。月の無い「25th」だけは解かない（日本語の「25日」だけと同じ。§4.1）。
2. 英語の時刻の語句が解ける：from 9 am / at 2 pm / 2pm / 14:00 / 2:30 pm / this morning（9:00）/ this afternoon・after lunch（13:00）/ from noon（12:00）/ by 4 pm・until 4 pm（終了）/ until sunset・before dark（終了＝日の入り）/ now・right now（今から）。
3. 英語の「事実の質問」が判定でき、プランのあとに検索で答える（what time / when / open / close / until / parking / toilet / restroom / phone / how much / fee / reservation / bus / taxi / how far / how long / crowded / signal）。
4. 英語の「別の日の合図」（another day / other day / one more day / also plan Sunday / a plan for Sunday as well）と「日付の提案」（how about tomorrow? / can we change it to Sunday? / is tomorrow OK?）が日本語と同じ分岐になる。
5. LLM が `date_text` / `start_text` を渡さなかったときの控え（発話本文からの読み取り）が、日本語と同じ条件（プラン未表示か、聞き返し中）で英語にも効く。
6. 日本語の出力と評価値は変えない（golden テスト、64問 64/64、46問の各値）。固定プロンプト＋ツール定義は増やさない（6,393/6,400 トークン）。

**やらないこと**
- プロンプト・ツール定義の変更（予算が無い。LLM は「語句をそのまま渡す」既存の指示のまま）。
- 英語の自由文からの関心・同行者・体力の抽出の改善（LLM の既存の仕事）。
- データの文（体験名・施設名・受付時間・料金の注記）の英訳。
- 時間帯の切り替え（日本時間のまま。日本で使う）。
- 英語以外の言語の語句の解釈。

**やってはいけないこと（失敗の定義）**
- 日本語の解釈が1件でも変わる（「2時」が英語の規則に引きずられて変わる、など）。
- 英語の語句の解釈が「それらしい誤解」をする（"2 pm" を 2:00 に、"by 4 pm" を出発に、"Oct 25" を 10月25日以外に）。解けないときは解けないままにし、日本語と同じく「The plan did not change」ではなく、何が解けなかったかを伝える（§4.6）。
- 英語の事実語を広げすぎて、要望（"make the afternoon an onsen"）を質問扱いにする。

## 3. 制約

- 設計書 2026-10-17 §5.2–5.3 の規則（出発 9:00 以後、終了 min(17:00, 日の入り)、今日・明日は聞いてから、プラン後の検索は2回まで、別の日は合図があるときだけ新しい相談）はそのまま。
- `PlanContext` に言語を入れない。`plan()` は純粋関数のまま。
- 日本語の語句表と英語の語句表は**同じ関数**で読む（入口を分けない）。英語の表は日本語の表の横に足す。
- レイヤ規則（routers→usecases→crud→schemas）と既存テスト（backend 1901・frontend 315）はそのまま通る。
- 英語の判定は小文字化した NFKC 正規化文字列に対する決定的な正規表現。LLM に判断させない。

## 4. 決めたこと

### 4.1 日付（`planning/dates.py` の `find_date_phrases` / `parse_date_text` / `find_period`）
- 英語の語句を同じ関数に足す。返す形（語句, 日付）は同じ。英語の語句は小文字で照合する。
- 相対：today / tonight(=today) / tomorrow / the day after tomorrow / this weekend・the weekend（=次の土曜。日本語の「週末」と同じく**1日の日付**であり期間ではない）/ this Saturday・on Saturday・Saturday（今日を含む次のその曜日）/ next Saturday（今週のその曜日を飛ばした次。日本語の「来週の土曜」と同じ規則）/ in N days。
- 絶対：Oct 25 / October 25 / Oct. 25th / 25 Oct / 10/25（月/日の順。日本の表記と同じ）/ 2026-10-25。年の無い月日は日本語と同じく「今日以降の直近」。月の無い「25th」「the 25th」は**解かない**（未解決の語句として扱い、日付を聞き返す。日本語の「25日」だけと同じ。私の判断）。
- 期間（`find_period`）：this week / next week / this month / late October / early November は日本語の対応する語（今週・来週・今月・10月下旬・11月上旬）と同じ Period にする。the weekend は期間にしない（上のとおり日付）。
- 英語の語の照合は単語境界で行う（"noon" が "afternoon" に、"now" が "know" に当たらない）。英語の照合は空白を潰す前に行う。
- 日付チップの英語ラベルは計画6のまま（"Sat 10/25"）。

### 4.2 時刻（`planning/dates.py` の `parse_time_text`）
- `_CLOCK` の英語版を同じ関数に足す：数字は**目印があるときだけ**時刻とみなす。目印＝ am/pm（a.m./p.m. も）、`:MM`、o'clock、または直前の手がかり語（from / at / by / until / till / starting / leave / depart / back / return / finish / between … and）。目印の無い裸の数字（"2"、"We're 3 people"、"in 2 days"、"Oct 25" の 25）は時刻にしない（私の判断。聞き返しへの答えが裸の数字だけならチップで選んでもらい、§4.6 の1行を出す）。`noon`・`midday` は 12:00。am/pm が無く手がかり語だけの 1〜6（"from 2"）は午後（日本語の規則と同じ）。
- 出発の語：from / at / start(ing) at / leave at / depart at + 時刻 → 出発。語の無い時刻も出発（日本語と同じ）。
- 終了の語：by / until / till / back by / return by / finish by / be back at + 時刻 → 終了。
- 語句：now・right now → NOW、this morning・in the morning・early → 9:00、this afternoon・in the afternoon・after lunch → 13:00、from noon → 12:00（`noon` は 12:00。台帳の裁定 2026-10-18 T2）、until sunset・until dark・before dark・till evening・until evening → 終了＝日の入り。
- 範囲："9 am - 3 pm"、"from 9 to 3"、"between 1 and 4 pm"（右側に pm があれば左側も pm とみなす）。
- 英語の時刻の表の語は日本語の `_CLOCK` に先に食われないよう、英語の照合を先に、残りを日本語で照合する（"2 pm" の「2」が日本語の「2時」規則に当たらないことをテストで固定）。

### 4.3 事実の質問の合図（`plan_day.py` の `FACT_WORDS` / `_QUESTION`）
- `FACT_WORDS` に英語の語を足す：parking / toilet / restroom / bathroom / phone / contact / hours / open / opens / close / closes / closed / closing / until / fee / fees / price / cost / how much / how many / ticket / admission / fare / reservation / reserve / booking / book / shop / store / vending / water / shower / changing room / nursing / diaper / rental / rent / bus / taxi / train / timetable / schedule / altitude / elevation / distance / how far / how long / crowded / busy / signal / reception / cell / wifi。
- `_QUESTION` に英語を足す：`\?` はすでにある。what / when / where / which / how / is there / are there / do they / does it / can i / can we / could / should / tell me / let me know / i'd like to know / wondering。
- 誤判定の守り：要望の動詞（make / change / replace / swap / add / remove / instead / rather / prefer / want … to be）が主で事実語が目的語に無い文は要望のまま。具体的には、`_QUESTION` の英語は「文頭か句の先頭の疑問語」か `?` に限り、"I want to…" は含めない。テストで "make the afternoon an onsen" が質問にならないことを固定。
- `asks_about_shown_plan` の「日付の語句のある問い」も英語で同じ（"Is tomorrow sunny?" は質問）。

### 4.4 別の日の合図と日付の提案（`plan_day.py` の `_OTHER_DAY_CUE` / `_ADDITIVE_CUE` / `_DATE_PROPOSAL` / `_proposes_date`）
- `_OTHER_DAY_CUE` 英語：another day / other day / a different day / one more day / an extra day / a second day。
- `_ADDITIVE_CUE` 英語（`date_text` が別の日のときだけ）：also / as well / too / another plan / one more plan / a plan for … as well。
- `_DATE_PROPOSAL` 英語（表示中のプランがあり、英語の日付の語句を含む発話が「提案」か）：how about / what about / can we change / change (it) to / let's make it / let's do / instead / is … ok / would … work / switch to / move (it) to / make it / rather。裸の日付だけの発話（"Sunday?"）も提案。
- 判定の順番は日本語と同じ：`date_text` が明示されていれば組み直し（固定は外れる）、追加の合図があれば勧めだけ、質問の形なら質問。

### 4.5 発話本文からの読み取り（控え）
- `resolve_date` と `_apply_time_texts` の `date_from_text` / `time_from_text` の条件は変えない（プラン未表示か、聞き返し中のみ）。英語の語句表が増えることで、英語の打ち込みの答え（"Tomorrow", "from 2 pm"）が同じ経路で解ける。
- LLM が `date_text="tomorrow"` を渡したときも、同じ関数で解ける。

### 4.6 解けなかったときの伝え方（`plan_answer_text` と `Applied.dropped`）
- 出す条件（3つすべて。私の判断）：(1) そのターンで発話本文を読む状態だった（プラン未表示、または日付・時刻の聞き返し中。表示中のプランがあって本文を読まない状態では出さない）、(2) 発話に日付・時刻らしい語がある（英語：数字＋am/pm・`:MM`・o'clock、曜日名、month 名、today/tomorrow/weekend、裸の数字＋手がかり語、「25th」。日本語：N時・N月N日・曜日・N日）、(3) それが日付にも時刻にも解けず、しかも期間のチップ（「10月下旬」「late October」のような設計済みの聞き返し）にもならなかった。
- 出し方：英語の答えに1行**足す**："I couldn't read the date or time in your message. Please tap a chip or write it like 'tomorrow' or 'from 2 pm'."（辞書 `answer.unparsed_datetime`、ja は「日付や時刻の語句を読み取れませんでした。チップを押すか『明日』『14時から』のように書いてください」）。既存の「The plan did not change」はそのまま残す（置き換えない）。
- 日本語でも同じ規則で出す（挙動の対称性）。日本語の出力が変わるのは「読む状態で、解けない日付・時刻の語句があるとき」だけなので golden テスト（語句の無い入力）には影響せず、評価の回帰（64問・46問）で確かめる。※私の判断。

### 4.7 検索の経路（`chat_turn.py`）
- 変更なし。`asks_fact_beyond_plan` が英語で True になれば、既存の「プラン後の検索（2回まで）」が動く。英語の答えは既存の `language_block`（発話が英語のターンだけに付く）で英語になる。

### 4.8 確認（計画の Task として）
- 単体：英語の語句表の各語（§4.1–4.4）のテスト、日本語の既存テストはそのまま。「"2 pm" ≠ 2:00」「"by 4 pm" は終了」「"make the afternoon an onsen" は要望」を固定。
- 統合：fake LLM で英語の一連（"I want to go on a trip tomorrow…" → need_time → "from 2 pm" → プラン → "make the afternoon an onsen" → 組み直し → "what time does Apon Nishihama close?" → 質問・検索 → "another day as well" → 勧め）。
- 実機：英語の §9 を録画の台本の順で Playwright（390×844）で通し、日本語の §9 も再確認。評価の回帰（64問・46問）に後退なし。
- 文書：docs/21 §21.7（計画7）、§21.6 の英語の制限一覧の更新、docs/04 の `date_text`/`start_text` の説明に英語の例を1つ。

## 5. 作り手に任せること
- 正規表現の具体的な形と、英語の語の並び（上の語は最小集合。意味を変えずに足してよい）。
- 英語の照合を先にする実装の仕方（前処理で英語の時刻を「＿」で潰すか、関数を分けるか）。
- テストの置き場（`test_planning_time.py` / `test_plan_day.py` / `test_chat_plan.py` への追記か新規ファイルか）。
- `answer.unparsed_datetime` を出す判定の閾値（「日付・時刻らしい語がある」の定義）。

## 6. 録画の台本（英語。確認の基準）
1. "I want to go on a trip tomorrow, please make a plan." → 英語の時刻の聞き返し（From 9 am / From 1 pm / 2 pm / 3 pm）。
2. "From 2 pm." → 明日 14:00 出発の英語のプラン。
3. "Make the afternoon an onsen." → 組み直し（変化の1行つき）。
4. "What time does Apon Nishihama close?" → 組み直さず、検索して英語で答える（出典つき）。
5. "Could you also make a plan for Sunday?" → 勧め（Start a new conversation …）。
6. 登録 → My plans → ルート（道の駅から）→ ログアウト → ログイン。
