# 計画25 鳥海らしいトップ画面（設計メモ）

研究者：「もっとリッチなトップ画面に。鳥海国定公園っぽく。」→ 実写の風景・実在の地域と体験・季節で「どこの公園か」を一目で伝える。計画21 の見た目（暖かい白・ブナの緑・Zen Maru Gothic・丸み）のまま、静かに。

## 並び（390px で縦一列。1280px は中央 1080px）

```
┌────────────────────────────┐  ← 写真いっぱい（象潟の水田と鳥海山）
│                    [JA][EN]│     下半分に暗い幕（文字の AA を実測）
│                            │
│  (木) 鳥海国定公園 体験ガイドAI│
│  行きたい場所や…（説明）    │
│  [ はじめる ]  登録済みの方 │
│              写真：象潟（5月）│
└────────────────────────────┘
  話しかけるだけで、一日の計画に
   ……右の吹き出し / 返答 / 右の吹き出し / 行程の抜き書き（例）
  鳥海のエリア
   ┌大きい：象潟・中島台┐ ┌遊佐┐┌鉾立┐┌矢島┐ ← 携帯は横に送る（snap）
   └────────────────┘      1280 は左に大・右に 3 段
  四季の鳥海   春｜夏｜秋｜冬（文字だけ・1 行ずつ）
  できること   3 項目（既存）
┌────────────────────────────┐  ← 冬の鳥海山の写真＋幕
│ もう一度「はじめる」         │
└────────────────────────────┘
  研究の注記・免責・写真のクレジット
```

## 事実の出どころ
- 地域：`chokai_knowledge/data/site_geo.json` の areas（kisakata_nakajimadai / yuza / hokodate_blueline / yashima_haraigawa）
- 体験名：`activities_seed.json`（ACT-0106・0205・0216 / 0214・0905・0211 / 0104・0605・0904 / 0213・0407・0411）
- 季節：`09_年間カレンダーと運行営業期間.md`（ブルーライン 4 月下旬開通・雪の回廊 4 月下旬〜5 月中旬、チョウカイフスマ 7〜8 月、紅葉は約 1 か月で山頂から麓へ・サケ遡上 10〜11 月、冬は全山積雪・スノーシュー・湧水めぐり）

## 写真（Wikimedia Commons。frontend/public/images/top/、WebP）
| ファイル | 被写体 | 作者 | ライセンス | 元 |
|---|---|---|---|---|
| kisakata-1600/800 | 象潟の水田と鳥海山（2024-05） | らんで | CC BY 4.0 | File:Kisakata to Tyôkaisan1.jpg |
| mototaki-800 | 元滝伏流水（2014-08） | Hiroaki Kaneko | CC BY-SA 3.0 | File:元滝伏流水と木漏れ日 (Mototaki Fukuryu-sui waterfalls) 23 Aug, 2014 - panoramio.jpg |
| maruike-800 | 丸池様（2014-08） | Hiroaki Kaneko | CC BY-SA 3.0 | File:青い水を湛えた丸池様 (Maruike-sama pond) 23 Aug, 2014 - panoramio.jpg |
| chokaiko-800 | 鳥海湖（2015-07） | yari hotaka | CC BY 2.0 | File:Lake Chokai (19498874938).jpg |
| hottai-800 | 法体の滝（2015-08） | Douglas Perkins | CC BY 4.0 | File:Hottai no Taki 02.jpg |
| winter-snow-1600/800 | 冬の鳥海山（2011-01） | Douglas P. Perkins | CC BY 3.0 | File:MtChokaiFromOkojoland.jpg |

縮小・WebP 化のみ（BY-SA の改変物も同じライセンス）。画面の下端に作者・ライセンス・元ファイルへのリンクを出す。AI 生成のイメージ画像はトップでは使わない。

## 決まりごと
- 文はすべて `i18n.ts` に ja/en。短く。絵文字・アイコンの飾り・見出し上の小ラベル・同形のカードの格子は使わない
- 主役の写真は先に読み（`fetchpriority="high"`）、下の写真は `loading="lazy"`。すべて width/height を持たせて揺れない
- 動きは主役の文の 1 回のふわっとした登場だけ。`prefers-reduced-motion` で無し
- 押せる所は 44px 以上・見えるフォーカス・暗い配色でも AA
- 未ログインの `/` に出し、「はじめる」→ /register、「登録済みの方はこちら」→ /login（計画24 のまま）
