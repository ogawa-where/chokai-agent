# モバイル UI・地図/行程 UI・アクセシビリティ監査ブリーフ（390px、日本語、日帰りプラン）

検証区分: 【確認】=今回 URL を取得して本文を確認 / 【既知】=公開仕様の記憶に基づく（URL は一次情報、数値は監査前に再確認推奨）/ 【未確認】=検索で裏が取れなかった。
注意: Baymard の地図×リスト知見は有料部分で取得できず、Wanderlog/Mindtrip の teardown 記事は検索で見つからなかった（下記 D 節は NN/g と一般原則が中心）。

## A. WCAG 2.2（https://www.w3.org/TR/WCAG22/ 、2023 勧告）
1. 【確認】2.5.8 Target Size (Minimum) AA: ポインタ対象は 24×24 CSS px 以上。例外は、間隔（24px 円が他対象と重ならない）、同等機能、文中インライン、UA 制御、必須。https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html
   - 監査: ピン、チップの×、シートの閉じる、地図ズームが 24px 以上か。隣接ピンは間隔例外を満たすか。
2. 【既知】2.5.5 Target Size (Enhanced) AAA は 44×44 CSS px。https://www.w3.org/TR/WCAG22/#target-size-enhanced
   - 監査: 主要操作（送信、マイク、行程カード、保存、サイドバー項目）は 44px 以上か。
3. 【確認】1.4.3 コントラスト AA: 通常文字 4.5:1、大きい文字 3:1。https://www.w3.org/TR/WCAG22/#contrast-minimum
   - 監査: 暖色系の淡い文字（時刻ラベル、注記、プレースホルダ、出典）が 4.5:1 か。写真上の文字を含む。ダークモードでも測ったか。
4. 【確認】1.4.11 非テキストのコントラスト AA: UI 部品と必須のグラフィックは隣接色に対し 3:1。https://www.w3.org/TR/WCAG22/#non-text-contrast
   - 監査: 入力欄の枠、チップの縁、番号ピンと地図タイル、ルート線が 3:1 以上か。
5. 【確認】1.4.10 Reflow AA: 320 CSS px 幅で 2 次元スクロールなし。https://www.w3.org/TR/WCAG22/#reflow
   - 監査: 320px 幅と 400% 拡大で行程カード、チップ列、シートが横スクロール・欠落なしか（地図は例外）。
6. 【既知】1.4.12 Text Spacing AA: 行間 1.5 倍、段落間 2 倍、字間 0.12em、語間 0.16em で内容が欠けない。https://www.w3.org/TR/WCAG22/#text-spacing
   - 監査: 文字間隔を上書きしても固定高カードで文字が切れないか。
7. 【確認】2.4.11 Focus Not Obscured (Minimum) AA: フォーカス中の部品が作者提供の内容で完全には隠れない。https://www.w3.org/TR/WCAG22/#focus-not-obscured-minimum
   - 監査: 固定の入力バーや下部シートが、フォーカス中のカードやチップを覆わないか。キーボード表示時もか。
8. 【確認】2.4.13 Focus Appearance AAA: フォーカス指標は 2 CSS px 太さの外周相当面積以上、非フォーカス時との差が 3:1。https://www.w3.org/TR/WCAG22/#focus-appearance
   - 監査: :focus-visible のリングは全部品で明確か（outline:none を残していないか）。
9. 【確認】2.3.3 Animation from Interactions AAA: 操作で起きるモーションは無効化できる。加えて prefers-reduced-motion を尊重する（2.2.2 とも関連）。https://www.w3.org/TR/WCAG22/#animation-from-interactions
   - 監査: ブナの木、シートのスプリング、地図の flyTo、ストリーミングが reduced-motion で止まるか。
10. 【既知】4.1.3 Status Messages AA: フォーカス移動なしで支援技術へ状況を通知（role=status / aria-live）。https://www.w3.org/TR/WCAG22/#status-messages
   - 監査: 「組み直し中」「順番待ち」「保存しました」「録音中」「エラー」が live region で読み上げられるか。ストリーミング応答で冗長になっていないか。
11. 【既知】3.2.6 Consistent Help A: ヘルプ導線は複数ページで同じ相対位置。https://www.w3.org/TR/WCAG22/#consistent-help
   - 監査: ヘルプ、フィードバック、問い合わせの位置が会話画面、プラン画面、サイドバーで一貫しているか。
12. 【既知】2.5.7 Dragging Movements AA: ドラッグ操作には単一ポインタの代替手段が必要。https://www.w3.org/TR/WCAG22/#dragging-movements
   - 監査: シートのドラッグ、行程の並べ替え、地図パンに、ボタン、タップの代替があるか。
