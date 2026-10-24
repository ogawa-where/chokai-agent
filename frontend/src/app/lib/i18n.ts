// 画面の固定の文の辞書（spec docs/superpowers/specs/2026-10-17-field-experiment-design.md §7・計画6 Task 5）。
//
// §7（F）: 国際学会の参加者が英語で使えるよう、画面の枠組み（見出し・ボタン・注記・エラーの1行）を
// ja/en の2つで持つ。サーバが作る文（プランの注意・理由・チップ・変化の1行・エラー）は組んだときの
// 言語のまま届くので、ここでは言い換えない（表示中のプランは切り替えても言語が変わらない。
// Review Focus 5）。ルートのエラーだけは error_code があればここの route.err.<code> で引く。
//
// - 辞書は1つのオブジェクト（key → {ja, en}）。差し込みは {name}。test/i18n.test.tsx が全 key の
//   ja/en の有無と差し込みの名前の一致を確かめる。
// - 言語の初期値：ログイン後は /auth/me の lang、ログイン前は navigator.language（ja* なら ja、
//   ほかの言語は en、無い・空は ja）。切り替えは UserMenu の JA | EN（PUT /auth/lang）。
// - t() はモジュールの「今の言語」を読む。lib の中で投げるエラーの文（通信断など）もこれで作る。
//   画面は useLang() で購読し、言語が変わったら描き直す（LangProvider の状態）。
import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export type Lang = "ja" | "en";

