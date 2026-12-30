# 実地実験・当日の手順書

会場：道の駅おおうち「ぽぽろっこ」。コマンドはサーバのリポジトリ直下で実行。
公開する HTTPS の URL と、外側 nginx のログの場所を手元に控える。

## 1. 前日

外側 nginx は `deploy/README.md` の構成で公開しておきます。更新のしかたも同じ文書にあります。
初回は道路網を先に準備。済んだ段は飛ばされる。

```bash
git pull
PROD=1 make osrm-build
PROD=1 make up
PROD=1 make doctor
```

起動済みの設定を入れ替えるときは `PROD=1 make restart`。
doctor の公開用3行がすべて OK か確認：
`COOKIE_SECURE (backend の環境変数)`、`frontend 5173 の束縛`、
`/health (backend、compose ネットワークから)`。
起動中は既存のポート診断が「使用中」になる。公開用3行と区別して読む。

スマホで HTTPS の URL を開き、次を一通し試す（英語は右上 JA | EN）。
登録 → 関心2つ → 相談 → ルート → プランの登録 → マイプラン → ログアウト → ログイン。
相談は次の台本の順に行います。
「I want to go on a trip tomorrow, please make a plan.」→「From 2 pm.」→
「Make the afternoon an onsen.」→「What time does Apon Nishihama close?」→
「Could you also make a plan for Sunday?」。別の日は新しい相談へ案内される。
ルートの「道の駅から」がぽぽろっこになっているか確認。
地図の線が最初から道なりで、「車｜徒歩」を切り替えると線と「車 約◯分」／「徒歩 約◯分」が替わるか確認（徒歩が出なければ `make doctor` の osrm-foot の行）。
公園まで40 km前後あり、移動時間は長めに出る。
返答の下のチップ（📅🕙👪🚗💪♨）を1つ押し、下から出る画面で選んで「これで組み直す」→「（プランを更新しました：…）」の行が出て、「プランを見る」が行程だけで、カードを押すと注意・公式・外すが出るか確認。
日付を言わずに相談して、返答の下にカレンダーが出て選べるか、プランのあとの質問（「車で行きますか？」など）に選択肢で答えられるか、送信中に「■ 止める」で発話が入力欄に戻るか、カードの画像に「イメージ（AI 生成）」の印があるかも確認。
ログインし直して会話と登録したプランが戻るか確認。

初日の前だけ、試用の記録を消す。バックアップ後に確認が出るので `y`。

消したあと、管理者（`ADMIN_NAMES` の呼び名）は公開 URL から**登録し直し、いったんログアウトしてパスワードでログインし直す**。管理者の権限はログインの回に付く（登録の直後の回は一般の利用者と同じ）ので、ログインし直すまでサイドバーに「管理」は出ない。
**2日目以降は消さない。**

```bash
PROD=1 make db-reset
```

## 2. 受付

「旅の相談とプラン作りを、数分〜10分ほど試していただけますか」と声をかける。
自分のスマホで HTTPS の URL → 登録（ユーザー名は任意）→ 関心 → 相談。
**ログイン ID をアンケート用紙に書いてもらう（受付番号）。**
英語の参加者は右上の JA | EN。同じ人の再参加は同じ ID でログイン。
累計の受付数は ID ごとに数え、再参加の用紙は同じ ID にまとめる。

## 3. トラブル

症状：「しばらくしてからもう一度」が続く。  
見る所：vLLM のログ（追跡を終えるときは Ctrl-C）。  
打つコマンド：`PROD=1 make logs-vllm` → `PROD=1 docker compose -f compose.yaml -f compose.prod.yaml restart vllm`  
参加者に言うこと：「再起動しています。1〜2分ほどお待ちください」。

症状：ルートが出ない。  
見る所：OSRM（ルートは任意機能）。  
打つコマンド：`PROD=1 docker compose -f compose.yaml -f compose.prod.yaml restart osrm`  
参加者に言うこと：「地図の線だけ出ません。相談は続けられます」。

症状：ログインが保たれない。  
見る所：スマホの URL が HTTPS か、COOKIE_SECURE が true か。  
打つコマンド：`PROD=1 make doctor`（設定が NG なら `PROD=1 make restart`）。  
参加者に言うこと：「HTTPS の URL を開き直し、用紙の ID でログインしてください」。

症状：画面が真っ白／読み込み中のまま。  
見る所：控えた外側 nginx のログと backend のログ。  
打つコマンド：`PROD=1 make logs-backend`（Ctrl-C で終了）。  
参加者に言うこと：「接続を確認しています。少しお待ちください」。

症状：現在地が取れない。  
見る所：HTTPS で開いているか、位置情報の許可（HTTP では取得できない）。  
打つコマンド：不要。画面で地図のタップに切り替える（想定どおり）。  
参加者に言うこと：「地図をタップして出発点を選んでください」。

## 4. 終了

全員の操作が終わってから、絞り込みを指定せず実行する（順序：バックアップ → 書き出し）。

```bash
PROD=1 make day-end
```

表示された `export/<日時>/participants.csv` を開く。
**ヘッダを除く行数＝db-reset 以降の累計受付数（ID ごとにまとめた用紙の枚数）**か照合。
当日だけの人数とは比べない。同じ ID の再参加は1行に積み上がる。
足りなければ未登録の人、多ければ試し登録がないか ID を確認。
`summary.md` の参加者数でも照合できる。
`backups/chokai-<JST日時>.sql.gz` の名前・サイズが表示されたことを確認して控える。
バックアップと書き出しの両方が成功したか確認する。

## 5. 翌日以降

翌日はリセットせず、同じ URL とログイン ID を使う。
事故で戻すときは、復元前の状態も保存してから戻す。
**復元は既存データを消す。選んだバックアップ以降の記録は戻らない。**
一覧から戻すファイルを選ぶ（最新を自動選択しない）。

```bash
PROD=1 make db-backup
ls -lh backups/*.sql.gz
read -r -p '復元するファイルのパス: ' backup_file
PROD=1 make db-restore FILE="$backup_file"
docker compose -f compose.yaml -f compose.prod.yaml restart backend
PROD=1 make doctor
```

確認文の DB とファイル名を読み、正しければ `y`。
backend の再起動で復旧しなければ `make restart PROD=1` で全体を再起動する。
再起動後、スマホでログイン・会話・マイプランを確認する。
事前の復元練習は別 DB に戻す（本番 DB は変えない）。

```bash
read -r -p '練習に使うバックアップのパス: ' backup_file
PROD=1 make db-restore DB=chokai_test FILE="$backup_file"
PROD=1 docker compose -f compose.yaml -f compose.prod.yaml exec -T postgres psql -U chokai -d chokai_test -c 'SELECT count(*) FROM users;'
```

バックアップ時に控えた参加者数と件数が一致するか確認。
記録の列の定義は [data-dictionary.md](data-dictionary.md)、書き出しの手順は [operations.md](operations.md#記録の書き出し)。
`participants.csv` は人、`turns.csv` は発話、`plans.csv` は提示プラン、`events.csv` は操作。
`summary.md` は集計。CSV は BOM 付き UTF-8、時刻は JST、ID で用紙と結ぶ。
Excel は「データ → テキストまたは CSV から」で読み込む。
表示名は既定では含まれず、`interests_initial` は最初のプラン時点の近似。