13. 【既知】2.5.1 Pointer Gestures A（複雑なジェスチャーに単純な代替）、2.5.2 Pointer Cancellation A。https://www.w3.org/TR/WCAG22/#pointer-gestures
   - 監査: ピンチ、2 本指ドラッグ頼みの操作がないか。タップは up イベントで確定するか。
14. 【既知】1.3.4 Orientation AA、1.4.4 Resize Text AA（200%）、1.4.13 Content on Hover or Focus。https://www.w3.org/TR/WCAG22/#orientation
   - 監査: 横向き固定になっていないか。200% 文字拡大で崩れないか。ピンのツールチップは消せて、ホバーでき、持続するか。

## B. Apple HIG / Material Design 3
15. 【既知】Apple HIG: タッチ対象は最小 44×44 pt。https://developer.apple.com/design/human-interface-guidelines/accessibility
   - 監査: 親指到達域の下部バー、アイコンのみのボタンが 44px 以上か。
16. 【既知】Material: 最小タッチ対象 48×48 dp、隣接対象の間隔は 8dp 目安。https://m3.material.io/foundations/designing/structure ／ https://support.google.com/accessibility/android/answer/7101858
   - 監査: チップ列や行程カード内の複数ボタンが 8px 前後の間隔を保っているか。
17. 【確認（間接）】M3 のドラッグハンドルは 48dp 以上の領域が必要（Android 実装ドキュメント）。モーダルは scrim 付きで背景操作不可、スタンダードは背景と併用。https://m3.material.io/components/bottom-sheets/guidelines ／ https://github.com/material-components/material-components-android/blob/master/docs/components/BottomSheet.md
   - 監査: 地図＋行程のシートは「地図を見ながら操作する」ためスタンダード型か。ハンドルの当たり判定は 44〜48px か、ボタンでも開閉できるか。
18. 【既知】HIG: シートは複数 detent（中、大）、粒状ハンドル、ジェスチャーと閉じるボタン併用、地図アプリは下部シート＋ピン選択。https://developer.apple.com/design/human-interface-guidelines/sheets
   - 監査: シートに 2〜3 段の高さがあり、最小化時も地図が 4 割以上見えるか。戻る/閉じるの明示手段があるか。
19. 【既知】HIG Maps: 注釈（ピン）は意味のある色/記号、選択時は強調とコールアウト、地図データの出典表示を隠さない。https://developer.apple.com/design/human-interface-guidelines/maps
   - 監査: 選択中のピンが大きさと色で変わり、リストの対応カードと同期するか。
20. 【既知】HIG: セーフエリアを尊重（ホームインジケータ、ノッチ）。Web では env(safe-area-inset-*) と viewport-fit=cover。https://developer.apple.com/design/human-interface-guidelines/layout
   - 監査: 下部入力バー、シート、FAB が iPhone のホームバーに被らないか。100vh ではなく dvh を使っているか。
21. 【既知】HIG Dark Mode: 純黒背景と純白文字の組み合わせより階層的な色、意味色の再調整、コントラスト確保。https://developer.apple.com/design/human-interface-guidelines/dark-mode
   - 監査: ダークでも地図タイルとピンの視認性、写真上の文字、アクセント色が保たれるか。
22. 【既知】HIG Typography: iOS 本文の既定 17pt、最小 11pt、Dynamic Type 対応。https://developer.apple.com/design/human-interface-guidelines/typography
   - 監査: 本文 16px 以上、補助でも 12px 未満がないか。iOS で入力欄 16px 未満によるズーム発生がないか。

## C. 地図 UX
23. 【確認】NN/g: モバイルでは一覧をまず見せ、地図は切替で。地図を画面下部に置くと、スクロール開始のスワイプが地図のパンに化ける。地図の左右に余白を設け、「地図を隠す」手段を用意。https://www.nngroup.com/articles/mobile-maps-locations/
   - 監査: ページ縦スクロール中に埋め込み地図が指を奪わないか。地図を畳める/切替できるか。
24. 【確認】NN/g: ピンが密だとタップしづらい。縮尺を調整する。数字付きクラスタが展開して混在する方式は「実装すべきでない」と明記。同上URL。
   - 監査: 日帰り 5〜8 地点ならクラスタ不要。重なるピンは fitBounds と近接時のずらし/ジッターで対処しているか。
25. 【既知】番号ピンと行程の連動: 地図上の番号＝リストの順番。ピンタップでカードへスクロール、カードタップでピンを強調して中心へ（TripIt の地図表示は下部カルーセルとピンを連動）。https://www.tripit.com/web/blog/news-culture/plot-course-tripit-new-map-view-feature （2012 年の旅行日記アプリのヒューリスティック評価でも「ピンを押してもリストに反応しない」が指摘された。一次性は低い）
   - 監査: 番号は時系列順で、昼食、休憩を含めて欠番/重複がないか。双方向の強調があるか。