/** 辞書（key → {ja, en}）。 */
const DICT = {
  "top.example": { ja: "話しかけるだけで、一日の計画に", en: "Just talk, and get a plan for the day" },
  "top.hero_caption": { ja: "象潟の田と鳥海山（5月）", en: "Mt. Chōkai from the Kisakata rice fields (May)" },
  "top.user2": { ja: "9時ごろ象潟を出ます", en: "We'll leave Kisakata around 9." },
  "top.plan_example": { ja: "プランの例（時刻は目安）", en: "Example plan (times are approximate)" },
  "top.plan_row1": { ja: "元滝伏流水 散策", en: "Mototaki spring-fed falls walk" },
  "top.plan_row2": { ja: "象潟・九十九島 周遊", en: "Kisakata Kujūkushima loop" },
  "top.plan_row3": { ja: "道の駅象潟「ねむの丘」展望温泉「眺海の湯」", en: "Nemu-no-Oka roadside station hot spring with a sea view" },
  "top.areas": { ja: "鳥海のエリア", en: "Areas around Chōkai" },
  "top.areas_lead": { ja: "プランは、この地域の実際の体験から組みます", en: "Plans are built from real experiences in these areas." },
  "top.area_kisakata": { ja: "象潟・中島台", en: "Kisakata & Nakajimadai" },
  "top.area_kisakata_body": { ja: "湧き水の滝、ブナの湿原、田に浮かぶ九十九島", en: "Spring-fed falls, a beech-forest wetland and the Kujūkushima islets in the rice fields" },
  "top.area_kisakata_alt": { ja: "苔むした岩から湧き水が流れ落ちる元滝伏流水", en: "Spring water pouring over mossy rocks at Mototaki" },
  "top.area_kisakata_acts": { ja: "元滝伏流水 散策|獅子ヶ鼻湿原・中島台レクリエーションの森 自力散策|象潟・九十九島 周遊", en: "Mototaki spring-fed falls walk|Shishigahana Wetland & Nakajimadai forest walk|Kisakata Kujūkushima loop" },
  "top.area_yuza": { ja: "遊佐（吹浦・丸池様）", en: "Yuza (Fukura & Maruike-sama)" },
  "top.area_yuza_body": { ja: "湧水が満ちる青い池と、サケの上る川", en: "A blue spring-fed pond and rivers where salmon run" },
  "top.area_yuza_alt": { ja: "木々に囲まれた青緑色の丸池様", en: "The blue-green Maruike-sama pond among trees" },
  "top.area_yuza_acts": { ja: "丸池様・牛渡川 周辺散策|サケの遡上・採捕見学（月光川水系）|旧青山本邸の見学", en: "Maruike-sama & Ushiwatari River walk|Salmon run viewing (Gakkō River system)|Former Aoyama residence visit" },
  "top.area_hokodate": { ja: "鉾立・ブルーライン（山上）", en: "Hokodate & Blue Line (mountain)" },
  "top.area_hokodate_body": { ja: "5合目の鉾立から山上の鳥海湖へ。冬は道路が閉鎖", en: "From Hokodate at the 5th station up to Lake Chōkai. The road closes in winter" },
  "top.area_hokodate_alt": { ja: "残雪と草原に囲まれた山上の鳥海湖", en: "Lake Chōkai high on the mountain, ringed by meadows and late snow" },
  "top.area_hokodate_acts": { ja: "象潟口（鉾立）から御浜・鳥海湖 往復|鳥海ブルーライン ドライブ|秋田県営 鉾立ビジターセンターの見学", en: "Hokodate to Ohama & Lake Chōkai and back|Chōkai Blue Line drive|Hokodate Visitor Center" },
  "top.area_yashima": { ja: "矢島・祓川・百宅", en: "Yashima, Haraigawa & Momoyake" },
  "top.area_yashima_body": { ja: "由利本荘市側の滝と湿原、酒蔵", en: "Waterfalls, wetlands and a sake brewery on the Yurihonjo side" },
  "top.area_yashima_alt": { ja: "緑の渓谷に落ちる法体の滝と滝つぼ", en: "Hottai Falls dropping into a pool in a green gorge" },
  "top.area_yashima_acts": { ja: "法体の滝・玉田渓谷 園地散策|竜ヶ原湿原 木道周回（祓川）|天寿酒造 蔵見学", en: "Hottai Falls & Tamada Gorge walk|Ryūgahara Wetland boardwalk (Haraigawa)|Tenju Sake Brewery tour" },
  "top.hero_alt": { ja: "水を張った田の向こうに雪の残る鳥海山", en: "Snow-capped Mt. Chōkai beyond flooded rice fields" },
  "top.seasons": { ja: "四季の鳥海", en: "Chōkai through the seasons" },
  "top.season_spring_name": { ja: "春", en: "Spring" },
  "top.season_spring": { ja: "4月下旬に鳥海ブルーラインが開通。5月中旬ごろまで雪の回廊", en: "The Chōkai Blue Line opens in late April, between walls of snow until about mid-May" },
  "top.season_summer_name": { ja: "夏", en: "Summer" },
  "top.season_summer": { ja: "7月から山頂への登山の季節。チョウカイフスマなど高山の花", en: "From July, the summit season, with alpine flowers such as chōkai-fusuma" },
  "top.season_autumn_name": { ja: "秋", en: "Autumn" },
  "top.season_autumn": { ja: "紅葉が約1か月かけて山頂から麓へ。川にはサケが上ります", en: "Autumn colours move down from the summit over about a month; salmon run up the rivers" },
  "top.season_winter_name": { ja: "冬", en: "Winter" },
  "top.season_winter": { ja: "山は雪に包まれ、ブルーラインは閉鎖。スノーシューや湧水めぐりを", en: "Snow covers the mountain and the Blue Line closes. Try snowshoeing or the springs" },
  "top.cta": { ja: "鳥海での一日を、話しながら決めましょう", en: "Let's plan your day in Chōkai together" },
  "top.cta_caption": { ja: "冬の鳥海山", en: "Mt. Chōkai in winter" },
  "top.winter_alt": { ja: "雪におおわれた森の向こうにそびえる冬の鳥海山", en: "Mt. Chōkai in winter above snow-covered forest" },
  "top.credits": { ja: "写真", en: "Photos" },
  "top.credits_note": { ja: "Wikimedia Commons の写真を縮小して使っています", en: "Photos from Wikimedia Commons, resized" },
  "top.photo_kisakata": { ja: "象潟の田と鳥海山", en: "Mt. Chōkai from Kisakata" },
  "top.photo_mototaki": { ja: "元滝伏流水", en: "Mototaki" },
  "top.photo_maruike": { ja: "丸池様", en: "Maruike-sama" },
  "top.photo_chokaiko": { ja: "鳥海湖", en: "Lake Chōkai" },
  "top.photo_hottai": { ja: "法体の滝", en: "Hottai Falls" },
  "top.photo_winter": { ja: "冬の鳥海山", en: "Mt. Chōkai in winter" },

  "top.lead": { ja: "行きたい場所や、やってみたいことを話しかけるだけ。あなたの好みに合わせて、鳥海での一日をいっしょに考えます。", en: "Just tell me where you'd like to go or what you'd like to do. I'll plan a day in Chōkai around what you enjoy." },
  "top.start": { ja: "はじめる", en: "Get started" },
  "top.login": { ja: "登録済みの方はこちら", en: "Already registered? Sign in" },
  "top.user": { ja: "明日、子どもと滝を見に行きたい", en: "I'd like to see a waterfall with my kids tomorrow" },
  "top.assistant": { ja: "いいですね。元滝伏流水なら、森の中を短く歩いて湧き水の滝に出会えます。何時ごろ出発しますか？", en: "Lovely. At Mototaki, a short walk through the forest leads to a spring-fed fall. What time would you like to set off?" },
  "top.features": { ja: "できること", en: "What you can do" },
  "top.talk": { ja: "話して相談", en: "Talk it through" },
  "top.talk_body": { ja: "会話で行き先や過ごし方を決められます", en: "Decide where to go and how to spend your time through conversation." },
  "top.plan": { ja: "好みに合うプラン", en: "A plan for you" },
  "top.plan_body": { ja: "関心や同行者に合わせて一日の行程を組みます", en: "Build a day trip around your interests and who you’re travelling with." },
  "top.map": { ja: "地図とルート", en: "Maps and routes" },
  "top.map_body": { ja: "行程を地図で確かめ、出発地からの道順を見られます", en: "Check your itinerary on a map and see directions from your starting point." },
  "top.research": { ja: "会話とプランは研究のために保存します。氏名や連絡先は入力しません。", en: "Conversations and plans are saved for research. Do not enter your real name or contact details." },
  "top.ja": { ja: "JA", en: "JA" },
  "top.en": { ja: "EN", en: "EN" },

  "image.ai_generated": { ja: "イメージ（AI 生成）", en: "Illustrative image (AI-generated)" },
  // 設計書 2026-10-20 計画11：条件シートの日本語・英語。
  "conditions.adults": { ja: "大人だけ", en: "Adults only" },
  "conditions.preschool": { ja: "未就学", en: "Preschool" },
  "conditions.elementary_low": { ja: "小学1〜3年", en: "Grades 1\u20133" },
  "conditions.elementary_high": { ja: "小学4〜6年", en: "Grades 4\u20136" },
  "conditions.junior_high_plus": { ja: "中学生以上", en: "Junior high or older" },
  "conditions.available": { ja: "あり", en: "Available" },
  "conditions.no_car": { ja: "なし", en: "No car" },
  "conditions.easy": { ja: "らく", en: "Easy" },
  "conditions.normal": { ja: "ふつう", en: "Normal" },
  "conditions.hard": { ja: "しっかり", en: "Active" },
  "conditions.people": { ja: "{n}人", en: "{n} people" },

  "conditions.title": { ja: "条件を選ぶ", en: "Choose conditions" },
  "conditions.date": { ja: "いつ行きますか？", en: "When will you visit?" },
  "conditions.time": { ja: "時間を選ぶ", en: "Choose times" },
  "conditions.party": { ja: "だれと行きますか？", en: "Who is coming?" },
  "conditions.car": { ja: "車", en: "Car" },
  "conditions.effort": { ja: "体力", en: "Activity level" },
  "conditions.interest": { ja: "関心", en: "Interests" },
  "conditions.apply": { ja: "これで組み直す", en: "Rebuild with these conditions" },
  "conditions.close": { ja: "閉じる", en: "Close" },
  "conditions.heading": { ja: "このプランの条件", en: "Conditions for this plan" },
  "conditions.label_date": { ja: "日にち", en: "Date" },
  "conditions.label_time": { ja: "時間", en: "Time" },
  "conditions.hint": { ja: "押すと変えられます", en: "Tap a condition to change it" },
  "conditions.today": { ja: "今日", en: "Today" },
  "conditions.tomorrow": { ja: "明日", en: "Tomorrow" },
  "conditions.saturday": { ja: "今度の土曜", en: "Next Saturday" },
  "conditions.sunday": { ja: "今度の日曜", en: "Next Sunday" },
  "conditions.start": { ja: "出発", en: "Departure" },
  "conditions.end": { ja: "終了", en: "Finish" },
  "conditions.now": { ja: "今から", en: "Now" },
  "conditions.sunset": { ja: "日の入りまで", en: "Until sunset" },
  "conditions.size": { ja: "人数", en: "Party size" },
  "conditions.youngest": { ja: "いちばん年下の人", en: "Youngest person" },
  "conditions.other": { ja: "ほかに", en: "Others" },
  "conditions.senior": { ja: "75歳以上がいる", en: "Age 75 or older" },
  "conditions.wheelchair": { ja: "車椅子", en: "Wheelchair" },
  "conditions.pets": { ja: "ペット", en: "Pets" },
  "conditions.avoid": { ja: "苦手", en: "Avoid" },
  "conditions.previous": { ja: "前の月", en: "Previous month" },
  "conditions.next": { ja: "次の月", en: "Next month" },
  "conditions.choose_date": { ja: "日付を選ぶ", en: "Choose a date" },

  // --- アプリ全体（App） ---
  "app.name": { ja: "鳥海国定公園 体験ガイドAI", en: "Chokai Quasi-National Park Guide AI" },
  "app.name_short": { ja: "鳥海国定公園 体験ガイドAI", en: "Chokai Guide AI" },
  "app.loading": { ja: "読み込み中…", en: "Loading…" },
  "app.connection_failed": {
    ja: "接続できませんでした。電波の良い場所でもう一度お試しください",
    en: "Couldn't connect. Please try again where the signal is better",
  },
  "app.retry": { ja: "もう一度試す", en: "Try again" },
  "app.login_again": { ja: "もう一度ログインしてください", en: "Please log in again" },

  // --- 通信・認証のエラー（lib） ---
  "err.login_required": { ja: "ログインが必要です", en: "Login required" },
  "err.unavailable": {
    ja: "保存先に接続できません。しばらくしてからもう一度",
    en: "Can't reach the server. Please try again in a moment",
  },
  "err.network": {
    ja: "サーバに接続できませんでした。通信環境を確認してください。",
    en: "Couldn't connect to the server. Please check your connection.",
  },
  "err.http": { ja: "リクエストに失敗しました (HTTP {status})", en: "Request failed (HTTP {status})" },
  "err.stream_failed": {
    ja: "ストリーミング応答を受け取れませんでした。",
    en: "Couldn't receive the response.",
  },
  "err.stream_unreadable": {
    ja: "ストリーミング応答を読み取れませんでした",
    en: "Couldn't read the response",
  },
  "err.server": {
    ja: "エラーが発生しました。もう一度お試しください。",
    en: "Something went wrong. Please try again.",
  },
  "err.stream_cut": {
    ja: "応答が最後まで届きませんでした。もう一度お試しください。",
    en: "The response was cut off. Please try again.",
  },
  "err.plan_update": { ja: "プランを更新できませんでした。", en: "Couldn't update the plan." },
  "err.plan_update_detail": {
    ja: "プランを更新できませんでした。{detail}",
    en: "Couldn't update the plan. {detail}",
  },
  "err.no_conversation": {
    ja: "プランを更新できませんでした。会話が見つかりません。",
    en: "Couldn't update the plan. The conversation wasn't found.",
  },

  // --- 登録 ---
  "register.title": { ja: "はじめての方", en: "New here" },
  "register.lead": {
    ja: "呼び名を決めて登録してください。",
    en: "Choose a name to register.",
  },
  "register.name": { ja: "呼び名（次回のログインに使います）", en: "Name (you'll use it to sign in next time)" },
  "register.help": { ja: "ほかの人と重ならない名前にしてください。アンケートにもこの名前を書きます", en: "Pick a name others are unlikely to use. You'll also write it on the survey." },
  "register.research": {
    ja: "会話とプランは研究のために保存します",
    en: "Conversations and plans are stored for research",
  },
  "register.submit": { ja: "登録する", en: "Register" },
  "register.to_login": { ja: "登録済みの方", en: "Already registered?" },

  // --- ログイン ---
  "login.title": { ja: "ログイン", en: "Log in" },
  "login.name": { ja: "登録した呼び名", en: "The name you registered with" },
  "login.not_found": { ja: "その名前は見つかりませんでした", en: "No one is registered with that name." },
  "login.submit": { ja: "ログイン", en: "Log in" },
  "login.to_register": { ja: "はじめての方は登録", en: "New here? Register" },

  // --- 関心のオンボーディング ---
  "onboarding.title": {
    ja: "どんなことに関心がありますか？（いくつでも）",
    en: "What are you interested in? (choose any)",
  },
  "onboarding.lead": {
    ja: "気になるものを選んでください（あとで会話の中でも変えられます）",
    en: "Pick what appeals to you (you can change this later in the conversation)",
  },
  "onboarding.count": { ja: "選んだ数：", en: "Selected: " },
  "onboarding.start": { ja: "はじめる", en: "Start" },
  "onboarding.later": { ja: "あとで決める", en: "Decide later" },

  // --- チャット ---
  "chat.greeting": {
    ja: "行きたい場所や、やってみたいことを気軽に話しかけてください。鳥海国定公園での一日をいっしょに考えます。",
    en: "Tell me where you'd like to go or what you'd like to do. I'll help you plan a day in Chokai Quasi-National Park.",
  },
  "chat.starter1": { ja: "丸池様ってどんなところ？", en: "What is Maruike-sama like?" },
  "chat.starter2": {
    ja: "祓川ヒュッテは予約が要りますか？",
    en: "Do I need to book Haraigawa Hut?",
  },
  "chat.starter3": {
    ja: "8月に子どもと歩ける湿原はありますか？",
    en: "Is there a wetland I can walk with kids in August?",
  },
  "chat.starter4": {
    ja: "鳥海山の登山口はどこにありますか？",
    en: "Where are the trailheads for Mt. Chokai?",
  },
  "chat.placeholder": { ja: "鳥海国定公園について質問する", en: "Ask about Chokai park" },
  "chat.examples": { ja: "たとえば", en: "For example" },
  "chat.send": { ja: "送信", en: "Send" },
  "chat.error": {
    ja: "通信エラーが発生しました。もう一度お試しください。",
    en: "A connection error occurred. Please try again.",
  },
  // サーバのエラーの code（ErrorEvent.code・X-Error-Code）。日本語はサーバの文と同じ（最終レビュー I3）
  "chat.err.chat_busy": {
    ja: "前の返答を作っています。少し待ってから送ってください",
    en: "Still working on the previous reply. Please wait a moment and send again.",
  },
  "chat.err.chat_capacity": {
    ja: "いま混み合っています。少し待ってからもう一度送ってください",
    en: "The service is busy right now. Please wait a moment and try again.",
  },
  "chat.err.llm_unreachable": {
    ja: "AIサーバーに接続できませんでした。しばらくしてからお試しください。",
    en: "Couldn't connect to the AI server. Please try again later.",
  },
  "chat.err.llm_timeout": {
    ja: "AIサーバーに接続できませんでした。しばらくしてからお試しください。",
    en: "The AI server didn't respond in time. Please try again later.",
  },
  "chat.err.generic": {
    ja: "エラーが発生しました。もう一度お試しください。",
    en: "Something went wrong. Please try again.",
  },
  "chat.err.too_long": {
    ja: "文字数の上限を超えています",
    en: "Your message is too long. Please shorten it.",
  },
  "chat.err.conversation_not_found": {
    ja: "会話が見つかりません",
    en: "The conversation wasn't found.",
  },
  "chat.empty_answer": {
    ja: "回答を取得できませんでした。もう一度お試しください。",
    en: "Couldn't get an answer. Please try again.",
  },
  "chat.budget": {
    ja: "検索の上限に達したため、ここまでに確認できた範囲で回答しています。",
    en: "The search limit was reached, so this answer covers only what could be checked so far.",
  },
  "side.load_failed": { ja: "一覧を読み込めませんでした", en: "Couldn't load the lists" },
  "chat.load_failed": { ja: "前回の会話を読み込めませんでした", en: "Couldn't load your last conversation" },
  "chat.reload": { ja: "再読み込み", en: "Reload" },
  "chat.open_plan": { ja: "プランを開く", en: "Open plan" },
  "chat.show_plan": { ja: "プランを表示", en: "Show plan" },
  "side.new": { ja: "新しい相談", en: "New conversation" },
  "side.saved": { ja: "登録したプラン", en: "Saved plans" },
  "side.past": { ja: "これまでの相談", en: "Past conversations" },
  "side.saved_empty": { ja: "まだ登録したプランはありません", en: "No saved plans yet" },
  "side.past_empty": { ja: "まだ相談はありません", en: "No conversations yet" },
  "side.has_plan": { ja: "プランあり", en: "Plan" },
  "side.today": { ja: "今日", en: "Today" },
  "side.yesterday": { ja: "昨日", en: "Yesterday" },
  "side.menu": { ja: "メニュー", en: "Menu" },
  "chat.ask_only": { ja: "プランはそのままで質問する", en: "Ask without changing the plan" },
  "chat.ask_placeholder": { ja: "このプランについて質問…", en: "Ask about this plan…" },
  "chat.state_plan": { ja: "プランを表示中。質問には組み直さずに答えます", en: "Plan shown. Questions are answered without changing it" },
  "chat.state_ask": { ja: "次の発話はプランを変えません", en: "Your next message won't change the plan" },
  "chat.cancel": { ja: "やめる", en: "Cancel" },
  "chat.thinking": { ja: "ご要望を読んでいます…", en: "Reading your request…" },
  "chat.thinking_search": { ja: "鳥海の情報を探しています…", en: "Looking through Chōkai's information…" },
  "chat.thinking_plan": { ja: "プランを組み立てています…", en: "Putting your plan together…" },
  "chat.rebuilding": { ja: "プランを組み直しています…", en: "Rebuilding the plan…" },
  "chat.scroll_bottom": { ja: "最下部へ移動", en: "Scroll to bottom" },
  "chat.disclaimer": {
    ja: "この回答は公園の資料にもとづく参考情報です。開催時期・料金・運行状況は一次情報でご確認ください。",
    en: "Answers are for reference, based on the park's materials. Check official sources for dates, prices and services.",
  },
  "chat.account": { ja: "{name} さんのアカウント", en: "Account: {name}" },
  "chat.logout": { ja: "ログアウト", en: "Log out" },
  "chat.language": { ja: "表示の言語", en: "Language" },
  "chat.lang_failed": {
    ja: "言語を切り替えられませんでした",
    en: "Couldn't change the language",
  },
  "lang.note.en": {
    ja: "次に組むプランから英語になります",
    en: "Plans you build from now on will be in English",
  },
  "lang.note.ja": {
    ja: "次に組むプランから日本語になります",
    en: "Plans you build from now on will be in Japanese",
  },

  // --- ツールのトレース・出典 ---
  "trace.search.running": { ja: "鳥海の情報を探しています：{q}", en: "Looking through Chōkai's information: {q}" },
  "trace.search.running.no_query": { ja: "鳥海の情報を探しています", en: "Looking through Chōkai's information" },
  "trace.search.presearch": { ja: "場所が書かれていないので、候補の場所ごとに探しています：{q}", en: "No place was named, so I'm searching each likely place: {q}" },
  "trace.search.presearch.no_query": { ja: "場所が書かれていないので、候補の場所ごとに探しています", en: "No place was named, so I'm searching each likely place" },
  "trace.search.done": { ja: "鳥海の情報を探しました：{q}", en: "Looked through Chōkai's information: {q}" },
  "trace.search.done.no_query": { ja: "鳥海の情報を探しました", en: "Looked through Chōkai's information" },
  "trace.search.presearch_done": { ja: "場所が書かれていないので、候補の場所ごとに探しました：{q}", en: "No place was named, so I searched each likely place: {q}" },
  "trace.search.presearch_done.no_query": { ja: "場所が書かれていないので、候補の場所ごとに探しました", en: "No place was named, so I searched each likely place" },
  "trace.plan.running": { ja: "プランを組み立てています…", en: "Putting your plan together…" },
  "trace.plan.done": { ja: "プランを組みました", en: "Built the plan" },
  "trace.plan.need_date": { ja: "いつ行くかを聞きました", en: "Asked which day" },
  "trace.plan.need_time": { ja: "出発の時刻を聞きました", en: "Asked what time to start" },
  "trace.plan.day_over": { ja: "その日はもう終わるので、別の日を聞きました", en: "That day is almost over, so I asked for another day" },
  "trace.plan.none": { ja: "この条件では組めませんでした", en: "Couldn't build one under these conditions" },
  "trace.scope.running": { ja: "ご案内できる範囲かを確かめています", en: "Checking whether this is something we can help with" },
  "trace.scope.done": { ja: "ご案内できる範囲かを確かめました", en: "Checked whether this is something we can help with" },
  "trace.compose_plan.running": { ja: "プランの説明を書いています", en: "Writing up the plan" },
  "trace.compose_plan.done": { ja: "プランの説明を書きました", en: "Wrote up the plan" },
  "trace.grep.running": { ja: "原文で確かめています：{q}", en: "Checking the source text: {q}" },
  "trace.grep.running.no_query": { ja: "原文で確かめています", en: "Checking the source text" },
  "trace.grep.done": { ja: "原文で確かめました：{q}", en: "Checked the source text: {q}" },
  "trace.grep.done.no_query": { ja: "原文で確かめました", en: "Checked the source text" },
  "trace.other": { ja: "調べています", en: "Looking it up" },
  "trace.found": { ja: "見つかりました", en: "Found" },
  "trace.no_hit": { ja: "見つかりませんでした", en: "Nothing found" },
  "trace.retry": { ja: "見つからなかったので、別の言葉で探し直します", en: "Nothing found, so I'll try other words" },
  "trace.alias": {
    ja: "「{from}」は別称なので「{to}」で確かめました",
    en: "\"{from}\" is an alias, so I checked \"{to}\"",
  },
  "trace.read.running": { ja: "ご要望を読んでいます…", en: "Reading your request…" },
  "trace.read.done": { ja: "ご要望を読みました", en: "Read your request" },
  "trace.compose.running": { ja: "調べた内容をまとめています", en: "Putting together what I found" },
  "trace.compose.done": { ja: "調べた内容をまとめました", en: "Put together what I found" },
  "trace.revise": { ja: "資料と突き合わせて言い直しました", en: "Re-checked against the park's materials and reworded" },
  "trace.summary_plan": { ja: "どう組んだか", en: "How I built it" },
  "trace.summary": { ja: "どう調べたか", en: "How I looked into it" },

  // --- プランの共通部品 ---
  "plan.title": { ja: "プラン", en: "Plan" },
  "paren": { ja: "（{x}）", en: " ({x})" },
  "sep": { ja: "・", en: "·" },
  "colon": { ja: "：", en: ": " },
  "plan.new_tab": { ja: "（新しいタブで開きます）", en: " (opens in a new tab)" },
  "plan.reason_matches": { ja: "合っている条件", en: "Matches" },
  "plan.why": { ja: "理由", en: "Why" },
  "plan.check_at": { ja: "確認先: ", en: "Check: " },
  "plan.fold_other": { ja: "ほかの確認（{n}件）", en: "Other checks ({n})" },
  "plan.fold_all": { ja: "確認すること（{n}件）", en: "Things to check ({n})" },
  "plan.level.stop": { ja: "中止", en: "Stop" },
  "plan.level.caution": { ja: "注意", en: "Caution" },
  "plan.level.check": { ja: "確認", en: "Check" },
  "chat.cancel_failed": { ja: "送信を取り消せませんでした。この発話は履歴に残ります", en: "Couldn't cancel; this message stays in the history" },
  "chat.stop": { ja: "止める", en: "Stop" },
  "chat.free_answer": { ja: "文章で答えていただいてもかまいません", en: "You can also just type your answer" },
  "plan.forecast_rain": { ja: "雨の予報", en: "Rain forecast" },
  "plan.forecast_fair": { ja: "晴れの予報", en: "Fair forecast" },
  "plan.weather_pop": { ja: "降水確率{pop}%", en: "{pop}%" },
  "plan.weather_none": { ja: "予報はまだ出ていません", en: "No forecast yet" },
  "plan.chips": { ja: "直し方", en: "Adjust" },
  "plan.choose_day": { ja: "行く日を選ぶ", en: "Choose a day" },
  "plan.choose_time": { ja: "出発時刻を選ぶ", en: "Choose a start time" },
  "plan.day": { ja: "行く日", en: "Day" },
  "plan.start": { ja: "出発", en: "Start" },
  "plan.range": { ja: "{a}〜{b}", en: "{a}–{b}" },
  "plan.slot.morning": { ja: "午前", en: "Morning" },
  "plan.slot.lunch": { ja: "昼", en: "Lunch" },
  "plan.slot.afternoon": { ja: "午後", en: "Afternoon" },
  "plan.verdict_check": { ja: "要確認", en: "Check" },
  "plan.verdict_check_title": { ja: "当日の確認が必要です", en: "Needs checking on the day" },
  "plan.notices": { ja: "注意", en: "Cautions" },
  "plan.access": { ja: "行き方", en: "Getting there" },
  "plan.tozan": { ja: "登山届が必要です", en: "A climbing plan must be submitted" },
  "plan.official": { ja: "公式・確認先: ", en: "Official / check: " },
  "plan.gmaps": { ja: "Google マップで開く", en: "Open in Google Maps" },
  "plan.unpin_aria": { ja: "「{title}」の固定を外す", en: "Unpin \"{title}\"" },
  "plan.pin_aria": { ja: "「{title}」を固定する", en: "Pin \"{title}\"" },
  "plan.pinned": { ja: "固定中", en: "Pinned" },
  "plan.pin": { ja: "固定", en: "Pin" },
  "plan.remove_aria": { ja: "「{title}」を外す", en: "Remove \"{title}\"" },
  "plan.remove": { ja: "外す", en: "Remove" },
  "plan.remove_reasons": { ja: "外す理由", en: "Reason for removing" },
  "plan.remove_lead": {
    ja: "外す理由を選んでください（次の提案に使います）",
    en: "Why remove it? (used for the next suggestion)",
  },
  "plan.reason.not_interested": { ja: "興味がない", en: "Not interested" },
  "plan.reason.too_hard": { ja: "きつそう", en: "Looks too hard" },
  "plan.reason.visited": { ja: "行ったことがある", en: "Been there" },
  "plan.reason.none": { ja: "理由なしで外す", en: "Just remove" },
  "plan.cancel": { ja: "やめる", en: "Cancel" },
  "plan.excluded": { ja: "入れなかった体験（{n}件）", en: "Not included ({n})" },
  "plan.instead": { ja: "代わりに: ", en: "Instead: " },
  "plan.dismissed": { ja: "外した体験（{n}件）", en: "Removed ({n})" },
  "plan.dismissed_reason": { ja: "外した理由: ", en: "Reason: " },
  "plan.restore_aria": { ja: "「{title}」を候補に戻す", en: "Put \"{title}\" back" },
  "plan.restore": { ja: "戻す", en: "Restore" },
  "plan.day_checks": { ja: "当日に確かめること（{n}件）", en: "Check on the day ({n})" },
  "plan.applies_to": { ja: "対象: ", en: "For: " },
  "plan.new_conv_lead": {
    ja: "別の日の相談は新しい相談として始めると、前の予定と混ざりません。",
    en: "Start a new conversation for another day so it does not mix with this plan.",
  },
  "plan.new_conv": { ja: "新しい相談を始める", en: "Start a new conversation" },
  "plan.undo": { ja: "元に戻す", en: "Undo" },
  "plan.saved": { ja: "登録しました", en: "Saved" },
  "plan.already_saved": { ja: "登録済みです", en: "Already saved" },
  "plan.saved_where": {
    ja: "（メニューの「登録したプラン」で見られます）",
    en: "(see \"Saved plans\" in the menu)",
  },
  "plan.save": { ja: "このプランを登録", en: "Save this plan" },
  "plan.save_failed": {
    ja: "登録できませんでした。もう一度お試しください",
    en: "Couldn't save. Please try again",
  },
  "plan.nothing": {
    ja: "この条件で組める体験が見つかりませんでした。前提か直し方を変えてみてください。",
    en: "No activities fit these conditions. Try changing the assumptions or adjusting the plan.",
  },
  "plan.map_loading": { ja: "地図を読み込んでいます…", en: "Loading the map…" },
  "plan.map_caption": {
    ja: "線は目安です。移動時間は含んでいません。通行止め・季節閉鎖・クマの出没は当日に確認してください",
    en: "The lines are approximate. No travel time is included. Check road closures, seasonal closures and bear sightings on the day",
  },
  "plan.updating": { ja: "更新中", en: "Updating" },
  "plan.close": { ja: "プランを閉じる", en: "Close plan" },
  "plan.back_to_chat": { ja: "会話に戻る", en: "Back to chat" },
  "plan.view": { ja: "表示の切り替え", en: "View" },
  "plan.tab_list": { ja: "行程", en: "Itinerary" },
  "plan.tab_map": { ja: "地図", en: "Map" },
  "plan.itinerary": { ja: "行程", en: "Itinerary" },
  "plan.summary": { ja: "プランの要約", en: "Plan summary" },
  "plan.summary_cautions": { ja: "注意 {n}件", en: "Cautions: {n}" },
  "plan.summary_checks": { ja: "当日の確認 {n}件", en: "On-the-day checks: {n}" },
  "plan.view_full": { ja: "プランを見る（地図つき）", en: "View plan (with map)" },
  "plan.updated_note": { ja: "（プランを更新しました：{note}）", en: "(Plan updated: {note})" },
  "plan.date": { ja: "{m}月{d}日{wd}", en: "{wd}{m} {d}" },
  "plan.date_wd": { ja: "（{wd}）", en: "{wd}, " },

  // --- 地図・ルート ---
  "map.aria": { ja: "プランの地図（番号はカードの番号）", en: "Plan map (numbers match the cards)" },
  "map.gsi": { ja: "地理院タイル", en: "GSI Tiles" },
  // 設計書 2026-10-20 §5：車・徒歩の表示。
  "route.mode_car": { ja: "車", en: "Car" },
  "route.mode_walk": { ja: "徒歩", en: "Walk" },
  "route.leg_label_walk": { ja: "徒歩 約{min}分", en: "approx. {min} min on foot" },
  "route.walk_long": {
    ja: "徒歩では遠い区間があります（車の利用を想定した行程です）",
    en: "Some legs are long on foot; this plan assumes a car.",
  },
  "route.title": { ja: "ルートを出す", en: "Show route" },
  "route.here": { ja: "現在地から", en: "From here" },
  "route.tap": { ja: "地図をタップして選ぶ", en: "Tap the map" },
  "route.station": { ja: "道の駅から", en: "From a roadside station" },
  "route.origin": { ja: "出発点", en: "Start" },
  "route.confirm_station": { ja: "この道の駅から出す", en: "Route from this station" },
  "route.locating": { ja: "現在地を確かめています…", en: "Finding your location…" },
  "route.loading": { ja: "道順を出しています…", en: "Getting the route…" },
  "route.tap_hint": {
    ja: "地図をタップして出発点を選んでください",
    en: "Tap the map to choose a starting point",
  },
  "route.no_geo_hint": {
    ja: "位置情報が使えないので、地図をタップして出発点を選んでください",
    en: "Location isn't available, so tap the map to choose a starting point",
  },
  "route.start": { ja: "出発", en: "Start" },
  "route.legs": { ja: "区間ごとの移動時間", en: "Travel time per leg" },
  "route.leg_full": {
    ja: "車 約{min}分（渋滞・規制は含みません）",
    en: "approx. {min} min by car (traffic and restrictions not included)",
  },
  "route.leg_label": { ja: "車 約{min}分", en: "approx. {min} min by car" },
  "route.not_in_plan": {
    ja: "移動時間はプランの時間に含めていません",
    en: "Travel time is not included in the plan's times",
  },
  "route.err.origin_far": {
    ja: "出発点が道路から離れすぎています。道路の近くを選んでください",
    en: "The starting point is too far from a road. Choose a point near a road",
  },
  "route.err.stop_far": {
    ja: "一部の体験の地点が道路から離れています",
    en: "Some activity locations are far from a road",
  },
  "route.err.partial": {
    ja: "一部の区間の経路を取得できませんでした",
    en: "Some sections of the route couldn't be retrieved",
  },
  "route.err.failed": { ja: "経路を取得できませんでした", en: "Couldn't get the route" },
  "route.err.disabled": { ja: "ルート検索は使えません", en: "Route search isn't available" },
  "route.err.unroutable": {
    ja: "このプランの道順は出せません",
    en: "No route can be shown for this plan",
  },

  // --- マイプラン ---
  "saved.gone": { ja: "このプランは削除されています", en: "This plan has been deleted" },
  "saved.back_to_chat": { ja: "チャットへ戻る", en: "Back to chat" },
  "saved.title": { ja: "登録したプラン", en: "Saved plans" },
  "saved.empty": { ja: "登録したプランはまだありません", en: "No saved plans yet" },
  "saved.at": { ja: "{at} に登録", en: "Saved {at}" },
  "saved.confirm": { ja: "このプランを削除しますか？", en: "Delete this plan?" },
  "saved.cancel": { ja: "やめる", en: "Cancel" },
  "saved.delete_confirm": { ja: "削除する", en: "Delete" },
  "saved.delete": { ja: "削除", en: "Delete" },
  "saved.back_to_list": { ja: "一覧へ戻る", en: "Back to list" },
  "saved.detail": { ja: "登録したプラン", en: "Saved plan" },
} as const satisfies Record<string, { ja: string; en: string }>;

