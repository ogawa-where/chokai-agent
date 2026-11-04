# 会話型・LLM アシスタントの設計指針と実証知見（鳥海 日帰りプランアプリ監査用）

調査日: 2026-11-04。各項目の出典は本文を直接取得して確認したものを「確認済」、検索結果の要約のみ・本文未取得のものを「要確認」と記す。
想定: 390px のスマホ、初めて AI を使う観光客、チャット + プランカード + 地図、ChatGPT との比較研究。

## A. 初回体験・オンボーディング（何ができるか）

1. **新規ユーザーは AI の能力が分からず、Bot 自身に聞く。誤答が理解を壊す** — NN/g「New AI Users Onboarding」(Liu, 2024-03-29) 確認済 https://www.nngroup.com/articles/new-ai-users-onboarding/
   - 監査: 最初の画面で「何ができるアプリか」が 1 文で分かるか？ 「何ができる？」と聞かれたとき正確に答えられるか？
2. **長いチュートリアル、早すぎる使い方のコツ、広告に見えるポップアップは読み飛ばされる。文脈の中で出す** — 同上
   - 監査: 初回に長い説明やモーダルを出していないか？ 説明は機能に初めて触れた瞬間に出るか？
3. **ニッチで具体的すぎる例文は無視され、広い例（「文章を作って」程度）の方が使われる** — 同上
   - 監査: 例文・開始チップは「日帰りで鳥海を回りたい」程度に広く、誰にでも当てはまるか？
4. **プロンプト提案（使い道の提案・オートコンプリート・フォローアップ）は新規ユーザーの発見性と学習に重要。置き場所が悪い・的外れだと無視される** — NN/g「Prompt Suggestions」(Moran & Neusesser, 2025-04-25) 確認済 https://www.nngroup.com/articles/prompt-suggestions/
   - 監査: 提案チップは入力欄の近く、または回答の直下にあり、直前の文脈に合っているか？
5. **入力欄の周りの UI（prompt controls）は、能力の発見、着想、範囲の限定、フォローアップ支援の 4 用途。アイコンにはラベル、名前は明快に、機能ごとにグループ化、慣習に従う** — NN/g「Prompt Controls in GenAI Chatbots」(Liu, 2024-08-02) 確認済 https://www.nngroup.com/articles/prompt-controls-genai/
   - 監査: ボタン・アイコンにラベルがあり、独自の呼び名（「おまかせ」等）が何をするか自明か？ 関連操作はまとまっているか？
6. **Microsoft HAX G1「システムができることを明確にする」/ G2「どの程度できるかを明確にする」** — Amershi et al., CHI 2019、18 項目の題名は HAX Toolkit で確認済 https://www.microsoft.com/en-us/haxtoolkit/library/ （論文 https://www.microsoft.com/en-us/research/publication/guidelines-for-human-ai-interaction/）
   - 監査: 「日帰りのみ・鳥海エリアのみ・宿泊は扱わない」など対応範囲と限界を最初に明示しているか？
7. **Google PAIR「メンタルモデル」: 期待のずれは不満・誤用・離脱の原因。過大な約束（AI の魔法）をしない** — People + AI Guidebook (2019、生成 AI 向けに更新) 要確認（PDF 本文は取得不可、二次要約）https://pair.withgoogle.com/guidebook/ ／ https://medium.com/people-ai-research/updating-the-people-ai-guidebook-in-the-age-of-generative-ai-cace6c846db4
   - 監査: 「AI が最適なプランを作る」のような過大表現はないか？ 提案は「案」であり確認が必要と伝わるか？
8. **名称・説明文で何をするツールか伝える** — NN/g New AI Users Onboarding（同上）
   - 監査: アプリ名・タグラインだけで鳥海の日帰り計画用と分かるか？

## B. 入力: 自由記述 vs 選択肢（ハイブリッド）

9. **「articulation barrier」: 多くの人は必要なことを文章で明確に書けない。プロンプトの補助（スタイル、書き換え、関連プロンプト、ビルダー、パラメータ化）で緩和する** — Nielsen「Prompt Augmentation」(2025)、「The Articulation Barrier」要確認（検索要約のみ）https://jakobnielsenphd.substack.com/p/prompt-augmentation
   - 監査: 白紙の入力欄だけに頼らず、季節・同行者・移動手段などを選択で拾えるか？
10. **ユーザーは出力の構成を自分で指定するが、多くは一度失敗した後。GUI 部品を足すハイブリッド UI を推奨。要件は先に聞く** — NN/g「Response Outlining with Generative-AI Chatbots」(Mugunthan, 2024-02-02) 確認済 https://www.nngroup.com/articles/response-outlining/
    - 監査: 情報不足のまま案を出さず、欠けている条件（出発地・時間・同行者）を先に聞いているか？
