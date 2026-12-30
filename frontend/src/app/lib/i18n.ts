// 画面の固定の文の辞書（ja/en）。見出し・ボタン・注記・エラーの1行を持つ
// サーバが作る文（プランの注意・理由・チップ・変化の1行）は組んだときの言語のまま届くので、ここでは言い換えない
// （表示中のプランは切り替えても言語が変わらない）。ルートのエラーだけは error_code があれば route.err.<code> で引く
// - 辞書は1つのオブジェクト（key → {ja, en}）。差し込みは {name}。test/i18n.test.tsx が全 key の ja/en の有無と差し込みの名前の一致を確かめる
// - 言語の初期値：ログイン後は /auth/me の lang、ログイン前は navigator.language（ja* なら ja、ほかは en、無い・空は ja）
// - t() はモジュールの「今の言語」を読む。lib の中で投げるエラーの文もこれで作る。画面は useLang() で購読し、言語が変わったら描き直す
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
  "map.chunk_load_failed": { ja: "地図を読み込めませんでした。", en: "Could not load the map." },
  "area.map_title": { ja: "地図でエリアを選ぶ", en: "Choose areas on the map" },
  "area.loading": { ja: "地図を読み込み中", en: "Loading map" },
  "area.whole": { ja: "全体へ", en: "Whole park" },
  "area.island": { ja: "飛島へ", en: "To Tobishima" },
  "area.error": {
    ja: "境界を読み込めませんでした。閉じてもう一度お試しください。",
    en: "Could not load boundaries. Close and try again.",
  },
  "area.names": { ja: "名前からエリアを選ぶ", en: "Choose areas by name" },
  "area.select": { ja: "{name}を選ぶ", en: "Select {name}" },
  "area.remove": { ja: "{name}を外す", en: "Deselect {name}" },
  "area.apply": { ja: "この範囲で組む", en: "Plan in these areas" },
  "area.any": { ja: "おまかせで組む", en: "Leave it to you" },
  "area.choose_map": { ja: "地図で選ぶ", en: "Choose on map" },
  "map.show_location": { ja: "現在地を表示", en: "Show current location" },
  "map.hide_location": { ja: "現在地を隠す", en: "Hide current location" },
  "map.location_error": {
    ja: "現在地を取得できませんでした（位置情報の許可を確認）",
    en: "Could not get your location (check location permissions)",
  },

  "chat.resend": { ja: "もう一度送る", en: "Send again" },
  "delete.done": { ja: "削除しました", en: "Deleted" },
  "chat.conversation_missing": {
    ja: "その相談は見つかりませんでした。最新の相談を開きました",
    en: "That conversation wasn't found. Opened your latest one.",
  },
  "delete.undo": { ja: "元に戻す", en: "Undo" },
  "compare.title": { ja: "比べる", en: "Compare" },
  "compare.differences": { ja: "何が違う", en: "What differs" },
  "compare.none": { ja: "なし", en: "None" },
  "compare.same": { ja: "行程に違いはありません", en: "The itineraries are the same" },
  "preferences.heading": { ja: "伝えた好み", en: "Your preferences" },
  "preferences.reflecting": { ja: "好みを反映：", en: "Reflecting: " },
  "preferences.quiet": { ja: "静かに過ごしたい", en: "A quieter day" },
  "preferences.less_walking": { ja: "歩きは少なめ", en: "Less walking" },
  "preferences.scenery": { ja: "景色をゆっくり", en: "Time for the views" },
  "preferences.local_food": { ja: "地元の味", en: "Local food" },
  "preferences.kids": { ja: "子どもが楽しめる", en: "Fun for kids" },
  "compare.proposal": { ja: "案{n}", en: "Proposal {n}" },
  "compare.open": { ja: "この案を開く", en: "Open this proposal" },
  "compare.save": { ja: "この案を登録", en: "Save this proposal" },
  "compare.saved": { ja: "登録済み", en: "Saved" },
  "compare.back": { ja: "行程に戻る", en: "Back to itinerary" },
  "compare.departure": { ja: "出発", en: "Departure" },
  "compare.return": { ja: "帰着", en: "Return" },
  "side.item_menu": { ja: "{name} のメニュー", en: "Menu for {name}" },
  "side.pinned": { ja: "ピン留め", en: "Pinned" },
  "side.pin": { ja: "ピン留め", en: "Pin" },
  "side.unpin": { ja: "ピン留めを外す", en: "Unpin" },
  "side.rename": { ja: "名前を変更", en: "Rename" },
  "side.delete": { ja: "削除", en: "Delete" },
  "side.cancel": { ja: "キャンセル", en: "Cancel" },
  "side.delete_conv": { ja: "相談を削除しますか？", en: "Delete this conversation?" },
  "side.delete_saved": { ja: "登録を取り消しますか？", en: "Unsave this plan?" },
  "side.delete_note": {
    ja: "この相談は一覧から消えます。元には戻せません。研究用の記録は、匿名のまま残ります。",
    en: "This conversation will disappear from the list and cannot be restored. The anonymous research record is kept.",
  },
  "voice.input": { ja: "音声で入力", en: "Voice input" },
  "voice.stop": { ja: "録音を止める", en: "Stop recording" },
  "voice.listening": { ja: "聴いています…", en: "Listening…" },
  "voice.requesting": { ja: "マイクの許可を確認しています…", en: "Requesting microphone access…" },
  "voice.transcribing": { ja: "文字にしています…", en: "Transcribing…" },
  "voice.permission": { ja: "マイクの使用を許可してください", en: "Please allow microphone access." },
  "voice.no_device": { ja: "マイクが見つかりません", en: "No microphone found." },
  "voice.no_speech": {
    ja: "声が聞こえませんでした。もう一度お試しください",
    en: "No speech was detected. Please try again.",
  },
  "voice.too_many": {
    ja: "音声入力の回数が多すぎます。少し待ってからお試しください",
    en: "Too many voice input requests. Please wait and try again.",
  },
  "voice.unavailable": { ja: "音声入力は今使えません", en: "Voice input is currently unavailable." },
  "voice.failed": {
    ja: "うまく聞き取れませんでした。もう一度お試しください",
    en: "Couldn’t transcribe your speech. Please try again.",
  },
  "login.password": { ja: "パスワード", en: "Password" },
  "admin.summary": { ja: "登録者 {n}人・管理者 {m}人", en: "{n} users · {m} administrators" },
  "admin.elapsed": { ja: "経過 {n}秒", en: "Elapsed {n}s" },
  "admin.in_use": { ja: "使用中", en: "In use" },
  "admin.detailed_desc": { ja: "ていねいで正確・ゆっくり", en: "Thorough · slower" },
  "admin.fast_desc": { ja: "返事が速い", en: "Quicker replies" },
  "admin.all": { ja: "すべて", en: "All" },
  "admin.actions": { ja: "操作", en: "Actions" },
  "admin.you": { ja: "（あなた）", en: "(you)" },
  "admin.registered_short": { ja: "登録", en: "Joined" },
  "admin.active_short": { ja: "最終", en: "Active" },
  "admin.count_short": { ja: "会話", en: "Chats" },
  "admin.confirm_title": { ja: "変更の確認", en: "Confirm change" },
  "admin.demote_warning": {
    ja: "この人は管理画面を使えなくなります",
    en: "This person will lose access to the admin screen.",
  },
  "admin.title": { ja: "管理", en: "Admin" },
  "admin.denied": { ja: "管理者のみ使えます", en: "Administrators only" },
  "admin.back": { ja: "戻る", en: "Back" },
  "admin.users": { ja: "利用者", en: "Users" },
  "admin.filter": { ja: "呼び名で絞り込み", en: "Filter by name" },
  "admin.name": { ja: "呼び名", en: "Name" },
  "admin.created": { ja: "登録日", en: "Registered" },
  "admin.active": { ja: "最終利用", en: "Last active" },
  "admin.count": { ja: "会話数", en: "Conversations" },
  "admin.role": { ja: "ロール", en: "Role" },
  "admin.promote": { ja: "Admin にする", en: "Make Admin" },
  "admin.demote": { ja: "Member にする", en: "Make Member" },
  "admin.last": { ja: "最後の管理者のため変更できません", en: "The last administrator cannot be demoted" },
  "admin.confirm_role": { ja: "「{name}」さんを {role} にします。よろしいですか？", en: "Make {name} a {role}?" },
  "admin.more": { ja: "もっと見る（残り {n} 人）", en: "Show more ({n} remaining)" },
  "admin.model": { ja: "モデル", en: "Model" },
  "admin.detailed": { ja: "くわしく", en: "Detailed" },
  "admin.fast": { ja: "はやい", en: "Fast" },
  "admin.switch": { ja: "切り替える", en: "Switch" },
  "admin.confirm_model": {
    ja: "「{model}」に切り替えます。この間は全員の会話が止まります。よろしいですか？",
    en: "Switch to {model}? Everyone’s conversations will pause during the switch.",
  },
  "admin.switching": {
    ja: "切り替え中…40秒〜2分ほどかかります。この間は全員の会話が止まります",
    en: "Switching… this takes 40 seconds to 2 minutes. Everyone’s conversations are paused.",
  },
  "admin.starting": { ja: "起動中", en: "Starting" },
  "admin.switched_at": { ja: "最後の切り替え", en: "Last switched" },
  "admin.disabled": { ja: "モデル切り替えが設定されていないため使えません", en: "Model switching is not configured" },
  "admin.warning": {
    ja: "実地実験の期間中はモデルを固定してください（くわしく）。",
    en: "Keep the model fixed during field experiments (Detailed).",
  },
  "admin.current": { ja: "現在のモデル", en: "Current model" },
  "admin.loading": { ja: "読み込み中…", en: "Loading…" },
  "admin.retry": { ja: "再読み込み", en: "Reload" },
  "admin.confirm": { ja: "変更する", en: "Confirm" },
  "admin.cancel": { ja: "キャンセル", en: "Cancel" },
  "thought.title": { ja: "考えた内容", en: "Thoughts" },
  "thought.elapsed": { ja: "{n}秒考えました", en: "Thought for {n}s" },
  "timeline.evening": { ja: "夕方", en: "Evening" },
  "timeline.departure": { ja: "出発", en: "Departure" },
  "timeline.return": { ja: "帰着", en: "Return" },
  "timeline.duration": { ja: "所要 {d}", en: "Takes {d}" },
  "timeline.details": { ja: "詳しく見る", en: "View details" },
  "card.weather": { ja: "天気予報", en: "Weather forecast" },
  "card.pop": { ja: "降水確率", en: "Chance of rain" },
  "card.pop_band": { ja: "{a}–{b}時", en: "{a}–{b}h" },
  "card.temp_max": { ja: "最高 {n}°", en: "High {n}°" },
  "card.temp_min": { ja: "最低 {n}°", en: "Low {n}°" },
  "card.source": { ja: "気象庁", en: "Japan Meteorological Agency" },
  "card.issued": { ja: "{m}月{d}日{h}時発表", en: "issued {m}/{d} {h}:00" },
  "card.place": { ja: "場所の案内", en: "Place" },
  "card.season": { ja: "時期 {x}", en: "Season: {x}" },
  "card.add": { ja: "プランに入れる", en: "Add to plan" },
  "card.add_aria": { ja: "{title}をプランに入れる", en: "Add {title} to the plan" },
  "card.details_aria": { ja: "{title}を詳しく見る", en: "View details of {title}" },
  "timeline.same_place": { ja: "前の場所と同じ建物・敷地です", en: "Same place as the previous stop" },
  "timeline.travel": { ja: "タクシー・バスなどで約{n}分", en: "About {n} min by taxi or bus" },
  "timeline.estimate": { ja: "{label}（目安）", en: "{label} (estimate)" },
  "timeline.leg_aria": {
    ja: "{from}から{to}まで、{travel}。地図に経路を出す",
    en: "From {from} to {to}, {travel}. Show route on map",
  },
  "values.limit": { ja: "{n}つまで選べます", en: "You can choose up to {n}" },
  "values.done": { ja: "決定", en: "Done" },
  "values.answer_one": { ja: "「{a}」がいいです", en: '"{a}", please' },
  "values.answer_two": { ja: "「{a}」と「{b}」がいいです", en: '"{a}" and "{b}", please' },
  "plan.theme": { ja: "この日のテーマ", en: "Theme of the day" },
  "top.hero_alt": {
    ja: "水を張った象潟の田と島々の向こうに雪の残る鳥海山を描いた水彩イラスト",
    en: "Watercolor illustration of snow-capped Mt. Chokai beyond flooded rice fields and Kisakata islets",
  },

  "top.lead": {
    ja: "行きたい場所ややりたいことを話すと、鳥海での一日を一緒に考えます。",
    en: "Tell me where you'd like to go or what you'd like to do, and we'll plan your day in Chokai together.",
  },
  "top.start": { ja: "はじめる", en: "Get started" },
  "top.login": { ja: "登録済みの方はこちら", en: "Already registered? Sign in" },
  "top.research": {
    ja: "会話とプランは研究のために保存します。氏名や連絡先は入力しません。",
    en: "Conversations and plans are saved for research. Do not enter your real name or contact details.",
  },
  "top.ja": { ja: "JA", en: "JA" },
  "top.en": { ja: "EN", en: "EN" },

  "experience.options": { ja: "体験の候補", en: "Experience options" },
  "interest.options": { ja: "関心の候補", en: "Interest options" },
  "trace.plan.no_plan": { ja: "この条件では組めませんでした", en: "Couldn't build a plan under these conditions" },
  "plan.travel": { ja: "車で約{n}分", en: "About {n} min by car" },
  "plan.free_hours": { ja: "約{n}時間", en: "about {n} hr" },
  "plan.free_half_hours": { ja: "約{n}時間半", en: "about {n} hr" },
  "plan.free_minutes": { ja: "約{n}分", en: "about {n} min" },
  "plan.free_title": { ja: "自由時間", en: "Free time" },
  "plan.free_duration": { ja: "{title}（{duration}）", en: "{title} ({duration})" },
  "plan.lunch_food": { ja: "食事: {food}", en: "Food: {food}" },
  "plan.lunch_hours": { ja: "営業: {hours}", en: "Hours: {hours}" },
  "plan.lunch_current": { ja: "今のお昼", en: "Current" },
  "plan.lunch_switch": { ja: "ここに替える", en: "Switch" },
  "plan.lunch_experience": { ja: "楽しめること", en: "Experience" },
  "plan.lunch_closed": { ja: "休み", en: "Closed" },
  "plan.lunch_checks": { ja: "確認事項", en: "Things to check" },
  "plan.lunch_position": { ja: "お昼の場所を替える", en: "Change the lunch spot" },
  "plan.lunch_no_spot": { ja: "場所なし", en: "No spot" },
  "plan.lunch_tag": { ja: "お昼", en: "Lunch" },
  "plan.lunch_pin": { ja: "昼", en: "L" },
  "plan.excluded_heading": { ja: "入れなかった体験", en: "Excluded activities" },
  "trace.plan.need_experience": {
    ja: "あなたに合いそうな体験を探しました",
    en: "Looked for experiences that might suit you",
  },
  // 札の時間が何の時間か分かるように
  "experience.duration": { ja: "所要時間 {d}", en: "Takes {d}" },
  // 条件シートの日本語・英語。
  "conditions.adults": { ja: "大人だけ", en: "Adults only" },
  "conditions.preschool": { ja: "未就学", en: "Preschool" },
  "conditions.elementary_low": { ja: "小学1〜3年", en: "Grades 1\u20133" },
  "conditions.elementary_high": { ja: "小学4〜6年", en: "Grades 4\u20136" },
  "conditions.junior_high_plus": { ja: "中学生以上", en: "Junior high or older" },
  "conditions.available": { ja: "あり", en: "Available" },
  "conditions.no_car": { ja: "なし", en: "No car" },
  "conditions.effort_desc_easy": { ja: "木道や遊歩道を1〜2時間", en: "1–2 h on boardwalks and trails" },
  "conditions.effort_desc_normal": { ja: "山道を3〜5時間", en: "3–5 h on mountain paths" },
  "conditions.effort_desc_hard": { ja: "6時間以上の登山", en: "6+ h mountain climbing" },
  "conditions.last_date": { ja: "{date}まで選べます", en: "Dates available through {date}" },
  "conditions.easy": { ja: "らく", en: "Easy" },
  "conditions.normal": { ja: "ふつう", en: "Normal" },
  "conditions.hard": { ja: "しっかり", en: "Active" },
  "conditions.people": { ja: "{n}人", en: "{n} people" },

  "conditions.date": { ja: "いつ行きますか？", en: "When will you visit?" },
  "conditions.time": { ja: "時間を選ぶ", en: "Choose times" },
  "conditions.party": { ja: "だれと行きますか？", en: "Who is coming?" },
  "conditions.car": { ja: "車", en: "Car" },
  "conditions.areas": { ja: "エリア", en: "Areas" },
  "conditions.row_areas": { ja: "エリア", en: "Areas" },
  "conditions.areas_auto": { ja: "おまかせ", en: "Any area" },
  "conditions.reset_areas": { ja: "おまかせに戻す", en: "Reset to any area" },
  "area.kisakata_nakajimadai": { ja: "象潟・中島台", en: "Kisakata & Nakajimadai" },
  "area.nikaho_north": { ja: "仁賀保・金浦", en: "Nikaho & Konoura" },
  "area.honjo_yurihara": { ja: "本荘・西目・由利原", en: "Honjo, Nishime & Yurihara" },
  "area.hokodate_blueline": { ja: "鉾立・ブルーライン（山上）", en: "Hokodate & Blue Line (mountain)" },
  "area.yashima_haraigawa": { ja: "矢島・祓川・百宅", en: "Yashima, Haraigawa & Momoyake" },
  "area.yuza": { ja: "遊佐（吹浦・丸池様）", en: "Yuza (Fukura & Maruike-sama)" },
  "area.sakata_yunodai": { ja: "酒田・湯ノ台", en: "Sakata & Yunodai" },
  "area.tobishima": { ja: "飛島", en: "Tobishima" },
  "conditions.effort": { ja: "体力", en: "Activity level" },
  "conditions.interest": { ja: "関心", en: "Interests" },
  "conditions.apply": { ja: "決定", en: "Done" },
  "conditions.rebuild": { ja: "この条件で組み直す", en: "Rebuild plan with these conditions" },
  "conditions.pending_suffix": { ja: "（未反映）", en: " (not applied yet)" },
  "conditions.close": { ja: "閉じる", en: "Close" },
  "conditions.summary_car": { ja: "車あり", en: "car" },
  "conditions.summary_no_car": { ja: "車なし", en: "no car" },
  "conditions.summary_origin": { ja: "{v}発", en: "From {v}" },
  "conditions.summary_effort": { ja: "体力{v}", en: "effort: {v}" },
  "conditions.heading": { ja: "このプランの条件", en: "Conditions for this plan" },
  "conditions.change": { ja: "変える", en: "Change" },
  "conditions.not_selected": { ja: "未選択", en: "Not selected" },
  "conditions.route_round": { ja: "{v}発着", en: "Start & finish: {v}" },
  "conditions.route_from": { ja: "{v}発", en: "From {v}" },
  "conditions.route_one_way": { ja: "{a}発・{b}着", en: "Start: {a} · Finish: {b}" },
  "conditions.row_date": { ja: "日にち", en: "Date" },
  "conditions.row_origin": { ja: "出発・到着", en: "Start & finish" },
  "conditions.row_time": { ja: "時間", en: "Time" },
  "conditions.row_party": { ja: "人数", en: "Party" },
  "conditions.row_car": { ja: "車", en: "Car" },
  "conditions.row_effort": { ja: "体力", en: "Activity level" },
  "conditions.row_interest": { ja: "関心", en: "Interests" },
  "conditions.row_mode": { ja: "移動手段", en: "Travel mode" },
  "proposal.label": { ja: "案{n}", en: "Proposal {n}" },
  "proposal.previous": { ja: "前の案", en: "Previous proposal" },
  "proposal.next": { ja: "次の案", en: "Next proposal" },
  "proposal.latest": { ja: "最新へ", en: "Latest" },
  "conditions.today": { ja: "今日", en: "Today" },
  "conditions.tomorrow": { ja: "明日", en: "Tomorrow" },
  "conditions.saturday": { ja: "今度の土曜", en: "Next Saturday" },
  "conditions.sunday": { ja: "今度の日曜", en: "Next Sunday" },
  "conditions.start": { ja: "出発", en: "Departure" },
  "conditions.end": { ja: "終了", en: "Finish" },
  "conditions.now": { ja: "今から", en: "Now" },
  "trace.plan.need_question": { ja: "次に伺うことを決めました", en: "Decided what to ask next" },
  "intake.skip": { ja: "決めずに進める", en: "Skip for now" },
  "intake.any_time": { ja: "時間は決めずに進めます", en: "Skip the time for now." },
  "conditions.sunset": { ja: "日の入りまで", en: "Until sunset" },
  "conditions.decrease_people": { ja: "人数を減らす", en: "Decrease party size" },
  "conditions.increase_people": { ja: "人数を増やす", en: "Increase party size" },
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
    ja: "接続できませんでした。通信が不安定な可能性があります。接続を確かめて、もう一度送れます。",
    en: "Couldn't connect. Your connection may be unstable. Check it and send again.",
  },
  "err.http": {
    ja: "答えを受け取れませんでした。処理を完了できなかったため、もう一度送ってください。",
    en: "Couldn't receive an answer because processing did not complete. Please send again.",
  },
  "err.stream_failed": {
    ja: "答えを受け取れませんでした。通信が不安定な可能性があります。もう一度送れます。",
    en: "Couldn't receive an answer. Your connection may be unstable. You can send again.",
  },
  "err.stream_unreadable": {
    ja: "答えを表示できませんでした。届いた内容を読み取れなかったため、もう一度送ってください。",
    en: "Couldn't display the answer because its contents could not be read. Please send again.",
  },
  "err.server": {
    ja: "答えを作れませんでした。原因を確認できていません。入力した内容は残っています。もう一度送ってください。",
    en: "Couldn't create an answer. The cause is unclear. Your input is still here. Please send again.",
  },
  "err.stream_cut": {
    ja: "答えが途中で途切れました。通信が不安定なときに起きます。もう一度送ってください。",
    en: "The answer was cut off. This can happen when the connection is unstable. Please send again.",
  },
  "err.plan_update": {
    ja: "プランを更新できませんでした。変更を反映できなかったため、このプランの条件を確かめて、もう一度試せます。",
    en: "Couldn't update the plan because the changes could not be applied. Check the plan conditions and try again.",
  },
  "err.plan_update_detail": {
    ja: "プランを更新できませんでした。変更を反映できなかったため、このプランの条件を確かめて、もう一度試せます。",
    en: "Couldn't update the plan because the changes could not be applied. Check the plan conditions and try again.",
  },
  "err.no_conversation": {
    ja: "プランを更新できませんでした。会話が見つかりません。",
    en: "Couldn't update the plan. The conversation wasn't found.",
  },

  // --- 登録 ---
  "register.title": { ja: "はじめての方", en: "New here" },
  "register.lead": {
    ja: "呼び名を決めます（次回のログインに使います）",
    en: "Choose a name to register.",
  },
  "register.name": { ja: "呼び名（次回のログインに使います）", en: "Name (you'll use it to sign in next time)" },
  "register.help": {
    ja: "ほかの人と重ならない名前にします。アンケートにもこの名前を書きます",
    en: "Pick a name others are unlikely to use. You'll also write it on the survey.",
  },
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
    ja: "関心のあるものを選べます。「あとで決める」でも始められます",
    en: "Pick what you like. I'll ask how you'd like to spend the day when we plan. You can also start with \"Decide later\".",
  },
  "onboarding.count": { ja: "選んだ数：", en: "Selected: " },
  "onboarding.start": { ja: "はじめる", en: "Start" },
  "onboarding.later": { ja: "あとで決める", en: "Decide later" },

  // --- チャット ---
  "chat.greeting": {
    ja: "行きたい場所や、やってみたいことから、鳥海国定公園での一日をいっしょに考えます。",
    en: "Tell me where you'd like to go or what you'd like to do. I'll help you plan a day in Chokai Quasi-National Park.",
  },
  "chat.scope": {
    ja: "宿泊・ほかの地域は対象外です",
    en: "Overnight stays and other regions are outside the scope.",
  },
  "proposal.load_failed": { ja: "案の一覧を読み込めませんでした", en: "Couldn't load the list of proposals" },
  "proposal.retry": { ja: "もう一度", en: "Try again" },
  "map.show_whole": { ja: "出発地を含めて全体を表示", en: "Show whole trip" },
  "map.load_failed": {
    ja: "地図を読み込めません。行程の一覧は使えます",
    en: "The map can't load. The itinerary list still works.",
  },
  "map.retry": { ja: "もう一度", en: "Try again" },
  // 例は「プランの相談」2つと「質問」2つ（質問と計画の両方のシステムだと分かるように）。
  // 季節で変わらない例にする（祓川ヒュッテなどは期間外になる）。
  "chat.plan_entry": { ja: "日帰りプランを組む", en: "Plan a day trip" },
  "chat.plan_description": {
    ja: "日にちや出発地を聞きながら、1 日の行程を組みます",
    en: "I'll ask about the date and starting point, then build a one-day itinerary.",
  },
  "chat.ask_entry": { ja: "鳥海国定公園について聞く", en: "Ask about the park" },
  "chat.ask_description": {
    ja: "場所・行き方・天気・季節の見どころなど",
    en: "Places, access, weather, what's in season.",
  },
  "chat.ask_placeholder": {
    ja: "例：元滝伏流水までどれくらい歩く？",
    en: "For example: How long is the walk to Mototaki Falls?",
  },
  "chat.season_question": { ja: "今の時期の見どころは？", en: "What's in season now?" },
  "chat.starter1": {
    ja: "今度の週末、車で日帰りのプランを組んで",
    en: "Plan a day trip by car this weekend",
  },
  "chat.starter2": {
    ja: "子どもと雨でも楽しめる半日のプランを考えて",
    en: "Plan a half day with kids that works in the rain",
  },
  "chat.starter3": { ja: "丸池様ってどんなところ？", en: "What is Maruike-sama like?" },
  "chat.starter4": {
    ja: "鳥海山の登山口はどこにありますか？",
    en: "Where are the trailheads for Mt. Chokai?",
  },
  "chat.placeholder": { ja: "質問や、行きたい日の相談をどうぞ", en: "Ask a question or plan your day" },
  // 狭い画面（320〜430px）で 1 行に収まる短い案内文
  "chat.placeholder_short": { ja: "質問や相談をどうぞ", en: "Ask or plan your day" },
  "chat.examples": { ja: "たとえば", en: "For example" },
  "model.switching": { ja: "切り替え中…", en: "Switching…" },
  "model.note": { ja: "モデルは管理者が切り替えます", en: "The administrator sets the model" },
  "model.admin": { ja: "管理画面で切り替える", en: "Change in admin settings" },
  "model.menu": { ja: "モデル", en: "Model" },
  "chat.send": { ja: "送信", en: "Send" },
  "chat.error": {
    ja: "通信エラーが発生しました。もう一度お試しください。",
    en: "A connection error occurred. Please try again.",
  },
  // サーバのエラーの code（ErrorEvent.code・X-Error-Code）。日本語はサーバの文と同じ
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
  "chat.err.unauthenticated": {
    ja: "ログインしていません",
    en: "You are not logged in.",
  },
  "chat.err.admin_required": {
    ja: "管理者のみ使えます",
    en: "Only administrators can use this.",
  },
  "chat.err.password_required": {
    ja: "パスワードを入力してください",
    en: "Please enter the password.",
  },
  "chat.err.password_wrong": {
    ja: "パスワードが違います",
    en: "The password is incorrect.",
  },
  "chat.err.too_many_attempts": {
    ja: "試行が多すぎます。しばらくしてからもう一度お試しください",
    en: "Too many attempts. Please try again later.",
  },
  "chat.err.name_taken": {
    ja: "その呼び名はすでに使われています",
    en: "That name is already taken.",
  },
  "chat.err.name_not_found": {
    ja: "その呼び名は登録されていません",
    en: "That name isn't registered.",
  },
  "chat.err.validation_error": {
    ja: "入力の内容を確かめてください",
    en: "Please check what you entered.",
  },
  "chat.err.invalid_action": {
    ja: "その操作はできませんでした",
    en: "That action couldn't be applied.",
  },
  "chat.err.not_savable": {
    ja: "このプランは登録できません",
    en: "This plan can't be saved.",
  },
  "chat.err.unsupported_media_type": {
    ja: "対応していない形式です",
    en: "That format isn't supported.",
  },
  "chat.err.empty_body": {
    ja: "内容が空です",
    en: "Nothing was sent.",
  },
  "chat.err.invalid_content_length": {
    ja: "送られた内容の大きさが正しくありません",
    en: "The size of what was sent is invalid.",
  },
  "chat.err.stt_too_many": {
    ja: "音声入力が続けて使われています。少し待ってからお試しください",
    en: "Voice input is being used too often. Please wait a moment.",
  },
  "chat.err.stt_unavailable": {
    ja: "いま音声入力は使えません",
    en: "Voice input isn't available right now.",
  },
  "chat.err.stt_failed": {
    ja: "音声を文字にできませんでした",
    en: "Couldn't turn the audio into text.",
  },
  "chat.err.stt_too_long": {
    ja: "音声が長すぎます",
    en: "The recording is too long.",
  },
  "chat.err.stt_too_large": {
    ja: "音声のサイズが大きすぎます",
    en: "The recording is too large.",
  },
  "chat.err.not_found": {
    ja: "見つかりません",
    en: "Not found.",
  },
  "chat.err.snapshot_not_found": {
    ja: "プランが見つかりません",
    en: "The plan wasn't found.",
  },
  "chat.err.saved_plan_not_found": {
    ja: "登録したプランが見つかりません",
    en: "The saved plan wasn't found.",
  },
  "chat.err.source_not_found": {
    ja: "出典が見つかりません",
    en: "The source wasn't found.",
  },
  "chat.err.user_not_found": {
    ja: "利用者が見つかりません",
    en: "The user wasn't found.",
  },
  "chat.err.last_admin": {
    ja: "管理者が1人もいなくなるため変更できません",
    en: "This can't be changed because there would be no administrator left.",
  },
  "chat.err.duplicate_saved_plan": {
    ja: "同じ内容のプランが登録済みです",
    en: "A plan with the same content is already saved.",
  },
  "chat.err.profile_conflict": {
    ja: "モデルを切り替え中、または切り替えできません",
    en: "The model is switching or can't be switched right now.",
  },
  "chat.err.cancelled": {
    ja: "この送信は取り消されました",
    en: "This request was cancelled.",
  },
  "chat.err.turn_already_sent": {
    ja: "同じ発話はもう送ってあります",
    en: "That message has already been sent.",
  },
  "chat.err.model_switching": {
    ja: "いまモデルを切り替えています。少し待ってからもう一度送ってください。",
    en: "The model is being switched. Please wait a moment and send again.",
  },
  "chat.err.db_unavailable": {
    ja: "保存先に接続できません。しばらくしてからもう一度お試しください。",
    en: "Couldn't reach the data store. Please try again later.",
  },
  "chat.err.method_not_allowed": {
    ja: "この操作は使えません",
    en: "That operation isn't allowed.",
  },
  "chat.err.http_error": {
    ja: "リクエストを完了できませんでした",
    en: "The request couldn't be completed.",
  },
  "chat.err.internal_error": {
    ja: "サーバー内でエラーが起きました。もう一度お試しください",
    en: "A server error occurred. Please try again.",
  },
  "chat.empty_answer": {
    ja: "答えを表示できませんでした。回答の内容が届かなかったため、もう一度送ってください。",
    en: "Couldn't display an answer because no answer content arrived. Please send again.",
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
  "side.has_plan": { ja: "プランあり", en: "Has plan" },
  "side.today": { ja: "今日", en: "Today" },
  "side.yesterday": { ja: "昨日", en: "Yesterday" },
  "side.menu": { ja: "メニュー", en: "Menu" },
  "chat.thinking": { ja: "ご要望を読んでいます…", en: "Reading your request…" },
  "chat.thinking_search": { ja: "鳥海の情報を探しています…", en: "Looking through Chokai's information…" },
  "chat.thinking_plan": { ja: "プランを組み立てています…", en: "Putting your plan together…" },
  "chat.rebuilding": { ja: "プランを組み直しています…", en: "Rebuilding the plan…" },
  "chat.scroll_bottom": { ja: "最下部へ移動", en: "Scroll to bottom" },
  "chat.disclaimer": {
    ja: "参考情報です。料金・運行は公式でご確認ください",
    en: "For reference only. Check official sources for prices and services.",
  },
  "chat.account": { ja: "{name} さんのアカウント", en: "Account: {name}" },
  "crash.title": { ja: "表示中に問題が起きました", en: "Something went wrong while showing this page" },
  "crash.hint": { ja: "読み込み直すと直ることがあります。", en: "Reloading often fixes it." },
  "crash.reload": { ja: "読み込み直す", en: "Reload" },
  "crash.part": { ja: "この部分を表示できませんでした", en: "Couldn't show this part" },
  "chat.logout": { ja: "ログアウト", en: "Log out" },
  "chat.language": { ja: "表示の言語", en: "Language" },
  "chat.lang_failed": {
    ja: "言語を切り替えられませんでした",
    en: "Couldn't change the language",
  },

  // --- ツールのトレース・出典 ---
  "trace.search.running": { ja: "公園の資料を調べています：{q}", en: "Searching park information: {q}" },
  "trace.search.running.no_query": { ja: "公園の資料を調べています", en: "Searching park information" },
  "trace.search.presearch": {
    ja: "場所が書かれていないので、候補の場所ごとに探しています：{q}",
    en: "No place was named, so I'm searching each likely place: {q}",
  },
  "trace.search.presearch.no_query": {
    ja: "場所が書かれていないので、候補の場所ごとに探しています",
    en: "No place was named, so I'm searching each likely place",
  },
  "trace.search.done": { ja: "公園の資料を調べました：{q}", en: "Searched park information: {q}" },
  "trace.search.done.no_query": { ja: "公園の資料を調べました", en: "Searched park information" },
  "trace.search.presearch_done": {
    ja: "場所が書かれていないので、候補の場所ごとに探しました：{q}",
    en: "No place was named, so I searched each likely place: {q}",
  },
  "trace.search.presearch_done.no_query": {
    ja: "場所が書かれていないので、候補の場所ごとに探しました",
    en: "No place was named, so I searched each likely place",
  },
  "trace.edit.running": { ja: "プランを直しています…", en: "Updating the plan…" },
  "trace.edit.done": { ja: "プランを直しました", en: "Updated the plan" },
  "trace.weather.running": { ja: "予報を確かめています…", en: "Checking the forecast…" },
  "trace.weather.done": { ja: "予報を確かめました", en: "Checked the forecast" },
  "trace.plan.running": { ja: "プランを組み立てています…", en: "Putting your plan together…" },
  "trace.plan.done": { ja: "プランを組みました", en: "Built the plan" },
  "trace.plan.need_date": { ja: "次に伺うことを決めました", en: "Decided what to ask next" },
  "trace.plan.need_time": { ja: "次に伺うことを決めました", en: "Decided what to ask next" },
  "trace.plan.day_over": {
    ja: "その日はもう組めないので、別の日を伺うことにしました",
    en: "That day is nearly over, so I decided to ask for another day",
  },
  "trace.plan.none": { ja: "この条件では組めませんでした", en: "Couldn't build one under these conditions" },
  "trace.scope.running": {
    ja: "ご案内できる範囲かを確かめています",
    en: "Checking whether this is something we can help with",
  },
  "trace.scope.done": {
    ja: "ご案内できる範囲かを確かめました",
    en: "Checked whether this is something we can help with",
  },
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
    en: '"{from}" is an alias, so I checked "{to}"',
  },
  "trace.queue": { ja: "順番待ち：あと {n} 人", en: "In queue: {n} people ahead" },
  "trace.read.running": { ja: "ご要望を読んでいます…", en: "Reading your request…" },
  "trace.read.done": { ja: "ご要望を読みました", en: "Read your request" },
  "trace.compose.running": { ja: "調べた内容をまとめています", en: "Putting together what I found" },
  "trace.compose.done": { ja: "調べた内容をまとめました", en: "Put together what I found" },
  "trace.reply.running": { ja: "返事を書いています", en: "Writing the reply" },
  "trace.reply.done": { ja: "返事を書きました", en: "Wrote the reply" },
  "trace.revise": {
    ja: "資料と突き合わせて言い直しました",
    en: "Re-checked against the park's materials and reworded",
  },
  "trace.summary_plan": { ja: "どう組んだか", en: "How I planned it" },
  "trace.action.read.running": { ja: "ご要望を読んでいます…", en: "Reading your answer…" },
  "trace.action.read.done": { ja: "ご要望を読みました", en: "Read your answer" },
  "trace.action.experience.running": {
    ja: "あなたの関心に合う体験を探しています…",
    en: "Looking for experiences that match your interests…",
  },
  "trace.action.experience.done": {
    ja: "あなたの関心に合う体験を探しました",
    en: "Looked for experiences that match your interests",
  },
  "trace.action.weather.running": {
    ja: "その日の天気と季節を確かめています…",
    en: "Checking the weather and season for that day…",
  },
  "trace.action.weather.done": {
    ja: "その日の天気と季節を確かめました",
    en: "Checked the weather and season for that day",
  },
  "trace.action.availability.running": {
    ja: "条件に合う体験を選んでいます…",
    en: "Choosing experiences that fit your conditions…",
  },
  "trace.action.availability.done": {
    ja: "この日に行ける体験にしぼりました",
    en: "Narrowed down to experiences available that day",
  },
  "trace.action.travel.running": { ja: "移動の時間を計算しています…", en: "Calculating travel times…" },
  "trace.action.travel.done": { ja: "移動の時間を計算しました", en: "Calculated travel times" },
  "trace.action.lunch.running": { ja: "お昼の場所を選んでいます…", en: "Choosing a lunch spot…" },
  "trace.action.lunch.done": { ja: "お昼の場所を選びました", en: "Chose a lunch spot" },
  "trace.action.next_question.running": { ja: "次に伺うことを決めています…", en: "Deciding what to ask next…" },
  "trace.action.next_question.done": { ja: "次に伺うことを決めました", en: "Decided what to ask next" },
  "trace.action.plan.running": { ja: "プランを組み立てています…", en: "Building the plan…" },
  "trace.action.plan.done": { ja: "プランを組み立てました", en: "Built the plan" },
  "trace.action.compose.running": { ja: "返事を書いています…", en: "Writing the reply…" },
  "trace.action.compose.done": { ja: "返事を書きました", en: "Wrote the reply" },
  "trace.summary": { ja: "どう調べたか", en: "How I looked into it" },

  // --- プランの共通部品 ---
  "plan.dated_title": { ja: "{date}のプラン", en: "Plan for {date}" },
  "plan.area_label": { ja: "エリア：{area}", en: "Area: {area}" },
  "map.travel_estimate": {
    ja: "移動時間は道路の距離からの目安です。",
    en: "Travel times are estimates based on road distance.",
  },
  "plan.day_safety": {
    ja: "通行止め・季節閉鎖・クマの出没は当日に確認してください。",
    en: "Check road closures, seasonal closures and bear sightings on the day.",
  },
  "plan.title": { ja: "プラン", en: "Plan" },
  paren: { ja: "（{x}）", en: " ({x})" },
  sep: { ja: "・", en: "·" },
  colon: { ja: "：", en: ": " },
  "plan.new_tab": { ja: "（新しいタブで開きます）", en: " (opens in a new tab)" },
  "plan.reason_matches": { ja: "合っている条件", en: "Matches" },
  "plan.why": { ja: "理由", en: "Why" },
  "plan.check_at": { ja: "確認先: ", en: "Check: " },
  "plan.fold_other": { ja: "ほかの確認（{n}件）", en: "Other checks ({n})" },
  "plan.fold_all": { ja: "確認すること（{n}件）", en: "Things to check ({n})" },
  "plan.level.stop": { ja: "中止", en: "Stop" },
  "plan.level.caution": { ja: "注意", en: "Caution" },
  "plan.level.check": { ja: "確認", en: "Check" },
  "chat.count_left": { ja: "あと{n}字", en: "{n} characters left" },
  "chat.count_over": { ja: "{n}字超えています（上限{max}字）", en: "{n} characters over (limit {max})" },
  "chat.too_long": {
    ja: "長すぎます。{max}字までにして、もう一度送ってください",
    en: "That's too long. Please keep it within {max} characters and send again.",
  },
  "side.action_failed": { ja: "操作できませんでした", en: "Couldn't do that" },
  // 狭い画面（320〜430px）で 1 行に収まる短い案内文
  "chat.ask_placeholder_short": { ja: "例：元滝まで何分？", en: "e.g. Mototaki walk?" },
  "chat.free_answer_placeholder_short": { ja: "この問いへの答え", en: "Your answer" },
  "chat.working": { ja: "返答を作っています", en: "Working on the reply" },
  "chat.stopped_unsaved": {
    ja: "途中で止めたので、この返答は会話に残りません",
    en: "You stopped this reply, so it won't be kept in the conversation.",
  },
  "chat.cancel_failed": {
    ja: "送信を取り消せませんでした。この発話は履歴に残ります",
    en: "Couldn't cancel; this message stays in the history",
  },
  "chat.stop": { ja: "止める", en: "Stop" },
  "chat.free_answer_placeholder": { ja: "この問いへの答え", en: "Type your answer to this question" },
  "chat.free_answer": { ja: "自由に書く", en: "Write my own" },
  "chat.place_search_placeholder": { ja: "施設名・駅名・地名（例：象潟駅）", en: "Facility, station or area" },
  "plan.forecast_rain": { ja: "雨の予報", en: "Rain forecast" },
  "plan.forecast_fair": { ja: "晴れの予報", en: "Fair forecast" },
  "plan.weather_pop": { ja: "降水確率{pop}%", en: "{pop}%" },
  "plan.weather_none": {
    ja: "予報はまだ出ていません（晴れの前提で組んでいます）",
    en: "No forecast yet (planned assuming fair weather)",
  },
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
  "plan.unpin_aria": { ja: "「{title}」の固定を外す", en: 'Unpin "{title}"' },
  "plan.pin_aria": { ja: "「{title}」を固定する", en: 'Pin "{title}"' },
  "plan.pinned": { ja: "固定中", en: "Pinned" },
  "plan.pin": { ja: "固定", en: "Pin" },
  "plan.remove_aria": { ja: "「{title}」を外す", en: 'Remove "{title}"' },
  "plan.remove": { ja: "外す", en: "Remove" },
  "plan.remove_reasons": { ja: "外す理由", en: "Reason for removing" },
  "plan.remove_lead": {
    ja: "外す理由は次の提案に使います（理由なしでも外せます）",
    en: "Why remove it? (used for the next suggestion)",
  },
  "plan.reason.not_interested": { ja: "興味がない", en: "Not interested" },
  "plan.reason.too_hard": { ja: "きつそう", en: "Looks too hard" },
  "plan.reason.visited": { ja: "行ったことがある", en: "Been there" },
  "plan.reason.none": { ja: "理由なしで外す", en: "Just remove" },
  "plan.cancel": { ja: "やめる", en: "Cancel" },
  "plan.instead": { ja: "代わりに: ", en: "Instead: " },
  "plan.dismissed": { ja: "外した体験（{n}件）", en: "Removed ({n})" },
  "plan.dismissed_reason": { ja: "外した理由: ", en: "Reason: " },
  "plan.restore_aria": { ja: "「{title}」を候補に戻す", en: 'Put "{title}" back' },
  "plan.restore": { ja: "戻す", en: "Restore" },
  "plan.day_checks": { ja: "当日に確かめること（{n}件）", en: "Check on the day ({n})" },
  "plan.applies_to": { ja: "対象: ", en: "For: " },
  "plan.new_conv_lead": {
    ja: "別の日の相談は新しい相談として始めると、前の予定と混ざりません。",
    en: "Start a new conversation for another day so it does not mix with this plan.",
  },
  "plan.new_conv": { ja: "新しい相談を始める", en: "Start a new conversation" },
  "plan.saved": { ja: "登録しました", en: "Saved" },
  "plan.already_saved": { ja: "登録済みです", en: "Already saved" },
  "plan.saved_where": {
    ja: "（メニューの「登録したプラン」で見られます）",
    en: '(see "Saved plans" in the menu)',
  },
  "plan.save": { ja: "このプランを登録", en: "Save this plan" },
  "plan.save_failed": {
    ja: "登録できませんでした。もう一度お試しください",
    en: "Couldn't save. Please try again",
  },
  "plan.nothing": {
    ja: "この条件で組める体験が見つかりませんでした。このプランの条件を変えてみてください。",
    en: "No activities fit these conditions. Try changing the conditions for this plan.",
  },
  "conditions.origin": { ja: "出発", en: "From" },
  "conditions.here": { ja: "現在地", en: "Your location" },
  "conditions.return_trip": { ja: "到着地を出発地と同じにする", en: "Finish back at the start" },
  "origin.answer": { ja: "現在地から", en: "From my current location" },
  "plan.departure": { ja: "{time} 出発　{label}", en: "{time} Depart · {label}" },
  "plan.return": { ja: "{time} 帰着　{label}（車で約{n}分）", en: "{time} Back at {label} (about {n} min by car)" },
  "plan.map_loading": { ja: "地図を読み込んでいます…", en: "Loading the map…" },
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
  "plan.view_full": { ja: "プランを見る", en: "View plan" },
  "plan.updated_note": { ja: "（プランを更新しました：{note}）", en: "(Plan updated: {note})" },
  "plan.date": { ja: "{m}月{d}日{wd}", en: "{wd}{m} {d}" },
  "plan.date_wd": { ja: "（{wd}）", en: "{wd}, " },

  // --- 地図・ルート ---
  "map.aria": { ja: "プランの地図（番号はカードの番号）", en: "Plan map (numbers match the cards)" },
  "map.show_attribution": { ja: "地図の出典を表示", en: "Show map attribution" },
  "map.gsi": { ja: "地理院タイル", en: "GSI Tiles" },
  // 車・徒歩の表示。
  "route.mode_car": { ja: "車", en: "Car" },
  "route.mode_walk": { ja: "徒歩", en: "Walk" },
  "route.leg_label_walk": { ja: "徒歩 約{min}分", en: "approx. {min} min on foot" },
  "route.walk_long": {
    ja: "徒歩では遠い区間があります（車の利用を想定した行程です）",
    en: "Some legs are long on foot; this plan assumes a car.",
  },
  "route.tap": { ja: "地図をタップして選ぶ", en: "Tap the map" },
  "route.locating": { ja: "現在地を確かめています…", en: "Finding your location…" },
  "route.start": { ja: "出発", en: "Start" },
  "route.legs": { ja: "区間ごとの移動時間", en: "Travel time per leg" },
  "route.leg_label": { ja: "車 約{min}分", en: "approx. {min} min by car" },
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
  "saved.empty": {
    ja: "まだ登録したプランはありません。相談でプランを組み、「このプランを登録」で残せます",
    en: "No saved plans yet. Build a plan in a conversation and keep it with “Save this plan”.",
  },
  "saved.at": { ja: "{at} に登録", en: "Saved {at}" },
  "saved.confirm": { ja: "このプランを削除しますか？", en: "Delete this plan?" },
  "saved.cancel": { ja: "やめる", en: "Cancel" },
  "saved.delete_confirm": { ja: "削除する", en: "Delete" },
  "saved.delete": { ja: "削除", en: "Delete" },
  "saved.back_to_list": { ja: "一覧へ戻る", en: "Back to list" },
  "saved.detail": { ja: "登録したプラン", en: "Saved plan" },
  "app.logout_failed": {
    ja: "ログアウトできませんでした。通信を確認して、もう一度お試しください",
    en: "Couldn't log out. Check your connection and try again.",
  },
  "saved.start": { ja: "相談を始める", en: "Start a conversation" },
  "login.pending": { ja: "ログイン中…", en: "Logging in…" },
  "register.pending": { ja: "登録中…", en: "Registering…" },
  "plan.saving": { ja: "登録中…", en: "Saving…" },
  "side.retry": { ja: "もう一度読み込む", en: "Load again" },
  // 隠し機能：ホームの木
  "home.tree": { ja: "ブナの木", en: "Beech tree" },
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
  return text.replace(/\{(\w+)\}/g, (m, name: string) => (name in params ? String(params[name]) : m));
}