export type TKey = keyof typeof DICT;
export type TParams = Record<string, string | number>;

/** 全 key（テストの検査用）。 */
export const DICTIONARY: Readonly<Record<TKey, { ja: string; en: string }>> = DICT;

let current: Lang = "ja";

/** 今の言語（モジュール。lib の文もこれで作る）。 */
export function getLang(): Lang {
  return current;
}

/** モジュールの言語を変える（描き直しはしない。画面は LangProvider の setLang を使う）。 */
export function setCurrentLang(lang: Lang): void {
  current = lang;
  if (typeof document !== "undefined") {
    document.documentElement.lang = lang;
    document.title = DICT["app.name"][lang];
  }
}

/** key の文。{name} を params で埋める。lang を省くと今の言語。 */
export function t(key: TKey, params?: TParams, lang: Lang = current): string {
  const text: string = DICT[key][lang];
  if (!params) return text;
  return text.replace(/\{(\w+)\}/g, (m, name: string) =>
    name in params ? String(params[name]) : m,
  );
}

/** "en" / "ja" 以外（null・古いサーバの欠け）は null。 */
export function asLang(v: unknown): Lang | null {
  return v === "en" || v === "ja" ? v : null;
}

/**
 * ログイン前の初期値：navigator.language が ja* なら ja、ほかの言語は en（無い・空は ja）。
 * 中国語・韓国語などの端末で日本語の登録画面にしない（最終レビュー I2。サーバの Accept-Language と同じ規則）。
 */