26. 【既知】ルート表示: 線は地図タイルと 3:1 以上、番号順に矢印/方向、徒歩/車の区別、全体が入る fitBounds（下部シート分のパディング込み）。MapLibre fitBounds padding: https://maplibre.org/maplibre-gl-js/docs/API/type-aliases/FitBoundsOptions/ ／ Leaflet: https://leafletjs.com/reference.html#fitbounds-options
   - 監査: シートで隠れる領域を除いた可視領域にルート全体が収まるか。直線で結んだだけの線を道路ルートと誤認させていないか。
27. 【確認】OSM 帰属: 「OpenStreetMap」を明示しライセンス（ODbL）を示す。openstreetmap.org/copyright へのリンク、隅に表示、可読性（WCAG 推奨）。操作後・5 秒後に畳んでもよいが、(i) などで容易に辿れること。https://osmfoundation.org/wiki/Licence/Attribution_Guidelines
   - 監査: 帰属が下部シートや入力バーの裏に隠れていないか。コントラストとタップ可能性は十分か。
28. 【既知】OpenFreeMap: 無料利用だが、画面に OpenFreeMap、OpenMapTiles、OpenStreetMap contributors の帰属表示が必要。https://openfreemap.org/quick_start/ ／ OpenMapTiles: https://openmaptiles.org/docs/website/openmaptiles-license/
   - 監査: MapLibre/Leaflet の attributionControl が有効で、スタイル由来の全帰属が出ているか。独自タイルなら同様に。
29. 【既知】Google Maps / Apple Maps のパターン: 地図が主、下部シート 3 段（ピーク、中、全高）、選択で地図中心移動。https://developer.apple.com/design/human-interface-guidelines/maps
   - 監査: 行程シートを引き上げた状態でも地図の現在地点が分かるか（ミニ地図、現在カードの強調）。
30. 【既知】地図の a11y: 地図は WCAG 上キーボード操作可能、かつ内容の等価な代替（行程リスト）が必要。https://www.w3.org/WAI/WCAG22/Understanding/non-text-content.html
   - 監査: ピンにテキスト代替（番号＋地名）があり、地図なしでも全情報がリストで得られるか。キーボードでピンに到達できるか。

## D. 行程/タイムライン UI
31. 【確認（間接）】NN/g: 一覧の方が 1 画面の情報量が多く選びやすい。地図は補助。https://www.nngroup.com/articles/mobile-maps-locations/
   - 監査: 行程は時刻順の縦タイムライン（時刻の列＋カード）で、地図なしで完結するか。
32. 【既知】カード密度: 1 カードに「時刻・名称・ひとこと・所要/移動」までを一次情報に、詳細は畳む。Baymard も一覧項目の情報量とタップ領域の明確さを論じる（有料部分は未取得）。https://baymard.com/mcommerce-usability/benchmark/mobile-page-types/product-list
   - 監査: 1 画面に何件のカードが見えるか。カード全体と内部ボタンのタップ領域が混同されないか。
33. 【既知】時刻ラベル: 24 時間表記、開始〜終了、移動時間は行間の注記にして、カード本体と区別（近年の旅行アプリの共通パターン。Wanderlog、TripIt の公式画面で確認可能）。https://wanderlog.com/ ／ https://www.tripit.com/
   - 監査: 時刻が等幅数字で揃い、昼食と移動の違いが一目で分かるか。
34. 【既知】「今日確認すること」: 営業日、天候、交通規制、熊/路面など安全情報は目立つが怖がらせない。色だけに頼らずアイコン＋文言（WCAG 1.4.1）。https://www.w3.org/TR/WCAG22/#use-of-color
   - 監査: 注意書きは行程の先頭か該当カードの近くにあり、読み飛ばされにくいか。不確実な情報に更新日/出典があるか。
35. 【既知】画像: 遅延読込、固定アスペクト比（レイアウトシフト回避）、代替テキスト、枚数を絞る。https://web.dev/articles/cls
   - 監査: 画像失敗時にカードが崩れないか。装飾画像の alt が空か。

## E. 日本語タイポグラフィ/入力
36. 【既知】本文は 14px 以上（推奨 16px）、行間 1.6〜1.8、1 行は全角 30〜40 字程度（390px 幅では約 20〜24 字）。JLReq: https://www.w3.org/TR/jlreq/ ／ 日本語のウェブアクセシビリティ参考: https://waic.jp/
   - 監査: 注記・出典が 12px 未満になっていないか。行間は日本語向けか。
37. 【確認（間接）】禁則処理は JLReq（行頭禁則/行末禁則）。CSS: line-break: strict、word-break: auto-phrase（Chromium 119+）、text-wrap: pretty/balance。https://www.w3.org/TR/jlreq/ ／ https://developer.mozilla.org/en-US/docs/Web/CSS/word-break
   - 監査: 見出しや短文で 1 文字だけの孤立行、句読点・閉じ括弧の行頭がないか。word-break: break-all を使っていないか。