/** サーバの文が文でない code（コードそのもの・検証エラーの英語メッセージ）。日本語でも辞書の文を使う。 */
const DICT_ONLY: ReadonlySet<string> = new Set(["chat_busy", "chat_capacity", "validation_error"]);

/**
 * サーバのエラーの文を利用者の言語で。code が辞書（chat.err.<code>）にあれば、英語は常にその文。
 * 日本語はサーバの文（上限の字数なども入る）を使い、文が無い・code そのもの・DICT_ONLY の code のときだけ辞書の文。
 * 辞書に無い code・code が無いときは、最後の手段としてサーバの文のまま。
 */
export function errorText(code: string | null | undefined, serverText: string): string {
  const key = `chat.err.${code ?? ""}`;
  if (!code || !(key in DICT)) return serverText;
  if (current === "ja" && serverText && serverText !== code && !DICT_ONLY.has(code)) return serverText;
  return t(key as TKey);
}

/** "en" / "ja" 以外（null・古いサーバの欠け）は null。 */
export function asLang(v: unknown): Lang | null {
  return v === "en" || v === "ja" ? v : null;
}

/**
 * ログイン前の初期値：navigator.language が ja* なら ja、ほかの言語は en（無い・空は ja）。
 * 中国語・韓国語などの端末で日本語の登録画面にしない（サーバの Accept-Language と同じ規則）。
 */
export function detectLang(navLang?: string | null): Lang {
  const l = (navLang ?? (typeof navigator !== "undefined" ? navigator.language : undefined) ?? "").trim().toLowerCase();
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