11. **「検索クエリ型」（数語だけ）は初心者の兆候。曖昧な入力には聞き返しと「ピンポイント」な例を返す。6 種の会話型（検索・絞り込み・探索・彫刻・拡張・ピンポイント）** — NN/g「The 6 Types of Conversations with Generative AI」(2023-11-10、425 会話の日記調査) 確認済 https://www.nngroup.com/articles/ai-conversation-types/
    - 監査: 「紅葉」「温泉」だけの入力でも破綻せず、1 問の聞き返しで具体化できるか？
12. **会話の長さは成功指標ではない（平均 3.6 プロンプト、役立ち度・信頼度と相関なし）** — 同上
    - 監査: 質問数を増やすこと自体を目的にしていないか？ 少ない往復でプランに到達できるか？
13. **ボタン（選択肢）型チャットは自由記述型より温かさ・有能さ・満足度・利用意向が高かった（カスタマーサービス、オンライン実験）。ただし自由記述は柔軟で主導権を感じさせる** — Int. J. Human–Computer Interaction (2024) 確認済（検索要約）https://www.tandfonline.com/doi/full/10.1080/10447318.2024.2351707 ／ 2022 年の実験: https://www.sciencedirect.com/science/article/pii/S1071581922000179
    - 監査: 選択肢で答えられる質問は選択肢にし、自由記述の逃げ道（「その他」「自分で書く」）も残しているか？
14. **フォローアップ提案が最も有用（会話文脈に合わせて生成されるため）** — NN/g Prompt Suggestions（上記）
    - 監査: 回答のたびに「次にできること」が 2〜3 個、文脈に応じて出るか？（定型の固定チップではないか）

## C. 返答の長さ・読みやすさ・「AI らしさ」

15. **ユーザーは簡潔で具体的、かつ文脈を踏まえた回答を期待する** — NN/g「Information Foraging with Generative AI: A Study of 3 Chatbots」要確認（URL 未取得、題名と要約は研究ガイドから）https://www.nngroup.com/articles/ai-functionality-study-guide/
    - 監査: 1 回の返答は 390px 画面で 1〜2 スクロール以内か？ 要点が冒頭 1〜2 行にあるか？
16. **「accordion editing」: 長さを伸縮させ続ける行動が多い。応答を部品に分け、一部だけ直せるようにする** — NN/g「Accordion Editing and Apple Picking」(Gibbons, Mugunthan, Nielsen, 2023-09-24) 確認済 https://www.nngroup.com/articles/accordion-editing-apple-picking/
    - 監査: 長文を丸ごと読ませず、プランをカード（時刻・場所・理由）に分けて、1 件単位で差し替えられるか？
17. **「apple picking」: 以前の回答の一部を指して修正・参照したいが、UI にその手段がない。段落や手順に番号を付けると参照しやすい** — 同上
    - 監査: 「この 2 番目を変えて」と言わなくても、カードの「これを変える」ボタンで対象を指せるか？
18. **擬人化・過剰な温かさ・前置きは情報を増やさず、信頼と正確さを損なうことがある。UI 文言は中立に、場面の重さに合わせる。「考え中」など擬人的語にも注意** — NN/g「Humanizing AI Is a Trap」(2026-01-09) 確認済 https://www.nngroup.com/articles/humanizing-ai/
    - 監査: 「素敵ですね！」のような前置きや絵文字が本題を遅らせていないか？ 一方でアプリ全体の語り口は一貫しているか？（研究の好みは「暖かさ」。引用は参考として）
19. **使い慣れた UI の規約に従う。非標準の操作は混乱を招く。エラーは操作の近くに出す** — NN/g Prompt Controls（上記）
    - 監査: 送信・戻る・再生成・コピーなどが LINE や ChatGPT と同じ位置・見た目で、初見でも迷わないか？
20. **生成 AI 向け情報行動: 複雑な問いは AI、重要な事実（営業時間・料金・運行）は従来の検索に戻る** — NN/g「GenAI for Complex Questions, Search for Critical Facts」(2026-02) 要確認（題名のみ）https://www.nngroup.com/articles/ai-functionality-study-guide/
    - 監査: 営業時間・休館日・バス時刻・冬季閉鎖などの事実は、出典付きで確認可能な形で出しているか？

## D. 信頼・説明・誤り