38. 【既知】Latin 用の letter-spacing/uppercase/斜体は日本語に不適。太字は可読性を下げるので控えめに。日本語フォントは system の和文（Hiragino、Noto Sans JP）。https://www.w3.org/International/articles/
   - 監査: 欧文用スタイルを和文に当てていないか。フォント fallback が指定されているか。
39. 【確認（間接）】IME 変換確定の Enter で送信されない: keydown で event.isComposing を見る。Safari では compositionend が先に来るため keyCode 229 も併用。https://developer.mozilla.org/en-US/docs/Web/API/KeyboardEvent/isComposing
   - 監査: iOS Safari、Chrome、Android Gboard で日本語変換確定の Enter が誤送信しないか。送信は Enter か Ctrl/Cmd+Enter か、モバイルでは改行を許すか。
40. 【既知】プレースホルダはラベルの代替にならない（WCAG 3.3.2、1.4.3 で低コントラストになりがち）。入力欄には永続ラベル/aria-label。https://www.w3.org/WAI/tutorials/forms/instructions/#placeholder-text
   - 監査: 入力欄のプレースホルダ例文が 4.5:1 か。入力開始後も何を聞かれているか分かるか。
41. 【既知】入力欄は font-size 16px 以上（iOS の自動ズーム防止）、enterkeyhint、autocomplete、inputmode の適正化。https://developer.mozilla.org/en-US/docs/Web/HTML/Global_attributes/enterkeyhint
   - 監査: iOS で入力フォーカス時にズームしないか。キーボード表示時に入力バーが隠れない（visualViewport 対応）か。

## F. 音声入力
42. 【確認】Web Speech API 仕様: 明示的で十分な同意（ボタン操作か許可プロンプト）が前提、録音中は明確な表示が必須（ページが偽装できない）。https://webaudio.github.io/web-speech-api/ ／ https://wicg.github.io/speech-api/
   - 監査: マイクを押して初めて許可を求めるか（初回表示で要求しない）。録音中の状態が色、アイコン、文言で分かるか。
43. 【既知】聞き取り中のフィードバック: 暫定結果（interim）の即時表示、音量/波形、停止ボタン、無音タイムアウト。エラー種別（not-allowed, no-speech, audio-capture, network, language-not-supported）を人の言葉に変える。https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognitionErrorEvent/error
   - 監査: 許可拒否、無音、通信失敗それぞれで再試行、設定への案内、文字入力への退避があるか。ja-JP を指定しているか。
44. 【既知】音声は補助。結果は送信前に編集できる。iOS Safari の SpeechRecognition は挙動差が大きいので機能検出し、非対応時はボタンを出さない。https://caniuse.com/speech-recognition
   - 監査: 非対応ブラウザでボタンが無反応にならないか。認識結果が自動送信されず確認できるか。
45. 【既知】マイクボタンは aria-pressed か状態名のラベル（「音声入力を開始/停止」）、録音状態は aria-live で通知（4.1.3）。https://www.w3.org/WAI/ARIA/apg/patterns/button/
   - 監査: スクリーンリーダーで録音の開始/終了が分かるか。

## G. チップ、サイドバー、シート（横断）
46. 【既知】モーダルシート/サイドバーのフォーカス管理: 開くときフォーカス移動、Esc で閉じる、閉じたら呼び出し元に戻す、背景は inert。https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/
   - 監査: サイドバーとシートでフォーカストラップ、Esc、スワイプ以外の閉じる手段があるか。背景が読み上げられないか。
47. 【既知】条件チップは toggle button（aria-pressed）か listbox として状態が分かること。選択状態は色だけでなくチェック/形でも示す（1.4.1）。https://www.w3.org/WAI/ARIA/apg/patterns/button/
   - 監査: 選択/未選択が色以外でも分かるか。チップ列の横スクロールに端のヒント（切れ見え）があるか。
48. 【既知】サイドバーの会話/保存プラン一覧: 現在項目を aria-current、削除は確認または元に戻す、項目の当たり領域 44px 以上。https://www.w3.org/WAI/ARIA/apg/
   - 監査: 長い題名の省略表示に全文アクセスがあるか。誤削除から復帰できるか（本アプリは論理削除）。

## 重要度の高い順（要約）
1. 密集ピンはクラスタより縮尺/fitBounds（NN/g）。2. 地図は補助でリストが主、ピン⇔カード双方向連動。3. 日本語 IME の Enter 誤送信（isComposing＋229）。4. OSM/OpenFreeMap 帰属が隠れない・リンクされる。5. 目標サイズ 24px（AA）、実用は 44〜48px、コントラスト 4.5:1/3:1 とライブ領域での状況通知。