export function detectLang(navLang?: string | null): Lang {
  const l = (
    navLang ?? (typeof navigator !== "undefined" ? navigator.language : undefined) ?? ""
  )
    .trim()
    .toLowerCase();
  if (!l) return "ja";
  return l.startsWith("ja") ? "ja" : "en";
}

interface LangValue {
  lang: Lang;
  setLang: (lang: Lang) => void;
}

// Provider の外（部品だけを描くテスト）では今のモジュールの言語のまま（描き直しはしない）。
const LangContext = createContext<LangValue | null>(null);

export function LangProvider({
  initial,
  children,
}: {
  /** 省くと navigator.language から決める。 */
  initial?: Lang;
  children: ReactNode;
}) {
  const [lang, setLangState] = useState<Lang>(() => {
    const l = initial ?? detectLang();
    setCurrentLang(l);
    return l;
  });
  const setLang = useCallback((l: Lang) => {
    // 描き直しの前にモジュールの言語を揃える（描画中の t() が新しい言語を読む）。
    setCurrentLang(l);
    setLangState(l);
  }, []);
  // 別の Provider（テスト）がモジュールの言語を変えていても、この木の言語に戻す。
  useEffect(() => setCurrentLang(lang), [lang]);
  const value = useMemo(() => ({ lang, setLang }), [lang, setLang]);
  return createElement(LangContext.Provider, { value }, children);
}

/** 今の言語・切り替え・t。言語が変わるとこの部品を描き直す。 */
export function useLang(): LangValue & { t: (key: TKey, params?: TParams) => string } {
  const ctx = useContext(LangContext);
  const lang = ctx?.lang ?? current;
  const setLang = ctx?.setLang ?? setCurrentLang;
  const tt = useCallback((key: TKey, params?: TParams) => t(key, params, lang), [lang]);
  return { lang, setLang, t: tt };
}