21. **HAX G11「なぜそうしたかを明確にする」** — Amershi et al. 2019（上記）
    - 監査: 各スポットに「なぜこの人に勧めるか」が 1 行で付いているか？ 嗜好のどの回答が効いたか分かるか？
22. **HAX G10「迷ったら範囲を絞る」/ G9「効率的に訂正できる」/ G8「効率的に退けられる」** — 同上
    - 監査: 的外れな案を 1 タップで外せるか？ 迷うときは広げず確認の 1 問に絞っているか？
23. **幻覚: 自信ありげな誤り。汎用の「間違うことがあります」表示は無視される。関連する瞬間に警告し、「確かではありませんが」と一人称で不確実性を言う。Low/Medium/High の分類ラベルが数値より安全** — NN/g「AI Hallucinations: What Designers Need to Know」(Laubheimer, 2025-02-07) 確認済 https://www.nngroup.com/articles/ai-hallucinations/
    - 監査: 営業時間や運行などが不確かな箇所に、その場で「要確認」の印があるか？ 画面隅の汎用免責だけになっていないか？
24. **出典は検証を促すが、かえって警戒を下げる後光効果もある。引用箇所への深いリンクやプレビューを付ける** — 同上、および NN/g「AI Chatbots Discourage Error Checking」(Samsonov, 2025-05-16) 確認済 https://www.nngroup.com/articles/ai-chatbots-discourage-error-checking/
    - 監査: 出典（ⓘ）から根拠の該当箇所まで 1〜2 タップで届くか？ 出典があるだけで安心させる作りになっていないか？
25. **整った文面・体裁が権威に見え、確認されない。回答の一部を選んで問い返せるようにし、フォローアップで確認を促す（確度・代替案・出典）** — 同上
    - 監査: 「この時間で本当に回れる？」と問い返す導線があるか？ 次の提案に確認用の質問が含まれるか？
26. **PAIR「説明可能性と信頼」: 最大の信頼ではなく較正された信頼を目指す。確信度を出すか、いつ出すかを決める** — People + AI Guidebook 要確認（二次要約）https://pair.withgoogle.com/guidebook/
    - 監査: 移動時間や滞在時間の見積りが推定値であることを、数字の出し方（約・目安）で示しているか？
27. **PAIR「エラーと穏やかな失敗」: 誤りは学習機会。ユーザーにとっての誤りを定義し、必要なら非 AI の手段に切り替える** — People + AI Guidebook 要確認（二次要約）https://pair.withgoogle.com/chapter/People%20+%20AI%20Guidebook%20-%20Errors%20+%20Graceful%20Failure.pdf
    - 監査: AI が失敗・タイムアウトしたとき、原因と次の一手（再試行・条件変更・地図だけ見る）を 1 画面で示すか？
28. **迎合（sycophancy）: チャットボットは正確さより喜ばせを優先しがち** — NN/g「Sycophancy in Generative-AI Chatbots」要確認（題名のみ）https://www.nngroup.com/articles/ai-functionality-study-guide/
    - 監査: 実現不能な希望（冬季閉鎖の道、日帰り不可の距離）に「できます」と答えず、理由とともに代案を出すか？

## E. 待ち時間・進捗

29. **応答時間の 3 限界: 0.1 秒（即時）、1 秒（流れが切れない。超えたら動作中の表示）、10 秒（注意の限界。超えたら終了見込みを示す）。総量不明なら処理した項目を列挙、最後の手段が回転表示** — NN/g「Response Times: The 3 Important Limits」(1993、2014 年更新) 確認済 https://www.nngroup.com/articles/response-times-3-important-limits/
    - 監査: 送信から 1 秒以内に何らかの反応があるか？ 10 秒を超える生成で、何をしているかを具体的に（例: 「道の閉鎖情報を確認中」）見せているか？
30. **待ち表示は不確かさに効く: 残り時間表示は経過時間表示より苛立ちが大きく、表示なしは待ちを長く・曖昧に感じさせた。ただし後続課題の成績は変わらなかった（N=425、CHI 2026）** — Counting the Wait (arXiv 2602.04138) 確認済 https://arxiv.org/abs/2602.04138
    - 監査: 「あと 30 秒」のような約束的カウントダウンではなく、経過または段階表示にしているか？ 無表示の待ちがないか？
31. **LLM の応答遅延: 2 秒より 9〜20 秒の方が「よく考えた」「有用」と評価されたが、待ちに気づく割合は 27%→66%→82% に増え、長すぎると信頼性への不安も生じた。信頼・期待ギャップには有意差なし（N=240、GPT-4o、CHI 2026）** — Tan et al., arXiv 2604.06183 確認済 https://arxiv.org/html/2604.06183v1
    - 監査: 速さだけを追わず、待たせる場合は理由が見えているか？（遅延は「調整できる設計変数」）
32. **ストリーミングは主に知覚上の効果。最初のトークンまでは空白が残る。装飾的な文字アニメや偽の遅延は逆効果と実務者は述べる** — 実務者ブログ 要確認（査読なし）https://tianpan.co/blog/2026-04-20-latency-perception-gap-ai-interfaces
    - 監査: 構造化プラン（カード）を生成する場合、全体が完成するまで空白にせず、段階的に出すか骨組み表示を使っているか？
33. **労働の錯覚: 作業の過程が見えると、同じ結果でも価値が高く感じられ、即時の結果より長い待ちが好まれることがある（旅行検索を含む実験）** — Buell & Norton, Management Science 2011 確認済（検索要約）https://ideas.repec.org/a/inm/ormnsc/v57y2011i9p1564-1579.html
    - 監査: 待ち表示は実際の処理（候補探索・移動時間計算）を反映しているか？ 見せかけだけの演出になっていないか？
34. **待ちを説明すると信頼に影響する** — Explaining the Wait (ACM, 2024) 要確認（本文取得不可）https://dl.acm.org/doi/fullHtml/10.1145/3640794.3665550
    - 監査: 順番待ち・混雑時に、現在の状況と見込みを短い文で伝えているか？

## F. 修正・版・比較（Canvas / Artifacts の考え方）

35. **ほぼ全員が複数回の反復を要し、AI は意図を推測しがち。長いチャットでは過去版の追跡と比較が困難。直接編集と部品単位の再生成が推奨** — NN/g Accordion Editing and Apple Picking（上記）
    - 監査: 1 部分の変更で全体を作り直さず、変更箇所だけ更新して「何が変わったか」の 1 行を示すか？
36. **ChatGPT Canvas は選択部分のみ書き換え、版履歴と戻るで安心して試せる。Artifacts は全体再生成が中心だったが選択編集が追加されたとされる** — 製品比較ブログ（逸話レベル、要確認）https://www.mindstudio.ai/blog/claude-on-demand-generative-ui-vs-canvas-artifacts
    - 監査: 直前の案に戻せるか？ 「別の案」を出しても元の案が残り、並べて比べられるか？
37. **実験では編集・再生成の使用は稀（5.4%、6.7%）。多くはプロンプトを追加する** — Tan et al. 2604.06183（上記）確認済
    - 監査: 編集・再生成のボタンに頼らず、自然な言葉の追加（「もう少し歩かない案に」）だけで修正が通るか？
38. **HAX G16「操作の結果を伝える」/ G17「全体の制御」/ G14「慎重に更新・適応」/ G18「変化を知らせる」** — Amershi et al. 2019
    - 監査: 項目を外すと時間・順序がどう変わるか事前に分かるか？ 条件を変えて案を組み直したとき、変更点を知らせるか？
39. **HAX G12「直近のやり取りを覚える」/ G13「行動から学ぶ」/ G15「細かなフィードバックを促す」** — 同上
    - 監査: 一度答えた条件を二度聞かないか？ 「この場所は不要」を 1 タップで伝え、以降に反映されるか？
40. **HAX G3/G4「文脈に合う時機・情報」/ G5「社会規範に合わせる」** — 同上
    - 監査: 天候・日没・バス最終便など、日帰り当日の文脈に合う情報を、必要な時点で出しているか？ 丁寧さの水準が観光案内として自然か？

## 監査で優先して見る 5 点（要約）
- 初回画面の説明と広い開始チップ（A1〜A4）
- 欠けた条件は先に聞く + 選択肢と自由記述の併用（B10, B13）
- 不確かな事実（営業時間・運行）をその場で示す + 根拠への近道（D23〜D24）
- 1 秒以内の反応と具体的な進捗表示、無表示の待ちをなくす（E29〜E30）
- 部分修正・版の保持・変更点の明示（F35〜F36）

## 調査の限界
- PAIR Guidebook の PDF 本文と HAX の論文本文は取得できず、一部は題名と二次要約に基づく。
- NN/g の 2026 年の記事の一部（Information Foraging、GenAI for Complex Questions、Sycophancy）は URL 未確認で、題名のみ。
- 「選択肢 vs 自由記述」はカスタマーサービスの実験で、旅行計画での直接比較は見つからなかった。日本の初心者向けチャット UI に関する実証研究も見つからなかった。
- Canvas/Artifacts の比較は製品ブログ由来で逸話的。
