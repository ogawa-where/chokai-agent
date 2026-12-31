"""コードが作る文の辞書（ja / en）。

利用者に見せる文のうち、コードが組み立てるもの（プランの注記・チップ・前提の1行・変化の1行・聞き返し・
エラーの文・計画の定型文の規則）はここに1つにまとめ、`t(key, lang, **kw)` で選ぶ。日本語は今までの文と
1字も変えない（golden テスト）。英語は短く、日付は "Sat 10/18"、時刻は "14:00"（文の中の 14時 だけ "2 pm"）。

ここに無いもの（日本語のまま）:
- LLM に向けた文（INSTRUCTION_*・POST_PLAN_INSTRUCTION・plan_block_text・summarize_payload・ツールの結果・
  システムプロンプト）。LLM は発話の言語で答える（lang.py）
- 判定規則103件の文（gate_rules.json の text / text_en。render.rule_text が選ぶ）
- データの名前（体験名・場所名・気象庁の天気の文・出典の名前）。体験名に英語名は無い
  （気象庁の天気の文は、英語の前提の1行でだけ weather_text の語の表で訳す。判定の文に入るデータの文
  ——交通の名前・受付・運賃・休業日の原文——は英語の文の中で引用符に入れる：arg_text の ("q", …)）
"""

from __future__ import annotations

import logging
import re
import sys

logger = logging.getLogger(__name__)

LANGS = ("ja", "en")
# テストでは知らない key を KeyError にする（書き間違いを落とす）。本番は key をそのまま返して止めない
STRICT = "pytest" in sys.modules


def _rule(
    id_: str, what: tuple[str, str], do: tuple[str, str], why: tuple[str, str] | None = None
) -> dict[str, dict[str, str]]:
    out = {f"rule.{id_}.what": {"ja": what[0], "en": what[1]}, f"rule.{id_}.do": {"ja": do[0], "en": do[1]}}
    if why is not None:
        out[f"rule.{id_}.why"] = {"ja": why[0], "en": why[1]}
    return out


MESSAGES: dict[str, dict[str, str]] = {
    "intake.topic": {"ja": "{topic}ですね。", "en": "{topic}, then."},
    "intake.rain_concern": {"ja": "雨が心配なんですね", "en": "You are worried about rain"},
    "intake.ask.effort": {"ja": "どのくらい歩きますか？", "en": "How much walking suits you?"},
    "intake.ask.walk": {"ja": "少し長い歩きも入れますか？", "en": "Shall I include some longer walks?"},
    "intake.ask.rain": {"ja": "雨の日は屋内中心にしますか？", "en": "Shall I keep rainy days mostly indoors?"},
    "intake.ask.peak": {"ja": "見ごろの場所を優先しますか？", "en": "Shall I put seasonal highlights first?"},
    "intake.ask.booking": {"ja": "予約して行けそうですか？", "en": "Will you be able to book it?"},
    "intake.ask.bear": {"ja": "この体験を入れますか？", "en": "Shall I include this experience?"},
    "intake.ask.repeat": {
        "ja": "今回は別の場所を中心にしますか？",
        "en": "Shall I focus on different places this time?",
    },
    "intake.ask.has_car": {"ja": "車を使いますか？", "en": "Will you use a car?"},
    "intake.ask.interest": {"ja": "どんなことをしてみたいですか？", "en": "What would you like to do?"},
    "intake.ask.default": {"ja": "どちらにしますか？", "en": "Which would you prefer?"},
    # カードの見出し（「近いものを2つまで選んでください」）と重ならない1文
    "intake.help.choose": {
        "ja": "迷ったら、いちばん近いものだけで大丈夫です。",
        "en": "If you're unsure, just the closest one is fine.",
    },
    "intake.help.omakase": {
        "ja": "決めにくければ「おまかせ」で進めます。",
        "en": "If choosing is difficult, you can leave it to me.",
    },
    "intake.help.values": {
        "ja": "どんなふうに過ごしたいかで、立ち寄る場所を選びます。",
        "en": "This helps me choose places for the kind of day you want.",
    },
    "intake.help.experience": {
        "ja": "中心にする体験を一つ選びます。",
        "en": "Choose one experience to build the day around.",
    },
    "intake.help.party": {
        "ja": "一緒に行く人数や、お子さんがいるかで、回れる場所が変わります。",
        "en": "The group size and whether children are coming affect the places we can visit.",
    },
    "intake.help.youngest": {
        "ja": "いちばん小さいお子さんに合わせて、歩く場所を選びます。",
        "en": "I use the youngest child’s age group to choose suitable walks.",
    },
    "intake.help.has_car": {
        "ja": "車を使うかで、移動できる範囲が変わります。",
        "en": "Using a car changes how far we can travel.",
    },
    "intake.help.origin": {
        "ja": "出発する場所から、移動時間を計算します。",
        "en": "I calculate travel time from the departure point.",
    },
    "intake.help.stay": {
        "ja": "現地で過ごす時間に合わせて、立ち寄る数を決めます。",
        "en": "The time available determines how many places fit.",
    },
    "intake.help.start_time": {
        "ja": "出発する時刻に合わせて、回れる体験を選びます。",
        "en": "The starting time determines which experiences fit.",
    },
    "intake.help.visit_date": {
        "ja": "行く日の営業や天気に合わせて組みます。",
        "en": "I use the date to check opening periods and weather.",
    },
    "intake.help.start_past": {
        "ja": "先ほどの出発時刻を過ぎたので、今から出るかを選びます。",
        "en": "The previous start time has passed; choose whether to start now.",
    },
    "intake.help.effort": {
        "ja": "歩く量に合わせて、無理なく回れる場所を選びます。",
        "en": "I choose places to match how much walking suits you.",
    },
    "intake.help.peak": {
        "ja": "季節の見ごろを優先するかを選びます。",
        "en": "Choose whether seasonal highlights should come first.",
    },
    "intake.help.rain": {
        "ja": "雨の日も外を歩くか、屋内中心にするかを選びます。",
        "en": "Choose whether to walk outside in rain or stay mostly indoors.",
    },
    "intake.help.booking": {
        "ja": "予約が必要な体験を入れるかを選びます。",
        "en": "Choose whether to include an experience that needs booking.",
    },
    "intake.help.bear": {
        "ja": "クマへの注意が必要な場所を入れるかを選びます。",
        "en": "Choose whether to include a place with bear precautions.",
    },
    "intake.help.walk": {
        "ja": "少し長い歩きも入れるかを選びます。",
        "en": "Choose whether some longer walks are suitable.",
    },
    "intake.help.repeat": {
        "ja": "前に行った場所も入れるかを選びます。",
        "en": "Choose whether to include places visited before.",
    },
    "intake.help.lunch": {"ja": "お昼の時間を空けるかを選びます。", "en": "Choose whether to leave time for lunch."},
    "intake.help.default": {
        "ja": "この設問の選択肢から近いものを選ぶか、自由に書いてください。",
        "en": "Choose the closest option on this card, or type your answer.",
    },
    "intake.help.interest": {
        "ja": "どんなふうに過ごしたいかで、立ち寄る場所を選びます。",
        "en": "This helps me choose places for the kind of day you want.",
    },
    "intake.help.focus": {
        "ja": "中心にする体験を一つ選びます。",
        "en": "Choose one experience to build the day around.",
    },
    "intake.help.weather_mode": {
        "ja": "雨の日も外を歩くか、屋内中心にするかを選びます。",
        "en": "Choose whether to walk outside in rain or stay mostly indoors.",
    },
    "intake.help.peak_first": {
        "ja": "季節の見ごろを優先するかを選びます。",
        "en": "Choose whether seasonal highlights should come first.",
    },
    "intake.help.avoid_previous": {
        "ja": "前に行った場所も入れるかを選びます。",
        "en": "Choose whether to include places visited before.",
    },
    "intake.help.end_time": {
        "ja": "終了する時刻に合わせて、回れる体験を選びます。",
        "en": "The ending time determines which experiences fit.",
    },
    "auth.password_required": {
        "ja": "管理者のアカウントです。パスワードを入力してください。",
        "en": "This is an administrator account. Please enter your password.",
    },
    "auth.password_wrong": {"ja": "パスワードが違います。", "en": "The password is incorrect."},
    "auth.too_many_attempts": {
        "ja": "試行が多すぎます。しばらくしてからもう一度お試しください。",
        "en": "Too many attempts. Please wait a while and try again.",
    },
    "model.switching": {
        "ja": "いまモデルを切り替えています。少し待ってからもう一度送ってください。",
        "en": "The model is being switched. Please wait a moment and send again.",
    },
    "edit.ask_extend": {"ja": "延ばしますか？", "en": " Shall I extend it?"},
    "edit.ask_replace": {"ja": "替えますか？", "en": " Shall I switch?"},
    "edit.ask_choose": {"ja": "どれにしますか？", "en": " Which would you like?"},
    "edit.move_evening": {
        "ja": "{target}を夕方にするには、日の終わり（{end}）より後まで延ばすことになります。",
        "en": "Moving {target} to the evening means extending the day past {end}.",
    },
    "edit.move_period": {"ja": "{target}は{period}には入りません。", "en": "{target} does not fit in the {period}."},
    "edit.no_morning": {
        "ja": "出発が{start}なので、午前の時間がありません。",
        "en": "The day starts at {start}, so there is no morning slot.",
    },
    "edit.no_wish": {
        "ja": "「{word}」にぴったり当たる体験は見つかりませんでした。",
        "en": 'I couldn\'t find an experience that matches "{word}".',
    },
    "edit.wish_which": {
        "ja": "「{word}」に当たる体験が複数あります：{names}。どれを入れますか？",
        "en": 'More than one experience matches "{word}": {names}. Which one should I add?',
    },
    "edit.wish_only_open": {
        "ja": "「{word}」に当たる体験で、今回入れられるのは{names}です。入れますか？",
        "en": 'Of the experiences matching "{word}", only {names} can be added this time. Add it?',
    },
    "edit.wish_none_open": {
        "ja": "「{word}」に当たる体験は、どれも今回は入れられません。",
        "en": 'None of the experiences matching "{word}" can be added this time.',
    },
    "edit.alt_offer": {
        "ja": "代わりに{names}なら入れられます。入れますか？",
        "en": "Instead, {names} can be added. Shall I add one?",
    },
    "edit.confirm_remove": {"ja": "{name}を外しますか？", "en": "Remove {name}?"},
    "edit.which_remove": {
        "ja": "{word}は{n}か所入っています。どれを外しますか？",
        "en": "There are {n} {word} stops in the plan. Which one should I remove?",
    },
    "edit.remove_pick": {"ja": "{name}を外す", "en": "Remove {name}"},
    "edit.absent": {
        "ja": "{word}はもう入っていません。",
        "en": "There is no {word} stop in the plan now, so nothing to remove.",
    },
    "edit.cannot_revert": {
        "ja": "何段も前の案に戻す操作は、チャットからはできません。直前の変更を1つ取り消すだけなら「1つ前に戻して」と言ってください。戻したい体験や時刻（たとえば「丸池様を入れて」「出発を9時にして」）を教えてもらえれば、その通りに直します。",
        "en": 'I can\'t jump back several steps to an earlier proposal from the chat. To undo just the last change, say "go back one step". Or tell me what you want back (for example, "add Maruike Pond" or "leave at 9:00") and I\'ll change it that way.',
    },
    "edit.no_plan_yet": {
        "ja": "まだプランが組めていないので、体験を外すことはできません。先に行く日を教えてください。プランができてから、外したいものをお伝えください。",
        "en": "There is no plan yet, so there is nothing to remove. Please tell me the day first; once the plan is made, tell me what to take out.",
    },
    "edit.date_period": {
        "ja": "{label}のどの日にしますか？ 下から選ぶか、「{example}」のように教えてください。今のプランはそのままです。",
        "en": "Which day in {label} would you like? Choose one below or tell me a date such as {example}. Your current plan stays as it is.",
    },
    "undo.unavailable": {
        "ja": "前の案を今の条件では組み直せなかったので、今のプランのままにしています。",
        "en": "I couldn't rebuild the previous plan under the current conditions, so I'm keeping the current plan.",
    },
    "undo.none": {"ja": "取り消せる変更がありません。", "en": "There is no change to undo."},
    "undo.field_unchanged": {
        "ja": "直前の変更は{field}ではないので、戻す先が決まりません。直前の変更を取り消すなら「取り消して」、{field}を変えるなら新しい値を言ってください。",
        "en": "The last change wasn't to the {field}, so there's nothing to put back. To undo the last change say \"undo\"; to change the {field}, tell me the new value.",
    },
    "undo.field.visit_date": {"ja": "日付", "en": "date"},
    "undo.field.origin": {"ja": "出発地", "en": "starting point"},
    "undo.field.start_time": {"ja": "出発時刻", "en": "start time"},
    "undo.field.end_time": {"ja": "終了時刻", "en": "end time"},
    "undo.field.party_size": {"ja": "人数", "en": "group size"},
    "undo.done": {
        "ja": "直前の変更（{note}）を取り消しました。{back}",
        "en": "I undid the last change ({note}). {back}",
    },
    "undo.done_plain": {"ja": "直前の変更を取り消しました。{back}", "en": "I undid the last change. {back}"},
    "undo.ask": {
        "ja": "どちらを戻しますか？ 直前の変更を取り消すなら「直前の変更を取り消して」、外した体験を戻すなら「{name}を戻して」と言ってください。",
        "en": 'Which do you mean? To undo the last change, say "undo the last change"; to bring back a removed stop, say "put {name} back".',
    },
    "edit.lunch_time_fixed": {
        "ja": "お昼の時刻は、行程の流れに合わせて決まるので、直接は指定できません。出発や帰りの時刻を変えると、お昼の時間も動きます。",
        "en": "Lunch time follows the rest of the day, so I can't set it directly. Changing the start or return time moves lunch too.",
    },
    "edit.plan_stays": {"ja": "今のプランはそのままです。", "en": "Your current plan stays as it is."},
    "edit.keep_as_is": {
        "ja": "わかりました。今のプランのままにします。",
        "en": "Understood. I'll leave the plan as it is.",
    },
    "edit.lunch_already": {"ja": "お昼はもう{name}の予定です。", "en": "Lunch is already planned at {name}."},
    "edit.lunch_moves": {
        "ja": "お昼を{name}にすると、ほかの体験の時間も動きます。変えますか？",
        "en": "Moving lunch to {name} also shifts the other stops. Shall I change it?",
    },
    "edit.lunch_pick": {"ja": "お昼を{name}にする", "en": "Lunch at {name}"},
    "edit.lunch_none": {
        "ja": "「{word}」に当たるお昼の場所は見つかりませんでした。お昼は{name}のままです。",
        "en": 'I couldn\'t find a lunch place matching "{word}". Lunch stays at {name}.',
    },
    "edit.ask_change": {
        "ja": "どこを変えたいですか？ 「午後を軽くしたい」「温泉を外して」のように、変えたいところを教えてください。",
        "en": "What would you like to change? For example, “make the afternoon lighter” or “remove the hot spring”.",
    },
    "edit.which_replace": {"ja": "どの体験を替えますか？", "en": "Which stop should I swap?"},
    "edit.swap_offer": {"ja": "{name}を替えるなら、{names}はどうですか？", "en": "To swap {name}, how about {names}?"},
    "edit.replace_pick": {"ja": "{name}を{new}に替える", "en": "Swap {name} for {new}"},
    "edit.lunch_swap_hint": {
        "ja": "{name}はお昼の場所です。お昼の場所を替えるときは、「お昼は道の駅で」のように言ってください。",
        "en": "{name} is your lunch spot. To change lunch, say something like “lunch at the roadside station”.",
    },
    "edit.wish_pick": {"ja": "{name}を入れる", "en": "Add {name}"},
    "edit.wish_present": {"ja": "{name}はもうプランに入っています。", "en": "{name} is already in your plan."},
    "edit.add_blocked": {
        "ja": "「{title}」は{reason}ため、入れられませんでした。",
        "en": "“{title}” could not be added because {reason}.",
    },
    "edit.add_no_fit": {
        "ja": "「{title}」は、移動時間や営業時間、帰着時刻の条件に収まらず、入れられませんでした。",
        "en": "“{title}” could not be added: it does not fit the travel times, opening hours and return time.",
    },
    "edit.snow": {
        "ja": "雪の日は屋根のある体験に絞っているので、{target}は入りません。",
        "en": "{target} does not fit: on a snowy day the plan keeps to sheltered experiences.",
    },
    "edit.rain": {
        "ja": "雨の日は屋根のある体験に絞っているので、{target}は入りません。",
        "en": "{target} does not fit: on a rainy day the plan keeps to sheltered experiences.",
    },
    "edit.travel": {
        "ja": "移動に{minutes}分かかるため入りません。",
        "en": "It does not fit because travel takes {minutes} minutes.",
    },
    "edit.not_found": {"ja": "その体験を見つけられませんでした。", "en": "I could not find that experience."},
    "edit.time_window": {
        "ja": "今の時間（{start}〜{end}）では、{target}は入りません。",
        "en": "{target} does not fit in the current time window ({start}–{end}).",
    },
    "edit.replace_offer": {"ja": "{old}の代わりに{new}なら入ります。", "en": "{new} fits instead of {old}."},
    "edit.area_offer": {"ja": "{area}で組み直す", "en": "Replan in {area}"},
    "voi.party": {"ja": "誰と行きますか？", "en": "Who's going?"},
    "voi.children": {"ja": "子どもも一緒", "en": "With children"},
    "voi.older": {"ja": "75歳以上の方も一緒", "en": "With someone 75+"},
    "voi.wheelchair": {"ja": "車いすの方も一緒", "en": "With a wheelchair user"},
    "voi.answer_older": {"ja": "75歳以上の方も一緒です", "en": "Someone aged 75 or over is coming"},
    "voi.answer_wheelchair": {"ja": "車いすを使う人も一緒です", "en": "Someone uses a wheelchair"},
    "auth.name_taken": {
        "ja": "その名前はもう使われています。ほかの名前にしてください",
        "en": "That name is already in use. Please choose another.",
    },
    "auth.name_not_found": {"ja": "その名前は見つかりませんでした", "en": "No one is registered with that name."},
    # planning/core/templates.py の定型文（規則の表に無い、計画の仕組みから出る文）
    **_rule(
        "PLAN-STAY",
        (
            "宿泊を伴う体験のため、1日プランには入れていません",
            "This experience involves an overnight stay, so it is not in a day plan.",
        ),
        (
            "泊まる計画は、宿・山小屋に直接ご相談ください",
            "For an overnight trip, contact the inn or mountain hut directly.",
        ),
        ("このプランは日帰りの1日分だけを組むためです", "This plan covers one day trip only."),
    ),
    **_rule(
        "PLAN-EXPIRED",
        ("この体験の情報は、有効期限を過ぎています", "The information for this experience has expired."),
        ("今年度の実施を、事業者に確認してください", "Check with the operator whether it runs this year."),
        ("年度ごとに内容が変わる体験のためです", "Its content changes every fiscal year."),
    ),
    **_rule(
        "PLAN-SEASON",
        ("この日は、体験の期間の外です", "This date is outside the experience's season."),
        ("期間内の日を選ぶか、別の体験を選んでください", "Choose a date within the season, or another experience."),
    ),
    **_rule(
        "PLAN-SEASON-UNKNOWN",
        ("この日の開催日程を、まだ確認できていません", "The schedule for this date is not confirmed yet."),
        (
            "今年の日程を、事業者・観光協会に確認してください",
            "Check this year's schedule with the operator or the tourism association.",
        ),
        ("年ごとに日程が変わる体験のためです", "Its schedule changes from year to year."),
    ),
    **_rule(
        "PLAN-SEASON-EDGE",
        ("例年の期間の境目に近い日です", "This date is near the edge of the usual season."),
        ("今年の日程を確認してください", "Check this year's schedule."),
        (
            "期間は年によって前後し、資料の間でも食い違うためです",
            "The season shifts from year to year, and sources disagree.",
        ),
    ),
    **_rule(
        "PLAN-SEASON-TYPICAL",
        ("例年の日程で組んでいます", "This plan uses the usual yearly schedule."),
        ("今年の日程を確認してください", "Check this year's schedule."),
        ("開催日が年によって動くことがあるためです", "The dates can move from year to year."),
    ),
    **_rule(
        "PLAN-HOURS-CLOSED",
        ("この日は休業日です", "It is closed on this date."),
        ("別の日か、別の体験を選んでください", "Choose another date or another experience."),
    ),
    **_rule(
        "PLAN-HOURS-TIME",
        (
            "営業時間が、プランの時間帯（出発から終了まで）と合いません",
            "The opening hours do not fit the plan's time window (from start to end).",
        ),
        ("時間の合う別の体験を選んでください", "Choose another experience whose hours fit."),
    ),
    **_rule(
        "PLAN-DAYLIGHT-START",
        ("屋外の体験は日の出以降に始めます", "Outdoor experiences start at sunrise or later."),
        ("日の出まで移動と休憩に充ててください", "Allow time for travel and a break until sunrise."),
    ),
    **_rule(
        "PLAN-HOURS-UNPARSED",
        (
            "営業日・営業時間に、決まった形で読めない条件があります",
            "Some opening days or hours could not be read in a fixed form.",
        ),
        (
            "出かける前に、施設・事業者に営業日を確認してください",
            "Before you go, check the opening days with the facility or operator.",
        ),
    ),
    **_rule(
        "PLAN-BOOKING",
        ("予約が必要な体験です", "This experience needs a reservation."),
        ("出かける前に予約してください", "Book before you go."),
    ),
    **_rule(
        "PLAN-EFFORT",
        ("体力の目安を超える体験です", "This experience is beyond your fitness level."),
        ("体力の目安を変えるか、別の体験を選んでください", "Change the fitness level or choose another experience."),
        ("自己申告より上の行程は出さないためです", "Routes above your stated level are not shown."),
    ),
    **_rule(
        "PLAN-STEEP",
        ("急な道を含む体験です", "This experience includes steep paths."),
        (
            "急な道を避ける設定を外すか、別の体験を選んでください",
            "Turn off the avoid-steep-paths setting, or choose another experience.",
        ),
    ),
    **_rule(
        "PLAN-L5",
        ("上級者向け（難易度L5）の行程です", "This is an advanced route (difficulty L5)."),
        (
            "ガイド同行の登山コース（十分な体力と登山経験が必要）に替えられます",
            "You can switch to a guided mountain hiking course (requires strong fitness and hiking experience).",
        ),
        (
            "このプランでは、L5の行程はどの体力の目安でも出さないためです",
            "This plan never includes L5 routes, at any fitness level.",
        ),
    ),
    **_rule(
        "PLAN-PETS",
        ("この体験は、ペットを同伴できません", "Pets are not allowed on this experience."),
        ("ペットを連れて行く場合は、別の体験を選んでください", "If you bring a pet, choose another experience."),
        ("施設・管理者が同伴を禁止しているためです", "The facility or manager does not allow pets."),
    ),
    **_rule(
        "PLAN-WHEELCHAIR-UNKNOWN",
        ("車椅子で回れるかをデータで確認できません", "Wheelchair access could not be confirmed from the data."),
        (
            "車椅子で利用できると確認できた体験を選ぶか、現地に問い合わせてから計画してください",
            "Choose an experience confirmed as wheelchair accessible, or ask on site before planning.",
        ),
        (
            "屋外の道（未舗装・段差・木道）の状態を確認できていないためです",
            "The state of the outdoor paths (unpaved, steps, boardwalks) has not been confirmed.",
        ),
    ),
    **_rule(
        "PLAN-WHEELCHAIR-PARTIAL",
        (
            "車椅子で利用できるのは、一部の区間・設備だけです",
            "Only some sections or facilities are wheelchair accessible.",
        ),
        (
            "出かける前に、車椅子で回れる範囲を現地に問い合わせてください",
            "Before you go, ask on site which parts are wheelchair accessible.",
        ),
    ),
    **_rule(
        "PLAN-NOCAR",
        ("車なしで行く手段を確認できません", "No way to get there without a car could be confirmed."),
        (
            "車で行くか、駅や乗合交通で行ける体験を選んでください",
            "Go by car, or choose an experience reachable by train or shared transport.",
        ),
        (
            "運行日・予約の締切を確認できた交通だけで判定しているためです",
            "Only transport with confirmed operating days and booking deadlines is used.",
        ),
    ),
    **_rule(
        "PLAN-ACCESS",
        ("車なしで行く手段", "Getting there without a car"),
        ("予約・運行日を確認してください", "Check reservations and operating days."),
    ),
    **_rule(
        "PLAN-ACCESS-DAYS",
        ("運行日が公式には書かれていません", "The operating days are not published officially."),
        ("運行日を事前に確認してください", "Check the operating days in advance."),
        ("毎日運行と仮に置いているためです", "It is assumed to run every day."),
    ),
    **_rule(
        "PLAN-TAXI",
        ("車なしの場合は、一般のタクシーで行く前提です", "Without a car, this assumes a regular taxi."),
        ("タクシー会社に、迎えの時間と料金を確認してください", "Check the pickup time and fare with the taxi company."),
        ("乗合交通で行けることを確認できない場所のためです", "Shared transport to this place could not be confirmed."),
    ),
    **_rule(
        "PLAN-FERRY-UNCONFIRMED",
        (
            "飛島への定期航路の運航をデータで確認できません",
            "Regular ferry service to Tobishima could not be confirmed from the data.",
        ),
        (
            "酒田市定期航路事業所で運航日を確認してください",
            "Check the sailing days with the Sakata City Regular Ferry Office.",
        ),
        (
            "飛島へは船でしか行けず、この日の運航をデータで確認できないためです",
            "Tobishima can only be reached by boat, and sailings on this date could not be confirmed.",
        ),
    ),
    **_rule(
        "PLAN-RAIN-MODE",
        (
            "雨の予報のため、天気の影響を受けやすい体験は外しました",
            "Weather-sensitive experiences were left out because rain is forecast.",
        ),
        ("予報が変われば候補に戻ります", "They come back if the forecast changes."),
    ),
    **_rule(
        "PLAN-RAIN",
        ("雨の日は、遊歩道や木道が滑りやすくなります", "On rainy days, trails and boardwalks get slippery."),
        ("滑りにくい靴と雨具で行き、時間を短くしてください", "Wear non-slip shoes and rain gear, and keep it short."),
        ("荒天時は短縮・順路変更で対応する体験のためです", "In bad weather this experience is shortened or rerouted."),
    ),
    **_rule(
        "PLAN-VOL-UNKNOWN",
        (
            "鳥海山の噴火警戒レベルを取得できませんでした",
            "The volcanic alert level for Mt. Chokai could not be retrieved.",
        ),
        (
            "出かける前に、気象庁で噴火警戒レベルを確認してください",
            "Before you go, check the volcanic alert level with the Japan Meteorological Agency.",
        ),
    ),
    **_rule(
        "PLAN-WX-UNKNOWN",
        ("気象警報・注意報を取得できませんでした", "Weather warnings and advisories could not be retrieved."),
        (
            "出かける前に、気象庁で警報・注意報を確認してください",
            "Before you go, check warnings and advisories with the Japan Meteorological Agency.",
        ),
    ),
    **_rule(
        "PLAN-BEAR-STALE",
        ("クマの出没情報の確認日が古くなっています", "The bear sighting information is out of date."),
        ("最新の出没情報を確認してください", "Check the latest bear sightings."),
    ),
    **_rule(
        "DAY-CHECK-BEAR",
        ("クマの出没は日によって変わります", "Bear sightings change from day to day."),
        ("出かける当日に、直近の出没情報を確認してください", "On the day, check the latest bear sightings."),
    ),
    **_rule(
        "DAY-CHECK-ROAD",
        (
            "通行止め・季節閉鎖は、当日に変わることがあります",
            "Road closures and seasonal closures can change on the day.",
        ),
        ("出かける前に、道路情報を確認してください", "Before you go, check road information."),
    ),
    **_rule(
        "DAY-CHECK-FERRY",
        ("飛島航路は、天候で欠航することがあります", "The Tobishima ferry can be cancelled due to weather."),
        ("出かける当日に、運航状況を確認してください", "On the day, check the ferry status."),
    ),
    **_rule(
        "DAY-CHECK-FORECAST",
        ("この日の天気予報は、まだ出ていません", "The weather forecast for this date is not out yet."),
        (
            "近くなったら、気象庁の予報を確認してください",
            "Closer to the date, check the Japan Meteorological Agency forecast.",
        ),
    ),
}


def _kv(pairs: dict[str, tuple[str, str]]) -> dict[str, dict[str, str]]:
    return {k: {"ja": ja, "en": en} for k, (ja, en) in pairs.items()}


T: dict[str, dict[str, str]] = {
    "stt.too_many": {
        "ja": "音声入力の回数が多すぎます。少し待ってからお試しください。",
        "en": "Too many voice inputs. Please wait a moment and try again.",
    },
    "stt.unavailable": {"ja": "音声入力は今使えません。", "en": "Voice input is not available right now."},
    "stt.failed": {
        "ja": "うまく聞き取れませんでした。もう一度お試しください。",
        "en": "Sorry, we couldn't catch that. Please try again.",
    },
    "stt.too_long": {
        "ja": "音声が長すぎます。短くしてもう一度お試しください。",
        "en": "The recording is too long. Please try a shorter recording.",
    },
    "stt.too_large": {
        "ja": "音声のサイズが大きすぎます。短くしてもう一度お試しください。",
        "en": "The recording is too large. Please try a shorter recording.",
    },
    "addon.offer": {
        "ja": "{time}ごろに戻れます。時間に余裕があるので、帰り道の「{title}」（{travel}、{duration}）に寄りますか？",
        "en": "You'll be back around {time}. You have time to spare — would you like to stop at {title} on the way back ({travel}, {duration} there)?",
    },
    "addon.offer_open": {
        "ja": "{time}ごろに終わります。時間に余裕があるので、「{title}」（{travel}、{duration}）に寄りますか？",
        "en": "You'll finish around {time}. You have time to spare — would you like to stop at {title} ({travel}, {duration} there)?",
    },
    "addon.travel": {"ja": "移動約{n}分", "en": "about {n} min away"},
    "addon.added": {
        "ja": "帰りに「{title}」を足しました。帰着は{time}です。",
        "en": "Added {title} on the way back. Back at {time}.",
    },
    "addon.nearby": {"ja": "すぐそば", "en": "right nearby"},
    "addon.car": {"ja": "車で約{n}分", "en": "about {n} min by car"},
    "addon.unavailable": {
        "ja": "寄り道はこの日の時間と条件に合わないため、元のプランにしました。",
        "en": "That stop no longer fits this day's time and conditions, so I've kept your plan.",
    },
    "question.values": {
        "ja": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。",
        "en": "How would you like to spend the day? Choose up to two.",
    },
    "values.answer": {"ja": "「{label}」がいいです", "en": '"{label}", please'},
    "values.omakase": {"ja": "おまかせ", "en": "Leave it to you"},
    "values.omakase_answer": {"ja": "おまかせします", "en": "I'll leave it to you"},
    "values.ack": {"ja": "{values}を大事にしますね。", "en": "I'll keep {values} at the heart of the day."},
    "values.omakase_ack": {
        "ja": "おまかせですね。季節に合う過ごし方から選びます。",
        "en": "Leaving it to me — I'll pick from what suits the season.",
    },
    "values.cards": {
        "ja": "{values}を大事にした過ごし方を選びました。どれが気になりますか？",
        "en": "Here are ways to spend the day with {values} in mind. Which appeals to you?",
    },
    "values.cards_after_ack": {
        "ja": "合いそうな過ごし方を選びました。どれが気になりますか？",
        "en": "Here are a few ways to spend the day that fit. Which appeals to you?",
    },
    "values.detail.view": {"ja": "景色を味わいたい方に", "en": "For taking in the scenery"},
    "values.detail.learn": {"ja": "なるほどと思いたい方に", "en": "For learning something new"},
    "values.detail.move": {"ja": "体を動かしたい方に", "en": "For getting active"},
    "values.detail.rest": {"ja": "のんびりしたい方に", "en": "For taking it easy"},
    "values.detail.local": {"ja": "土地の暮らしにふれたい方に", "en": "For a taste of local life"},
    "values.detail.unique": {"ja": "ここでしかできないことを求める方に", "en": "For something found only here"},
    "option.omakase": {"ja": "おまかせで組む", "en": "Leave it to me"},
    "experience.liked": {
        "ja": "{tags}がお好きと伺ったので、合いそうな過ごし方を選びました。どれが気になりますか？",
        "en": "Since you like {tags}, I picked some experiences you may enjoy. Which appeals to you?",
    },
    "experience.season": {
        "ja": "この時期は、{tags}の多くが季節外です。",
        "en": "Many experiences involving {tags} are out of season now.",
    },
    "experience.now": {
        "ja": "いまの時期に楽しめる過ごし方を選びました。どれが気になりますか？",
        "en": "I picked experiences you can enjoy this time of year. Which appeals to you?",
    },
    "experience.area": {
        "ja": "{place}なら、こんな過ごし方があります。どれが気になりますか？",
        "en": "Here are some ways to spend your time in {place}. Which appeals to you?",
    },
    "experience.ask": {
        "ja": "{place}では、いろいろな過ごし方ができます。どんな体験がしてみたいですか？",
        "en": "There are many ways to enjoy {place}. What would you like to experience?",
    },
    "experience.area_any": {
        "ja": "いまの時期に合いそうな過ごし方を選びました。どれが気になりますか？",
        "en": "Here are a few ways to spend the day that suit this season. Which appeals to you?",
    },
    "experience.ask_any": {
        "ja": "いろいろな過ごし方ができます。どんな体験がしてみたいですか？",
        "en": "There are many ways to spend the day here. What would you like to experience?",
    },
    "experience.place": {"ja": "鳥海山", "en": "Mt. Chokai"},
    "experience.and": {"ja": "や", "en": " and "},
    "err.focus": {"ja": "その体験は選べません", "en": "That experience is not available to choose."},
    "note.focus_unavailable": {
        "ja": "「{title}」は{reason}ため、ほかの体験で組みました",
        "en": "“{title}” cannot be included because {reason}, so I planned other experiences.",
    },
    "note.choice": {"ja": "{what}ですね。", "en": "“{what}” it is. "},
    "note.omakase": {"ja": "おまかせで組みますね。", "en": "I’ll put the day together for you. "},
    "note.answered": {"ja": "（{answer}を選びました）", "en": "(Chose: {answer})"},
    "answer.why_focus": {"ja": "「{title}」を中心に組みました。", "en": "The day centres on “{title}”."},
    "answer.why_interest": {
        "ja": "{clause}、「{title}」を中心にしました。",
        "en": "{clause}, so the day centres on “{title}”.",
    },
    "answer.follow_more": {
        "ja": "{word}も入れたいときは「{word}も入れて」と送ってください。",
        "en": "If you’d like {word} too, just say “add {word}”.",
    },
    "experience.block": {
        "ja": "体験の候補を出して選んでもらっている（候補：{options}）。選んだ・日付や条件を言ったら plan_day を呼ぶ",
        "en": "The user is choosing an experience (options: {options}). Call plan_day when they choose or give a date or conditions.",
    },
    "follow.mountain": {"ja": "山歩き", "en": "a hike"},
    "follow.wetland_forest": {"ja": "湿原", "en": "wetlands"},
    "follow.water": {"ja": "滝", "en": "a waterfall"},
    "follow.faith_history": {"ja": "神社", "en": "a shrine"},
    "follow.food": {"ja": "食事", "en": "local food"},
    "follow.onsen": {"ja": "温泉", "en": "an onsen"},
    "follow.snow": {"ja": "雪あそび", "en": "snow play"},
    "follow.drive_cycle": {"ja": "ドライブ", "en": "a drive"},
    **MESSAGES,
    **_kv(
        {
            # 区切り（文をつなぐ記号）
            "sep.list": ("・", " / "),  # 英語の関心名の中に「,」があるので " / "
            "sep.clause": ("、", ", "),
            "sep.sentence": ("。", ". "),
            "sep.slash": ("／", " / "),
            "sep.notes": ("、", ". "),  # 変化の1行の文と文（「日付を…にしました、出発を…にしました」）
            "sep.and": ("と", " and "),
            "sep.or": ("か", " or "),
            "quote": ("「{s}」", '"{s}"'),
            # 地域・関心（データの日本語と同じ。英語は site_geo のローマ字表記）
            "area.kisakata_nakajimadai": ("象潟・中島台", "Kisakata & Nakajimadai"),
            "area.nikaho_north": ("仁賀保・金浦", "Nikaho & Konoura"),
            "area.honjo_yurihara": ("本荘・西目・由利原", "Honjo, Nishime & Yurihara"),
            "area.hokodate_blueline": ("鉾立・ブルーライン（山上）", "Hokodate & Blue Line (mountain)"),
            "area.yashima_haraigawa": ("矢島・祓川・百宅", "Yashima, Haraigawa & Momoyake"),
            "area.yuza": ("遊佐（吹浦・丸池様）", "Yuza (Fukura & Maruike-sama)"),
            "area.sakata_yunodai": ("酒田・湯ノ台", "Sakata & Yunodai"),
            "area.tobishima": ("飛島", "Tobishima"),
            "tag.mountain": ("山歩き・登山", "hiking & climbing"),
            "tag.wetland_forest": ("湿原・森・花", "wetlands, forests & flowers"),
            "tag.water": ("滝・湧水・海", "waterfalls, springs & sea"),
            "tag.faith_history": ("歴史・信仰・祭り", "history, faith & festivals"),
            "tag.food": ("食・酒・牧場", "food, sake & farms"),
            "tag.onsen": ("温泉・ひと休み", "hot springs & rest"),
            "tag.snow": ("雪あそび", "snow play"),
            "tag.drive_cycle": ("ドライブ・自転車", "driving & cycling"),
            # 枠・体力・同行者・見ごろ
            "slot.morning": ("午前", "Morning"),
            "slot.lunch": ("昼", "Lunch"),
            "slot.afternoon": ("午後", "Afternoon"),
            # 文の中の枠（「午前の固定を外しました」→ "Unpinned the morning"）
            "slot_in.morning": ("午前", "the morning"),
            "slot_in.lunch": ("昼", "the midday slot"),
            "slot_in.afternoon": ("午後", "the afternoon"),
            "effort.easy": ("らく", "Easy"),
            "effort.normal": ("ふつう", "Normal"),
            "effort.hard": ("しっかり", "Active"),
            "effort_desc.easy": ("木道や遊歩道を1〜2時間", "1–2 h on boardwalks and trails"),
            "effort_desc.normal": ("山道を3〜5時間", "3–5 h on mountain paths"),
            "effort_desc.hard": ("6時間以上の登山", "6+ h mountain climbing"),
            "youngest.none": ("大人のみ", "Adults only"),
            "youngest.preschool": ("未就学の子ども", "Preschool children"),
            "youngest.elementary_low": ("小学1〜3年生", "Grades 1–3"),
            "youngest.elementary_high": ("小学4〜6年生", "Grades 4–6"),
            "youngest.junior_high_plus": ("中学生以上の子ども", "Children 12+"),
            "season.snow": ("雪", "snow"),
            "season.thaw": ("雪どけ", "snowmelt"),
            "season.fresh_green": ("新緑", "fresh green"),
            "season.alpine_flower": ("高山植物", "alpine flowers"),
            "season.midsummer": ("夏", "summer"),
            "season.autumn_leaves": ("紅葉", "autumn leaves"),
            "season.salmon_run": ("サケの遡上", "salmon run"),
            "season.sunrise": ("御来光", "summit sunrise"),
            "dismiss.not_interested": ("興味がない", "Not interested"),
            "dismiss.too_hard": ("きつそう", "Too hard"),
            "dismiss.visited": ("行ったことがある", "Been there"),
            "dismiss.none": ("理由なし", "No reason"),
            # 日付・時刻
            "wd.0": ("月", "Mon"),
            "wd.1": ("火", "Tue"),
            "wd.2": ("水", "Wed"),
            "wd.3": ("木", "Thu"),
            "wd.4": ("金", "Fri"),
            "wd.5": ("土", "Sat"),
            "wd.6": ("日", "Sun"),
            "month.1": ("1月", "Jan"),
            "month.2": ("2月", "Feb"),
            "month.3": ("3月", "Mar"),
            "month.4": ("4月", "Apr"),
            "month.5": ("5月", "May"),
            "month.6": ("6月", "Jun"),
            "month.7": ("7月", "Jul"),
            "month.8": ("8月", "Aug"),
            "month.9": ("9月", "Sep"),
            "month.10": ("10月", "Oct"),
            "month.11": ("11月", "Nov"),
            "month.12": ("12月", "Dec"),
            "date.md": ("{mon}{d}日（{wd}）", "{wd}, {mon} {d}"),  # 「10月18日（土）」／"Sat, Oct 18"
            "date.short": ("{m}/{d}（{wd}{hol}）", "{wd} {m}/{d}{hol}"),  # 「1/16（土）」／"Sat 1/16"
            "date.holiday": ("・祝", " (holiday)"),
            "date.chip": ("{lab}（{m}/{d}）", "{lab} {m}/{d}"),  # 「今度の土曜（10/18）」／"Sat 10/18"
            "date.today": ("今日", "Today"),
            "date.tomorrow": ("明日", "Tomorrow"),
            "date.next_sat": ("今度の土曜", "Sat"),
            "date.next_sun": ("今度の日曜", "Sun"),
            "time.now": ("今から", "Now"),
            "time.morning": ("朝から（9時）", "From 9 am"),
            "time.afternoon": ("午後から", "From 1 pm"),
            "time.14": ("14時", "From 2 pm"),
            "time.15": ("15時", "From 3 pm"),
            # 前提の1行（render.assumptions）
            "label.visit_date": ("日付", "Date"),
            "label.party_size": ("人数", "People"),
            "label.youngest": ("同行者", "Group"),
            "label.has_75plus": ("75歳以上の方", "Aged 75+"),
            "label.has_car": ("車", "Car"),
            "label.pets": ("ペット", "Pets"),
            "label.wheelchair": ("車椅子", "Wheelchair"),
            "label.effort": ("体力", "Fitness"),
            "label.interest": ("関心", "Interests"),
            "label.start_time": ("出発", "Start"),
            "label.end_time": ("終了", "End"),
            "label.weather": ("天気", "Weather"),
            "val.undecided": ("未定", "Not set"),
            "val.people": ("{n}人", "{n}"),
            "val.yes": ("あり", "Yes"),
            "val.no": ("なし", "No"),
            "val.car_yes": ("車あり", "With car"),
            "val.car_no": ("車なし", "No car"),
            "val.effort": ("{label}（{desc}）", "{label} ({desc})"),
            "val.no_interest": ("指定なし", "None set"),
            "val.avoid": ("（控える: {tags}）", " (avoid: {tags})"),
            "val.until": ("{t}まで", "until {t}"),
            "val.until_sunset": ("{t}（日の入り）まで", "until {t} (sunset)"),
            "val.sunset": ("日の入り", "Sunset"),
            "val.pop": ("（降水確率{pop}%）", " (rain {pop}%)"),
            "val.rain_mode": ("・雨の予報に沿うプラン", " · rain forecast plan"),
            "weather.no_forecast": ("予報はまだ出ていません", "No forecast yet"),
            "weather.failed": ("予報を取得できませんでした", "Could not get the forecast"),
            # カード（理由・所要・枠）
            "reason.quote": ("『{evidence}』と伺いました", "You said “{evidence}”"),
            "reason.rain_walk": ("雨でも短い散策で済みます", "Only a short walk in the rain"),
            "reason.child": ("お子さん連れでも{duration}で回れます", "Manageable with children in {duration}"),
            "reason.child_inferred": (
                "お子さん連れのようなので、{duration}で回れます",
                "You seem to be bringing children; manageable in {duration}",
            ),
            "reason.easy": ("体力『らく』に合わせて平らな道です", "A flat route for your easy effort setting"),
            "reason.hard": (
                "体力『しっかり』に合わせて歩きごたえのある道です",
                "A substantial walk for your hard effort setting",
            ),
            "reason.easy_inferred": (
                "らくな道がよさそうなので、平らな道です",
                "A flat route, as an easy pace seems to suit you",
            ),
            "reason.hard_inferred": (
                "歩きごたえを求めていそうなので、しっかり歩く道です",
                "A substantial walk, as you seem up for it",
            ),
            "fit.easy": ("らく", "Easy"),
            "fit.hard": ("しっかり", "Hard"),
            "fit.easy_inferred": ("らく", "Easy"),
            "fit.hard_inferred": ("しっかり", "Hard"),
            "reason.transit": ("車なしでも公共交通で行けます", "Reachable by public transport without a car"),
            "reason.afternoon": ("歩いたあとの午後の締めにぴったりです", "A good afternoon finish after walking"),
            "reason.morning": ("午前の明るいうちに回れます", "Best done in the morning daylight"),
            "reason.accessibility": ("段差が少ない道です", "A route with few steps"),
            "reason.accessibility_inferred": (
                "段差の少ない道がよさそうなので",
                "A route with few steps may suit your party",
            ),
            "reason.duration": ("所要{duration}で、行程に収まるので", "Fits the itinerary in {duration}"),
            "fit.rain": ("雨でも", "Rain suitable"),
            "fit.child": ("お子さん連れ", "With children"),
            "fit.child_inferred": ("お子さん連れ", "With children"),
            "fit.transit": ("車なし", "Without a car"),
            "fit.accessibility": ("段差が少ない", "Few steps"),
            "fit.accessibility_inferred": ("段差への配慮", "Step access needs"),
            "fit.pinned": ("固定", "Pinned"),
            "fit.chosen": ("選択", "Chosen"),
            "reason.chosen": ("あなたが選んだ体験です", "You chose this"),
            "reason.pinned": ("固定した予定です", "Pinned by you"),
            "reason.rain": ("雨でも楽しめます", "Enjoyable even in the rain"),
            "reason.variety": (
                "{tag}のほかに、この地域ならではの体験を1つ入れています",
                "Added for variety alongside {tag}",
            ),
            "reason.interest_inferred": ("{tag}に関心がありそうです", "You may be interested in {tag}"),
            "reason.interest": ("{tag}がお好きと伺いました", "You said you like {tag}"),
            "reason.peak": ("{season}の見ごろです", "The {season} are at their best"),
            "reason.peak_single": ("{season}の見ごろです", "The {season} is at its best"),
            "fit.peak": ("{season}の見ごろ", "{season} at their best"),
            "reason.season": ("今が見ごろです（{season}）", "In season now ({season})"),
            "reason.lunch": ("昼の休憩をかねられます", "Doubles as a lunch break"),
            "reason.easy_stop": ("気軽に立ち寄れるので", "Easy to drop in"),
            "reason.walk": ("歩く時間がちょうどよいので", "The walking time is just right"),
            "dur.min": ("{m}分", "{m} min"),
            "dur.hour": ("{h}時間", "{h} h"),
            "dur.hour_min": ("{h}時間{m}分", "{h} h {m} min"),
            "dur.range": ("{lo}〜{hi}", "{lo}–{hi}"),
            "dur.range_h": ("{lo}〜{hi}時間", "{lo}–{hi} h"),
            "dur.range_min": ("{lo}〜{hi}分", "{lo}–{hi} min"),
            "dur.about": ("約{d}", "about {d}"),
            "band.1": ("1時間未満", "under 1 h"),
            "band.2": ("1〜3時間", "1–3 h"),
            "band.3": ("3〜6時間", "3–6 h"),
            "band.4": ("6時間以上", "6 h or more"),
            "slot.lunch_title": ("昼食・休憩（地域内で）", "Lunch & rest (in the area)"),
            "slot.free_title": ("自由時間", "Free time"),
            "free.half_hour": ("約30分", "about 30 min"),
            "free.hours": ("約{h}時間", "about {h} h"),
            "free.hours_half": ("約{h}時間半", "about {h}.5 h"),
            "free.note": ("この枠は短めです（自由時間 {free}）", "This slot is short (free time {free})"),
            # 判定が組み立てた理由（gates の Hit.why_key。{rule_why} は規則の why）
            "why.effort_now": ("今の目安は「{label}」です", 'Your current level is "{label}".'),
            "why.deadline": ("{rule_why}（締切 {d}）", "{rule_why} (Deadline: {d}.)"),
            "why.hours": ("営業時間は{hrs}です", "Opening hours: {hrs}."),
            "why.expired": ("有効期限は{d}です", "Valid until {d}."),
            "hours.sep": ("、", ", "),
            # 判定が組み立てた what（期間の境目・曜日・休業日・所要時間）
            "what.edge_from": (
                "例年は{m}月{d}日ごろから。今年の日程を確認してください",
                "Usually starts around {m}/{d}. Check this year's schedule",
            ),
            "what.edge_until": (
                "例年は{m}月{d}日ごろまで。今年の日程を確認してください",
                "Usually runs until around {m}/{d}. Check this year's schedule",
            ),
            "what.only_days": ("この体験は{days}のみです", "This experience runs on {days} only"),
            "what.only_days_holiday": (
                "この体験は{days}のみで、祝日は実施していません",
                "This experience runs on {days} only, not on holidays",
            ),
            "what.duration_window": (
                "所要時間が、プランの時間帯（出発から終了まで）に収まりません",
                "The time needed does not fit the plan's time window (from start to end)",
            ),
            "closed.range": ("{sm}月{sd}日〜{em}月{ed}日は休みです", "Closed {sm}/{sd}–{em}/{ed}"),
            "closed.day": ("{sm}月{sd}日は休みです", "Closed on {sm}/{sd}"),
            "closed.months": ("{months}月の", " in months {months}"),
            "closed.extra_days": ("{pre}{days}は休みです", "Closed on {days}{pre}"),
            "closed.extra_holidays": ("{pre}祝日は休みです", "Closed on holidays{pre}"),
            "closed.only": ("{days}だけの営業です", "Open on {days} only"),
            "closed.weekdays": ("{days}{note}は休みです", "Closed on {days}{note}"),
            "closed.nth": ("{alln}{note}は休みです", "Closed on the {alln}{note}"),
            "closed.nth_item": ("第{n}{wd}曜", "{n} {wd}"),
            "closed.shift_note": ("（祝日の場合は翌日）", " (the next day if it is a holiday)"),
            "closed.shifted": ("祝日の翌日（振替の休み）です", "Closed the day after a holiday (substitute closing)"),
            "closed.sep": ("／", "; "),
            "what.closed": ("{text}", "{text}"),
            "what.rain_mode_snow": (
                "雪の予報のため、天気の影響を受けやすい体験は外しました",
                "Weather-sensitive experiences were left out because snow is forecast.",
            ),
            "what.rain_mode_likely": (
                "降水確率が高く雨になりそうなため、天気の影響を受けやすい体験は外しました",
                "Weather-sensitive experiences were left out because rain looks likely.",
            ),
            "what.rain_mode_asked": (
                "雨の日向けにするご希望のため、天気の影響を受けやすい体験は外しました",
                "Weather-sensitive experiences were left out because you asked for a rainy-day plan.",
            ),
            # 残っていた判定の文（交通・タクシー・運行日・クマ警報・休業日の原文・予約の受付・日の入り・
            # 猛暑）。{name} などデータの値は arg_text の ("q", …) で英語では引用符に入れる（データは日本語のまま）
            "what.svc_station": (
                "{name}のすぐそば（駅舎内）です",
                "Right next to {name} (inside the station building)",
            ),
            "what.svc_walk_min": ("{name}から歩いて{m}分です", "Walk {m} min from {name}"),
            "what.svc_walk": ("{name}から歩いて行けます（{m}）", "Walkable from {name} ({m})"),
            "walk.minutes_unknown": ("分数の記載なし", "minutes not given"),
            "what.svc_by": ("{name}で行けます", "Reachable by {name}"),
            "do.svc_book_by": ("予約は{n}日前の{t}まで", "Book by {t}, {n} day(s) before"),
            "do.svc_book_days": ("予約は{n}日前まで", "Book at least {n} day(s) before"),
            "do.svc_book": ("予約が必要です", "Booking required"),
            "do.phone": ("電話 {phone}", "Phone {phone}"),
            "do.reception": ("受付 {text}", "Reception: {text}"),
            "do.timetable": ("時刻表を確認してください", "Check the timetable"),
            "text.plain": ("{text}", "{text}"),
            "why.fare": ("{text}", "Fare: {text}"),
            "do.taxi": ("{rule_do}。電話 {phones}", "{rule_do} Phone: {phones}"),
            "taxi.item": ("{name} {phone}", "{name} {phone}"),
            "why.taxi_fares": ("{rule_why}（参考: {fares}）", "{rule_why} (For reference: {fares})"),
            "fare.item": ("{label} {amount}円", "{label} ¥{amount}"),
            "what.svc_days": (
                "{name}の運行日（営業日）が公式には書かれていません",
                "The operating days of {name} are not published officially",
            ),
            "why.bear_warning": (
                "{rule_why}（{title}：{start}〜{end}、{issuer}）",
                "{rule_why} ({title}: {start} to {end}, {issuer})",
            ),
            "why.unparsed": ("{text}", "As published: {text}"),
            "what.booking_opens": ("予約の受付は{d}からです", "Bookings open on {d}"),
            # 予約の締切（PLAN-BOOKING）と、期間外の曜日の直し方（PLAN-SEASON の do）
            "what.booking_deadline": ("予約が必要です。締切は{d}までです", "Booking required. Deadline: {d}"),
            "do.season_days": (
                "実施する曜日の日を選ぶか、別の体験を選んでください",
                "Pick a day it runs, or choose another experience",
            ),
            "what.sunset": ("{rule_what}（日の入り {t}）", "{rule_what} Sunset: {t}."),
            # GATE-WX-7 の35℃以上の文（日本語は gate_rules.json の params.danger_text と同じ。テストで照合）
            "heat.danger_what": (
                "予想最高気温が35℃以上の日です。低標高の里山・海辺の午後は熱中症の危険が大きい時間です",
                "The forecast high is 35°C or above. Afternoons in low-lying satoyama and seaside "
                "areas carry a high risk of heatstroke.",
            ),
            "heat.danger_do": (
                "午後の屋外の体験は取りやめ、屋内の体験に替えてください",
                "Cancel outdoor activities in the afternoon and switch to indoor ones.",
            ),
            "heat.danger_why": (
                "気温35℃以上は暑さ指数（WBGT）31以上の「運動は原則中止」に当たる目安です"
                "（日本スポーツ協会の熱中症予防運動指針）",
                "A high of 35°C or above corresponds to a heat index (WBGT) of 31 or above, at which "
                "exercise should in principle be stopped (Japan Sport Association guidelines for "
                "preventing heatstroke during exercise).",
            ),
            "days.weekdays": ("平日（月〜金）", "weekdays (Mon–Fri)"),
            "days.weekend": ("土日", "weekends"),
            "days.list": ("{names}曜", "{names}"),
            "hours.range": ("{open}〜{close}", "{open}–{close}"),
            # 直し方のチップ
            "chip.no_pets": ("ペットを連れずに", "Without pets"),
            "chip.focus": ("{tag}を中心に", "Focus on {tag}"),
            "chip.other_area": ("ほかの地域で", "Another area"),
            "chip.rain_mode": ("屋内と短い散策を優先", "Prioritize indoor activities and short walks"),
            "chip.fair_mode": ("晴れの前提で", "Assume fair weather"),
            "chip.harder": ("しっかり歩く（登山も）", "Walk more (incl. climbing)"),
            "chip.easier": ("もっと楽に", "Make it easier"),
            "chip.no_car": ("車なしで", "Without a car"),
            "chip.more": ("もっと{tag}を", "More {tag}"),
            "chip.steep": ("急な道を避ける", "Avoid steep paths"),
            "chip.avoid": ("{tag}を控えますか？", "Skip {tag}?"),
            # 注記（render.notes・templates の NOTE_*）
            "note.wish_solo_winter": (
                "{label}は、この時期の屋外は1人で歩かず複数で行動するよう呼びかけがあるので入れていません",
                "I left out {label} because outdoor walks this time of year are advised not to be done alone",
            ),
            "note.wish_blocked": ("{label}は入れていません（{reason}）", "I left out {label} ({reason})"),
            "note.winter_road": (
                "冬期閉鎖のため、鉾立・大平（5合目）方面の体験は入れていません",
                "Experiences toward Hokodate and Ohira (5th station) are left out: the road is closed in winter",
            ),
            "note.tozan": (
                "電波が届かない場所があります。地図は事前にダウンロードしておいてください",
                "Some places have no mobile signal. Download the map before you go",
            ),
            "note.dropped_pin": (
                "固定していた「{title}」は、今の条件では入れられないため外しました",
                'The pinned "{title}" was removed: it does not fit the current conditions',
            ),
            "note.uncombined": (
                "{missing}は、この日に同じ地域で一緒に組める体験がありませんでした。"
                "{focus}で、中心にする関心を選べます{other}",
                "Could not combine {missing} in one area on this date. "
                "Choose which interest to focus on with {focus}{other}",
            ),
            "note.focus_chip": ("「{chip}」", '"{chip}"'),
            "note.other_area": (
                "。「ほかの地域で」で地域を切り替えることもできます",
                '. You can also switch areas with "Another area"',
            ),
            "note.none_in_areas": (
                "{names}では、この条件で組める体験が見つかりませんでした。"
                "入れなかった理由を確認するか、ほかの地域を選んでください",
                "No experiences matching these conditions were found in {names}. "
                "Check why they were left out, or choose another area",
            ),
            "note.none_found": (
                "この条件で組める体験が見つかりませんでした。条件を変えてお試しください",
                "No experiences matching these conditions were found. Try changing the conditions",
            ),
            "note.need_date": ("行く日を教えてください", "Please tell me the date you want to go"),
            "note.past_date": (
                "過ぎた日付です。日付を選び直してください",
                "That date has passed. Please choose another date",
            ),
            "note.ask_time": ("何時ごろ出発しますか？", "What time will you set off?"),
            "note.day_over_today": (
                "今日の行程の時間は過ぎています。ほかの日を選んでください",
                "It is too late to plan today. Please choose another day",
            ),
            "note.day_over_late": (
                "その時間からは組めません。出発を早めるか、別の日を選んでください",
                "A plan cannot start that late. Start earlier or choose another day",
            ),
            "note.weather_updated": ("天気の情報が更新されました", "The weather information has been updated"),
            "note.period": (
                "{label}のどの日に行きますか？ 下のカレンダーで選ぶか、「{example}」のように教えてください",
                "Which day in {label} would you like to go? Choose from the calendar below, or tell me a date such as {example}",
            ),
            "note.area": ("{area}で組みました", "Planned in {area}"),
            "note.late_start": (
                "{start} の出発ではその日の行程は組めません（終了 {end} まで）。出発を早めるか別の日を選んでください",
                "A start at {start} leaves no time for a plan that day (the day ends at {end}). "
                "Start earlier or choose another day",
            ),
            "note.plan_updated": ("（プランを更新しました：{note}）", "(Plan updated: {note})"),
            # 変化の1行（preferences・engine・restore・plan_action）
            "diff.unchanged_area": (
                "（この日の地域の候補では、プランは変わりませんでした）",
                "(The plan did not change with this area's candidates for the day)",
            ),
            "diff.unchanged": ("（プランは変わりませんでした）", "(The plan did not change)"),
            "diff.added": ("（{slot}に{titles}を入れました）", "(Added {titles} to {slot})"),
            "diff.removed": ("（{titles}を外しました）", "(Removed {titles})"),
            "diff.replaced": ("（{slot}を{titles}に替えました）", "(Replaced {slot} with {titles})"),
            "diff.mixed": (
                "（{slot}に{titles}を入れて、{removed}を外しました）",
                "(Added {titles} to {slot} and removed {removed})",
            ),
            "diff.slot": ("{slot}を{titles}に", "{slot} to {titles}"),
            "diff.wrap": ("（{parts}替えました）", "(Changed {parts})"),
            "diff.title_join": ("」「", '", "'),
            "change.not_interested": (
                "『興味がない』を受けて、{tag}の体験を控えめにしました",
                'Noted "Not interested": less {tag}',
            ),
            "change.too_hard_steep": (
                "『きつそう』を受けて、急な道を避けて組み直しました",
                'Noted "Too hard": rebuilt avoiding steep paths',
            ),
            "change.too_hard_effort": (
                "『きつそう』を受けて、体力の目安を「{effort}」にしました",
                'Noted "Too hard": fitness set to "{effort}"',
            ),
            "change.removed_visited": ("行ったことがある「{title}」を外しました", 'Removed "{title}" (been there)'),
            "change.removed": ("「{title}」を外しました", 'Removed "{title}"'),
            "change.unpin": ("{slot}の固定を外しました", "Unpinned {slot}"),
            "change.pin": ("{slot}の「{title}」を固定しました", 'Pinned "{title}" in {slot}'),
            "change.rain_mode": (
                "屋内と短い散策を優先して組み直しました",
                "Replanned prioritizing indoor activities and short walks",
            ),
            "change.fair_mode": ("晴れの前提で組み直しました", "Replanned assuming fair weather"),
            "change.steep": ("急な道を避けて組み直しました", "Rebuilt avoiding steep paths"),
            "change.effort": ("体力の目安を「{effort}」にしました", 'Activity level set to "{effort}"'),
            "change.no_pets": ("ペットを連れない前提で組み直しました", "Rebuilt assuming no pets"),
            "change.no_car": ("車なしで行ける体験で組み直しました", "Rebuilt with places reachable without a car"),
            "change.other_area": ("{area}以外の地域で組みました", "Planned in an area other than {area}"),
            # 関心を外すと中立に戻す
            "change.interest_reset": ("{tag}の関心を元に戻しました", "Reset the interest in {tag}"),
            "change.more": ("{tag}を多めにしました", "More {tag}"),
            "change.less": ("{tag}を控えめにしました", "Less {tag}"),
            "change.focus": ("{tag}を中心にしました", "Focused on {tag}"),
            "change.focus_rest": ("（{rest}は控えめに）", " (less {rest})"),
            "change.avoid": ("{tag}の体験を外しました", "Removed {tag}"),
            "change.date_swap": (
                "{old}は{reason}ため、{new}に替えました",
                "{old} was replaced by {new} because {reason}",
            ),
            "change.date_dropped": ("{old}は{reason}ため外しました", "{old} was removed because {reason}"),
            "change.date_reselected": (
                "この日の組み合わせを選び直した",
                "the day's mix was chosen again for the new date",
            ),
            "change.date_added": ("{new}を入れました", "Added {new}"),
            "change.date": ("日付を{date}にしました", "Date set to {date}"),
            "change.date_period": ("日付を{label}で選び直します", "Let's pick a day in {label}"),
            "change.pins_removed": ("。固定を外しました", ". Pins removed"),
            "change.party": ("人数を{n}人にしました", "People set to {n}"),
            "change.youngest": ("同行者を「{v}」にしました", 'Group set to "{v}"'),
            "change.condition": ("「{word}」で組み直しました", 'Rebuilt with "{word}"'),
            "cond.has_75plus.yes": ("75歳以上の方あり", "someone aged 75+"),
            "cond.has_75plus.no": ("75歳以上の方なし", "no one aged 75+"),
            "cond.has_car.yes": ("車あり", "with car"),
            "cond.has_car.no": ("車なし", "no car"),
            "cond.pets.yes": ("ペット同伴", "with pets"),
            "cond.pets.no": ("ペットなし", "no pets"),
            "cond.wheelchair.yes": ("車椅子あり", "with wheelchair"),
            "cond.wheelchair.no": ("車椅子なし", "no wheelchair"),
            "change.start": ("出発を{t}にしました", "Start set to {t}"),
            "change.end_sunset": ("終了を日の入り（{t}）にしました", "End set to sunset ({t})"),
            "change.end_capped": ("終了を{t}（日の入り）にしました", "End set to {t} (sunset)"),
            "change.end": ("終了を{t}にしました", "End set to {t}"),
            "change.restored": ("「{title}」を候補に戻しました", 'Put "{title}" back in the candidates'),
            "change.undo_proposal": ("案{no}に戻しました", "Returned to proposal {no}"),
            "change.undo": ("1つ前のプランに戻しました", "Went back to the previous plan"),
            # 操作のエラー（ActionError。routers が 422 の文にする）
            "err.edit_here": ("この操作はここでは使えません", "This action is not available here"),
            "err.undo_here": ("元に戻すはここでは扱いません", "Undo is not handled here"),
            "err.activity_id": ("activity_id が不正です", "Invalid activity_id"),
            "err.slot_required": ("slot が必要です", "slot is required"),
            "err.nothing_to_pin": ("固定する体験がありません", "There is nothing to pin"),
            "err.chip": (
                "この選択肢は使えなくなりました。最新の選択肢から選び直せます",
                "This option is no longer available. You can choose from the latest options.",
            ),
            "err.interest_of": ("関心が不正です: {tag}", "Invalid interest: {tag}"),
            "err.interest": ("関心が不正です", "Invalid interest"),
            "err.action": ("操作が不正です: {kind}", "Invalid action: {kind}"),
            "err.date": ("日付を読めません: {v}", "Cannot read the date: {v}"),
            "err.party": ("人数が不正です", "Invalid number of people"),
            "err.youngest": ("同行者が不正です", "Invalid group"),
            "err.effort": ("体力が不正です", "Invalid fitness level"),
            "err.key": ("項目が不正です: {item}", "Invalid item: {item}"),
            "err.bool": ("真偽値ではありません: {v}", "Not a yes/no value: {v}"),
            "err.time": ("時刻が不正です: {v}", "Invalid time: {v}"),
            "err.start_early": (
                "出発は6時以降でお願いします。何時に出発しますか？",
                "Please depart at 6 am or later. What time would you like to leave?",
            ),
            "note.early_wait": (
                "最初の体験は{t}からなので、それまでは移動と休憩です。",
                "The first experience starts at {t}, so until then it's travel and a break.",
            ),
            "err.start_late": ("出発が遅すぎます（終了 {t} まで）", "Start is too late (the day ends at {t})"),
            "err.end_early": ("終了が早すぎます（出発は {t} から）", "End is too early (start is from {t})"),
            "err.restore": ("戻す体験が、外した体験の中にありません", "That experience is not among the removed ones"),
            "err.undo_unavailable": (
                "前の案を今の条件では組み直せなかったので、元に戻していません",
                "The previous plan could not be rebuilt under the current conditions, so nothing was undone",
            ),
            "err.nothing_to_undo": ("戻せるプランがありません", "There is no plan to go back to"),
            "err.not_savable": (
                "このプランは登録できません（日付の決まったプランだけ登録できます）",
                "This plan cannot be saved (only plans with a set date can be saved)",
            ),
            # 本文（planning/write/answer_text.py の plan_answer_text など。コードが書く）
            "answer.day_trip_only": (
                "このシステムは日帰りのプランだけを組みます。宿泊は含めず、1日分としてご案内します",
                "This assistant plans a single day trip. I'll plan one day and leave the overnight stay out.",
            ),
            "answer.unparsed_datetime": (
                "日付や時刻の語句を読み取れませんでした。日付の候補を選ぶか『明日』『14時から』のように書いてください",
                "I couldn't read the date or time in your message. Choose a suggested date or write it like 'tomorrow' or 'from 2 pm'.",
            ),
            "answer.party_restated": (
                "人数を言い直されたので、人数はまだ変えていません。大人と子どもがそれぞれ何人か、改めて教えてください",
                "You corrected the group size, so I haven't changed it yet. Please tell me how many adults and children are coming.",
            ),
            "edit.dropped_part": (
                "「{parts}」は、いっしょには直せなかったので反映していません。続けてもう一度お願いします。",
                'I couldn\'t apply "{parts}" at the same time, so it is not applied. Please ask for it again.',
            ),
            "answer.unread_part": (
                "「{parts}」の部分は反映できていません。1 つずつ言ってもらえれば直します。",
                "I couldn't apply \"{parts}\". If you tell me one request at a time, I'll fix it.",
            ),
            "answer.no_plan_yet": (
                "まだプランはできていません。いくつか条件が決まったら、組んでお見せします。",
                "There is no plan yet. Once a few conditions are settled, I'll build one and show it to you.",
            ),
            "answer.avoid_offer": (
                "「{tag}」を控えるかどうかは、下のボタンで決められます。いまのプランはそのままです。",
                'Whether to skip "{tag}" is up to you: use the button below. The plan stays as it is.',
            ),
            "answer.nothing_read": (
                "どこを変えたいのか読み取れませんでした。プランも条件も今のままです。たとえば「出発を10時にして」「温泉を外して」「人数を3人にして」のように言ってみてください。",
                'I couldn\'t tell what to change, so the plan and your conditions are as they were. You could say, for example, "Start at 10", "Remove the hot spring" or "Make it 3 people".',
            ),
            "answer.already_so": (
                "その条件はもう今のプランに入っています。プランはそのままです。",
                "That is already how the plan is set up, so nothing changes.",
            ),
            "answer.need_date": (
                "いつ行きますか？ 下のカレンダーで選ぶか、「25日」のように教えてください。",
                "When would you like to go? Choose from the calendar below, or tell me a date such as the 25th.",
            ),
            "answer.day_over_today": (
                "今日の行程の時間はもう過ぎています。ほかの日を教えていただくか、日付の候補から選んでください。",
                "It is already too late to plan today. Tell me another day, or choose from the date options.",
            ),
            "answer.day_over_late": (
                "その日は、その出発時刻からでは行程を組めません。出発を早めるか、ほかの日を教えていただくか、"
                "日付の候補から選んでください。",
                "A plan cannot be made from that start time on that day. Start earlier, "
                "tell me another day, or choose from the date options.",
            ),
            "answer.new_conversation": (
                "別の日の相談は新しい相談として始めると、前の予定と混ざりません。",
                "Start a new conversation for another day so it does not mix with this plan.",
            ),
            "answer.kept_plan": (
                "画面の{day}のプランはそのままにしています。{text}",
                "I kept the plan for {day} on screen as is. {text}",
            ),
            "answer.kept_plan_shown": (
                "画面の表示中のプランはそのままにしています。{text}",
                "I kept the plan on screen as is. {text}",
            ),
            "answer.plan_closing": ("注意はカードをご確認ください。", "See the cards for cautions."),
            "answer.empty_closing": (
                "入れなかった理由と、このプランの条件はカードで確認できます。",
                "See the cards for why experiences were left out and for the conditions.",
            ),
            "answer.made": (
                "{day}、{where} {n} 件のプランを組みました。",
                "For {day}, I planned {n} experiences{where}.",
            ),
            "answer.made_where": ("{area}で", " in {area}"),
            "answer.made_no_forecast": (
                "予報はまだ無いので、晴れの前提で組んでいます。",
                "There is no forecast yet, so I planned assuming fair weather.",
            ),
            "question.party": ("何人で行きますか？", "Who's going?"),
            "question.party_solo": ("ひとり", "Just me"),
            "question.party_two": ("大人2人", "2 adults"),
            "question.party_group": ("大人3人以上", "3+ adults"),
            "question.party_children": ("子どもと一緒", "With children"),
            "question.youngest": ("お子さんはおいくつですか？", "How old is your youngest child?"),
            "question.has_car": ("車で行きますか？", "Will you travel by car?"),
            "question.effort": ("山歩きはどのくらいがよいですか？", "How much mountain walking would you like?"),
            "question.interest": ("どんなことに興味がありますか？", "What interests you?"),
            "question.car_yes": ("車あり", "With a car"),
            "question.car_no": ("車なし", "Without a car"),
            "change.interest_selected": ("{tag}に合わせて組み直しました", "Replanned for {tag}"),
            "answer.made_rain": (
                "雨の予報なので、屋内と短い散策を優先しています。",
                "Rain is forecast, so I prioritized indoor activities and short walks.",
            ),
            "answer.made_rain_likely": (
                "降水確率が高く雨になりそうなので、屋内と短い散策を優先しています。",
                "Rain looks likely, so I prioritized indoor activities and short walks.",
            ),
            "answer.made_snow": (
                "雪の予報なので、屋内と短い散策を優先しています。",
                "Snow is forecast, so I prioritized indoor activities and short walks.",
            ),
            "answer.made_rain_asked": (
                "ご希望に合わせて、屋内と短い散策を優先しています。",
                "As you asked, I prioritized indoor activities and short walks.",
            ),
            "answer.found": ("{day}は、{found}", "For {day}, {found}"),
            "answer.none_cond": (
                "{day}は、{cond}の条件で組める体験が見つかりませんでした。",
                "For {day}, no experiences were found for these conditions: {cond}.",
            ),
            "answer.none": (
                "{day}は、条件に合う体験が見つかりませんでした。",
                "For {day}, no experiences matched the conditions.",
            ),
            "answer.cond_item": ("{label}「{value}」", "{label}: {value}"),
            "answer.cond_sep": ("・", "; "),
            "answer.group": ("{names}は、{clause}。", "{names}: {clause}."),
            "answer.group_noreason": ("{names}を入れました。", "Added {names}."),
            "answer.group_part": ("{where}の{titles}", "{titles} in {where}"),
            "answer.other": ("{where}は{title}", "{title} in {where}"),
            "answer.others_end": ("{items}です。", "{items}."),
            "answer.variety": ("いつもと違うものとして選びました", "picked as something different"),
            "answer.excluded": ("「{names}」は入れていません。{text}", 'Not included: "{names}". {text}'),
            # 場所の書かれていない質問の聞き返し（facility_questions.clarification）
            "clarify.from_plan": (
                "ほかの場所のことでしたら、場所の名前を教えてください。",
                "If you mean another place, please tell me its name.",
            ),
            "clarify.ask": ("どちらの場所のことですか？（例: {names}）", "Which place do you mean? (e.g., {names})"),
            "clarify.names_sep": ("・", " / "),
            # 会話の定型文（chat_turn。照合で本文が落ちた・エラー）
            "answer.empty": (
                "答えを作れませんでした。資料から回答をまとめられなかったため、もう一度質問してください。"
                "安全に関わること（入山の可否・クマ・天候・火山）は、現地の掲示や管理者の指示、"
                "最新の公式発表を優先してください。",
                "I could not put together an answer from the available materials. Please ask your question again. "
                "For anything related to safety (whether you may enter, bears, weather, the volcano), "
                "follow on-site signs, staff instructions and the latest official announcements.",
            ),
            "answer.no_grounded": (
                "手元の資料では確認できませんでした。",
                "I could not confirm this in the available materials.",
            ),
            "answer.fact_not_grounded": (
                "お尋ねの点は、公園の資料で確かめられた内容だけではお答えできませんでした。",
                "I could not answer that point using only what I could confirm in the park's materials.",
            ),
            "error.unreachable": (
                "AIサーバーに接続できませんでした。しばらくしてからお試しください。",
                "Could not connect to the AI server. Please try again later.",
            ),
            "error.generic": (
                "答えを作れませんでした。原因を確認できていません。入力した内容は残っています。もう一度送ってください。",
                "Could not create an answer. The cause is unclear. Your input is still here. Please send again.",
            ),
            "conv.new_title": ("新しい相談", "New conversation"),
            "saved.title": ("{label} {name}", "{label} · {name}"),
            # 道順（routes。error_code ごと）
            # 徒歩の長距離の注記
            "route.walk_long": (
                "徒歩では遠い区間があります（車の利用を想定した行程です）",
                "Some legs are long on foot; this plan assumes a car.",
            ),
            "route.partial": ("一部の区間の経路を取得できませんでした", "Some route sections could not be retrieved"),
            "route.failed": ("経路を取得できませんでした", "The route could not be retrieved"),
            "route.origin_far": (
                "出発点が道路から離れすぎています。道路の近くを選んでください",
                "The starting point is too far from a road. Choose a point near a road",
            ),
            "route.stop_far": (
                "一部の体験の地点が道路から離れています",
                "Some experience locations are far from a road",
            ),
            "route.disabled": ("ルート検索は使えません", "Route search is not available"),
            "route.unroutable": ("このプランの道順は出せません", "No route can be shown for this plan"),
        }
    ),
}


T.update(
    _kv(
        {
            "decision.forecast": (
                "{day}の予報を気象庁から取りました：{forecast}。",
                "Retrieved the JMA forecast for {day}: {forecast}. ",
            ),
            "decision.pop": ("降水確率{pop}%", "{pop}% chance of rain"),
            "decision.no_forecast": ("{day}は予報がまだ無いので、", "The forecast for {day} is not available yet, so "),
            "decision.failed": ("予報を取得できなかったので、", "The forecast could not be retrieved, so "),
            "decision.mode_rain": (
                "雨の予報なので、屋内と短い散策を優先して組みます",
                "Rain is forecast, so I prioritize indoor activities and short walks",
            ),
            "decision.mode_snow": (
                "雪の予報なので、屋内と短い散策を優先して組みます",
                "Snow is forecast, so I prioritize indoor activities and short walks",
            ),
            "decision.mode_rain_likely": (
                "降水確率が高く雨になりそうなので、屋内と短い散策を優先して組みます",
                "Rain looks likely, so I prioritize indoor activities and short walks",
            ),
            "decision.mode_fair": (
                "本降りの雨の予報ではないので、そのまま組みます",
                "No steady rain is forecast, so I proceed as planned",
            ),
            "decision.assume_fair": ("晴れの前提で組みます", "I assume fair weather"),
            "decision.request_rain": (
                "指定に沿って、屋内と短い散策を優先して組みます",
                "Following your request, I prioritize indoor activities and short walks",
            ),
            "decision.request_fair": (
                "指定に沿って、晴れの前提で組みます",
                "Following your request, I assume fair weather",
            ),
            "decision.instruction": ("指示どおり", "As requested, "),
            "decision.rain": ("雨", "rainy"),
            "decision.fair": ("晴れ", "fair-weather"),
            "decision.rain_reason": ("（屋内と短い散策を優先）", " (prioritizing indoor activities and short walks)"),
            "decision.check_forecast": ("。当日の確認に予報を入れます", ". Check the forecast on the day"),
            "decision.safety": (
                "警報・火山・クマの出没を確かめました：{parts}",
                "Checked weather warnings, volcano status and bear notices: {parts}",
            ),
            "decision.warnings_unknown": (
                "警報は取得できませんでした（当日の確認に入れます）",
                "Weather warnings could not be retrieved (check on the day)",
            ),
            "decision.warnings_later": ("警報は当日に確認します", "Check weather warnings on the day"),
            "decision.no_warnings": ("警報なし", "No weather warnings"),
            "decision.volcano": ("鳥海山はレベル{level}", "Mt. Chokai is at level {level}"),
            "decision.volcano_unknown": (
                "火山情報は取得できませんでした（当日の確認に入れます）",
                "Volcano status could not be retrieved (check on the day)",
            ),
            "decision.volcano_assumed": (
                "鳥海山の警戒レベルは不明のためレベル{level}として判定しました",
                "Mt. Chokai's warning level is unknown; evaluated as level {level}",
            ),
            "decision.bear": (
                "秋田県はクマの出没警報の期間中です",
                "The date is within an active bear warning period in Akita",
            ),
            "decision.conditions": (
                "条件：{party}人・{youngest}・{car}・体力{effort}。{constraints}",
                "Conditions: {party} people, {youngest}, {car}, effort {effort}. {constraints}",
            ),
            "decision.mountain": (
                "体力{effort}なので登山は入れません。",
                "With {effort} effort, mountain climbs are excluded. ",
            ),
            "decision.steep": ("急な道は避けます。", "Steep paths are avoided. "),
            "decision.no_car": (
                "車なしなので、公共交通やタクシー、自転車で行ける体験に絞ります（行き方は当日の確認に入れます）",
                "Without a car, only experiences reachable by public transport, taxi or bicycle are considered (how to get there is added to the on-the-day checks)",
            ),
            "decision.interests": ("関心は{tags}。", "Interests: {tags}. "),
            "decision.no_interests": (
                "関心はまだ聞いていないので、条件に合う地域を探しました。",
                "No interests have been specified, so I searched for an area matching the conditions. ",
            ),
            "decision.area": (
                "候補の地域のうち{area}で関心と条件に合う体験を組めました",
                "Among the candidate areas, {area} accommodated experiences matching the interests and conditions",
            ),
            "decision.pinned": (
                "固定した体験のある{area}で組みました",
                "Built the plan in {area}, where the pinned experience is located",
            ),
            "decision.other_area": (
                "{excluded}を除いて{area}で組みました",
                "Excluded {excluded} and built the plan in {area}",
            ),
            "decision.no_area": (
                "この条件で組める地域が見つかりませんでした",
                "No area could accommodate a plan under these conditions",
            ),
            "decision.excluded": (
                "入れなかった体験の主な理由：{reasons}",
                "Main reasons some experiences were left out: {reasons}",
            ),
            "decision.placed": (
                "{count} 件を {start}〜{end} に並べました{lunch}",
                "Arranged {count} experiences from {start} to {end}{lunch}",
            ),
            "decision.lunch": ("。昼食を {time} に入れました", "; lunch at {time}"),
            "decision.none": (
                "この条件で組める体験が見つかりませんでした",
                "No experiences could be placed under these conditions",
            ),
        }
    )
)


def english_rule_text(text: str) -> str:
    """英語の規則の文を残し、括弧書きの日本語の注を除く。"""
    text = re.sub(r"\([^()]*[ぁ-ゖァ-ヺ一-龯][^()]*\)", "", text)
    return re.sub(r"\s+([,.;:])", r"\1", re.sub(r" {2,}", " ", text)).strip()


def t(key: str, lang: str = "ja", **kw) -> str:
    """key の文を lang で返す（kw があれば埋める）。知らない言語は日本語に落とす。

    知らない key はテストでは KeyError、本番では警告を出して key をそのまま返す（画面を止めない）。
    """
    entry = T.get(key)
    if entry is None:
        if STRICT:
            raise KeyError(key)
        logger.warning("i18n: 辞書に無い key %s", key)
        return key
    text = entry.get(lang)
    if text is None:
        logger.warning("i18n: 言語 %s が無い（%s）。日本語で出す", lang, key)
        text = entry["ja"]
    if (
        lang == "en"
        and key in {"why.unparsed", "what.closed", "do.reception", "text.plain", "why.fare"}
        and re.search(r"[ぁ-ゖァ-ヺ一-龯]", str(kw.get("text", "")))
    ):
        return (
            "The published hours are only available in Japanese. Please check the official page."
            if key == "why.unparsed"
            else "The published information is only available in Japanese. Please check the official page."
        )
    if (
        lang == "en"
        and key
        in {
            "what.svc_station",
            "what.svc_walk_min",
            "what.svc_walk",
            "what.svc_by",
            "what.svc_days",
            "do.reception",
            "why.fare",
        }
        and any("The published information is only available in Japanese." in str(value) for value in kw.values())
    ):
        return "The published information is only available in Japanese. Please check the official page."
    rendered = text.format(**kw) if kw else text
    if lang == "en":
        rendered = re.sub(
            r"\b1 (experiences|stops|places|activities)\b",
            lambda m: (
                "1 " + {"experiences": "experience", "stops": "stop", "places": "place", "activities": "activity"}[m[1]]
            ),
            rendered,
        )
    return rendered


def _dt_text(dt, lang: str) -> str:
    """締切の日時。日本語「10月4日」（日の終わり）・「10月4日16時」・「5月8日10時30分」、英語 "10/4"・"10/4 16:00"。"""
    day_end = (dt.hour, dt.minute) == (23, 59)
    if lang != "en":
        if day_end:
            return f"{dt.month}月{dt.day}日"
        return f"{dt.month}月{dt.day}日{dt.hour}時{'' if dt.minute == 0 else f'{dt.minute}分'}"
    return f"{dt.month}/{dt.day}" if day_end else f"{dt.month}/{dt.day} {dt.hour}:{dt.minute:02d}"


def _days_text(days, sunday_first: bool, lang: str) -> str:
    """曜日の一覧 → 「平日（月〜金）」「土日」「月・水曜」（英語 "weekdays (Mon–Fri)"・"weekends"・"Mon / Wed"）。"""
    mon0 = sorted({(i - 1) % 7 if sunday_first else i for i in days})
    if set(mon0) == {0, 1, 2, 3, 4}:
        return t("days.weekdays", lang)
    if set(mon0) == {5, 6}:
        return t("days.weekend", lang)
    names = t("sep.list", lang).join(t(f"wd.{i}", lang) for i in mon0)
    return t("days.list", lang, names=names)


def _ordinal(n: int, lang: str) -> str:
    if lang != "en":
        return str(n)
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10 if n > 20 else n, "th")
    return f"{n}{suffix}"


def arg_text(v, lang: str = "ja"):
    """判定が組み立てた文の値（Hit.what_args・why_args）を lang の文字列にする。

    ("t", key) 辞書の語／("msg", key, args) 入れ子の文／("msgs", (msg, ...), sep_key) 文の並び／
    ("dt", datetime) 締切の日時／("hours", ((開, 閉), ...)) 営業時間／("days", (曜日, ...), 日曜始まりか)／
    ("ord", n) 第n／("wd", i) 曜日（月曜=0）／("q", 文) データの文（英語では日本語なら確認を促す固定文）／
    ("tel", 番号) 電話（英語では番号だけ）／("min", 分) 徒歩の分（英語は "about 15–25"）。それ以外はそのまま。
    """
    if not isinstance(v, tuple) or not v:
        return v
    kind = v[0]
    if kind == "t":
        return t(v[1], lang)
    if kind == "msg":
        return msg_text(v[1], v[2], lang)
    if kind == "msgs":
        return t(v[2], lang).join(arg_text(m, lang) for m in v[1])
    if kind == "dt":
        return _dt_text(v[1], lang)
    if kind == "hours":
        return t("hours.sep", lang).join(t("hours.range", lang, open=o, close=c) for o, c in v[1])
    if kind == "days":
        return _days_text(v[1], v[2], lang)
    if kind == "ord":
        return _ordinal(v[1], lang)
    if kind == "wd":
        return t(f"wd.{v[1]}", lang)
    if kind in ("q", "tel", "min"):
        return v[1] if lang != "en" else _data_en(kind, v[1])
    return v


_JA = re.compile(r"[ぁ-ゖァ-ヺ一-龯々〜（）「」。、]")
_PHONE = re.compile(r"0\d[\d-]{6,}\d")


def _quote(s: str) -> str:
    """英訳のない公開情報は原文を引用せず公式ページへ案内する。"""
    return (
        "The published information is only available in Japanese. Please check the official page."
        if s and _JA.search(s)
        else s
    )


def _data_en(kind: str, s: str) -> str:
    if kind == "tel":  # 「0234-72-5666（遊佐鳥海観光協会）／…」→ "0234-72-5666 / …"（括弧の注記は落とす）
        nums = _PHONE.findall(re.sub(r"（[^）]*）", "", s or ""))
        return " / ".join(nums) if nums else _quote(s)
    if kind == "min":  # 「約15〜25」→ "about 15–25"
        m = (s or "").replace("約", "about ").replace("〜", "–").strip()
        return t("walk.minutes_unknown", "en") if _JA.search(m) else m
    return _quote(s or "")


# 気象庁の天気の文（「晴れ時々くもり」「雨後くもり」）の英訳。日本語の文は変えない。
# 文を語に切り分け（長い語が先）、文法の形で組み立てる。形は次のとおり。
#   空（sky）＋時々・一時＋降水  → "Sunny with occasional rain" / "Cloudy with brief snow"
#   それ以外の時々・一時・時刻   → "Rain, occasionally sunny" / "Sunny, rain at night" / "Snow, briefly heavy"
#   後・のち                     → "Rain, later sunny"（「朝の内雨後晴れ」は "Rain in the morning, later sunny"）
# 表の語で切り分けられない字が残ったら、英語にせず日本語の文のまま返す（半端な訳を出さない）。
_WX_SKY = {"晴れ": "sunny", "晴": "sunny", "くもり": "cloudy", "曇り": "cloudy", "曇": "cloudy"}
_WX_COND = {
    **{k: (v, "sky") for k, v in _WX_SKY.items()},
    "大雨": ("heavy rain", "precip"),
    "大雪": ("heavy snow", "precip"),
    "暴風雪": ("snowstorm", "precip"),
    "雷雨": ("thunderstorms", "precip"),
    "霧雨": ("drizzle", "precip"),
    "みぞれ": ("sleet", "precip"),
    "雨": ("rain", "precip"),
    "雪": ("snow", "precip"),
    "雷": ("thunder", "precip"),
    "霧": ("fog", "other"),
    "風雪強い": ("strong winds and snow", "precip"),
    "止む": ("stopping", "other"),
    "強く降る": ("heavy", "other"),
    "激しく降る": ("heavy", "other"),
}
_WX_TIME = {
    "朝の内": "in the morning",
    "朝のうち": "in the morning",
    "朝夕": "in the morning and evening",
    "朝晩": "in the morning and evening",
    "朝": "in the morning",
    "午前": "in the morning",
    "昼前": "before noon",
    "昼頃": "around noon",
    "昼過ぎ": "in the afternoon",
    "午後": "in the afternoon",
    "夕方": "in the evening",
    "夜遅く": "late at night",
    "夜のはじめ頃": "in the early evening",
    "夜": "at night",
    "明け方": "at dawn",
    "未明": "before dawn",
    "日中": "during the day",
    "山沿い": "in the mountains",
    "海上海岸": "over the sea and coast",
    "所により": "in places",
}
_WX_ATT = {
    "で雷を伴い": "thunder",
    "で雷を伴う": "thunder",
    "雷を伴い": "thunder",
    "雷を伴う": "thunder",
    "で暴風を伴う": "violent winds",
    "で暴風を伴い": "violent winds",
}
_WX_LINK = {"時々": "occasional", "一時": "brief"}
_WX_LATER = ("後", "のち")
_WX_TOKENS = sorted([*_WX_COND, *_WX_TIME, *_WX_ATT, *_WX_LINK, *_WX_LATER, "から", "か", "は"], key=len, reverse=True)


def _wx_tokens(text: str) -> list[str] | None:
    out, i = [], 0
    while i < len(text):
        key = next((k for k in _WX_TOKENS if text.startswith(k, i)), None)
        if key is None:
            return None
        out.append(key)
        i += len(key)
    return out


def _wx_from(time: str) -> str:
    """「夕方から」→ "from the evening"、「昼頃から」→ "from around noon"、「夜から」→ "from night"。"""
    return "from " + (time if time.startswith("around ") else time.replace("in the ", "the ", 1).removeprefix("at "))


def _wx_clause(tokens: list[str]) -> str | None:
    """「後」で切った1つの部分を英語に。"""
    time_before = ""
    i = 0
    lead = ""
    if tokens and tokens[0] in _WX_LINK:  # 「晴れ後時々くもり」の「時々くもり」
        lead = _WX_LINK[tokens[0]]
        i = 1
    while i < len(tokens) and tokens[i] in _WX_TIME:  # 先頭の時刻は「Rain in the morning」の形で主の語に付ける
        time_before = _WX_TIME[tokens[i]]
        i += 1
    if i >= len(tokens) or tokens[i] not in _WX_COND:
        return None
    groups: list[dict] = []  # 主と、時々・一時などの足し
    link = ""
    time = ""
    from_ = False
    while i < len(tokens):
        tok = tokens[i]
        if tok in _WX_COND:
            text, kind = _WX_COND[tok]
            if i + 1 < len(tokens) and tokens[i + 1] == "か" and i + 2 < len(tokens) and tokens[i + 2] in _WX_COND:
                text += " or " + _WX_COND[tokens[i + 2]][0]  # 「雨か雪」「霧か霧雨」
                i += 2
            groups.append({"text": text, "kind": kind, "link": link, "time": time, "from": from_})
            link, time, from_ = "", "", False
        elif tok in _WX_ATT and groups:
            groups[-1]["text"] += (" and " if " with " in groups[-1]["text"] else " with ") + _WX_ATT[tok]
        elif tok in _WX_LINK:
            link = _WX_LINK[tok]
        elif tok in _WX_TIME:
            time = _WX_TIME[tok]
        elif tok == "から":
            from_ = True
        elif tok != "は":
            return None
        i += 1
    if link or time or from_ or not groups:
        return None
    first = groups[0]
    if lead:
        first["text"] = (
            (lead + " " + first["text"])
            if first["kind"] == "precip"
            else ("occasionally " if lead == "occasional" else "briefly ") + first["text"]
        )
    main = first["text"] + (" " + time_before if time_before else "")
    sky_main = groups[0]["kind"] == "sky"
    for g in groups[1:]:
        when = (" " + (_wx_from(g["time"]) if g["from"] else g["time"])) if g["time"] else ""
        word = g["text"]
        if g["link"] and sky_main and g["kind"] == "precip":
            main += f" with {g['link']} {word.replace(' with ', ' and ')}{when}"
        elif g["link"]:
            main += f", {'occasionally' if g['link'] == 'occasional' else 'briefly'} {word}{when}"
        elif sky_main and g["kind"] == "precip" and not g["time"]:
            main += f", {word}"
        else:
            main += f", {word}{when}"
    return main


def _wx_head(text: str) -> str:
    """読めない文でも、先頭が表の天気の語なら、その英語に「変化がある」と添えて返す（日本語のまま出さない）。先頭が読めなければ日本語のまま。"""
    key = next((k for k in sorted(_WX_COND, key=len, reverse=True) if text.startswith(k)), None)
    return f"{_WX_COND[key][0].capitalize()}, with some changes" if key else text


def weather_text(text: str, lang: str = "ja") -> str:
    """天気の文（気象庁の「晴れ時々くもり」）を lang で。英語は "Sunny, occasionally cloudy"。日本語はそのまま。

    英語でも、表の語で切り分けられない字が残る文（知らない語・助詞）は、先頭の語だけを英語にして "Sunny, with some changes" と言う
    （先頭も読めなければ日本語のまま）。半端な訳は出さない。
    """
    if lang != "en" or not text:
        return text
    tokens = _wx_tokens(text)
    if not tokens:
        return _wx_head(text)
    parts, current = [], []
    for tok in tokens:
        if tok in _WX_LATER:
            parts.append(current)
            current = []
        else:
            current.append(tok)
    parts.append(current)
    clauses = [_wx_clause(p) for p in parts]
    if any(c is None for c in clauses):
        return _wx_head(text)
    joined = ", later ".join(c for c in clauses if c)
    return joined[:1].upper() + joined[1:]


def msg_text(key: str, args: tuple = (), lang: str = "ja", **extra) -> str:
    """key と値の組（((名前, 値), ...)）から文を作る。値は arg_text で言語に合わせる。"""
    return t(key, lang, **extra, **{k: arg_text(v, lang) for k, v in args})


T.update(
    {
        "intake.car_yes0": {"ja": "車で行くんですね。", "en": "You'll drive — got it."},
        "intake.car_yes1": {"ja": "車での移動ですね。", "en": "By car, then."},
        "intake.car_yes2": {"ja": "車ありですね。", "en": "Driving sounds good."},
        "intake.car_no0": {"ja": "車なしですね。", "en": "No car — got it."},
        "intake.car_no1": {"ja": "車は使わないんですね。", "en": "Without a car, then."},
        "intake.car_no2": {"ja": "車なしで考えますね。", "en": "I'll plan around traveling without a car."},
    }
)

T.update(
    {
        "intake.skip": {"ja": "決めずに進める", "en": "Skip for now"},
        "answer.skip": {"ja": "決めずに進めてください", "en": "Skip this for now."},
        "option.more_experiences": {"ja": "ほかの候補を見る", "en": "Show other options"},
        "answer.more_experiences": {"ja": "ほかの候補を見せてください", "en": "Show me other options"},
        "answer.omakase": {"ja": "おまかせで組んでください", "en": "I'll leave it to you"},
        "answer.party_solo": {"ja": "ひとりで行きます", "en": "Just me"},
        "answer.party_two": {"ja": "大人2人で行きます", "en": "Two adults"},
        "answer.party_group": {"ja": "大人3人以上で行きます", "en": "Three or more adults"},
        "answer.party_children": {"ja": "子どもと一緒に行きます", "en": "With children"},
        "answer.youngest": {"ja": "いちばん下は{label}です", "en": "The youngest is {label}"},
        "answer.car_yes": {"ja": "車で行きます", "en": "We'll drive"},
        "answer.car_no": {"ja": "車はありません", "en": "No car"},
        "answer.effort_easy": {"ja": "ゆっくり歩ける程度がいいです", "en": "Easy walking, please"},
        "answer.effort_normal": {"ja": "ふつうに歩けます", "en": "Normal walking is fine"},
        "answer.effort_hard": {"ja": "しっかり歩きたいです", "en": "We'd like a good hike"},
        "answer.interest": {"ja": "{tag}が気になります", "en": "I'm interested in {tag}"},
        "intake.good_choice": {"ja": "{title}ですね。", "en": "{title} it is."},
        "intake.good_choice_unnamed": {"ja": "いいですね。", "en": "Good choice."},
        "note.answer_text": {"ja": "（{answer}）", "en": "({answer})"},
        "answer.experience": {"ja": "{title}がいいです", "en": "{title}, please"},
        "answer.experience_unnamed": {"ja": "これがいいです", "en": "This one, please"},
        "intake.time": {
            "ja": "何時ごろ出発して、何時ごろまで過ごしますか？",
            "en": "What time would you like to set off, and until when?",
        },
        "intake.effort": {"ja": "歩くのはどのくらいがよいですか？", "en": "How much walking would you like?"},
        "intake.ack0": {"ja": "{value}ですね。", "en": "{value} — got it."},
        "intake.ack1": {"ja": "{value}、承知しました。", "en": "{value}, then."},
        "intake.ack2": {"ja": "{value}、いいですね。", "en": "{value} sounds good."},
        "intake.skip0": {"ja": "わかりました。", "en": "Got it."},
        "intake.skip1": {"ja": "承知しました。", "en": "Understood."},
        "intake.skip2": {"ja": "では、そのまま進めます。", "en": "Let's carry on."},
        "intake.forecast": {"ja": "その日は{weather}の予報{pop}です。", "en": "{weather} is forecast that day{pop}."},
        "intake.pop": {"ja": "（降水確率{pop}%）", "en": " ({pop}% chance)"},
        "intake.duration": {"ja": "{title}は{duration}ほどです。", "en": "{title} takes about {duration}."},
        "intake.duration_unnamed": {"ja": "{duration}ほどです。", "en": "It takes about {duration}."},
    }
)


def norm_lang(lang: str | None) -> str:
    """ja / en のどちらか（それ以外は ja）。"""
    return lang if lang in LANGS else "ja"


T.update(
    {
        "theme.narrative": {"ja": "{title}：{first}から、{last}へ", "en": "{title}: from {first} to {last}"},
        "theme.values.one": {"ja": "{a}を大事にした1日", "en": "A day built around {a}"},
        "theme.values.two": {"ja": "{a}と、{b}を大事にした1日", "en": "A day built around {a} and {b}"},
        "reason.value": {"ja": "「{wish}」というご希望に合わせて選びました", "en": "Chosen for your wish to {wish}"},
        "value.wish.view": {"ja": "景色を眺めたい", "en": "take in the scenery"},
        "value.wish.learn": {"ja": "なるほどと思いたい", "en": "learn something and see why"},
        "value.wish.move": {"ja": "体を動かしたい", "en": "get moving"},
        "value.wish.rest": {"ja": "のんびりしたい", "en": "slow down and catch your breath"},
        "value.wish.local": {"ja": "土地の暮らしにふれたい", "en": "touch local life and faith"},
        "value.wish.unique": {"ja": "ここでしかできないことをしたい", "en": "do something you can only do here"},
    }
)

T.update(
    _kv(
        {
            "note.travel": (
                "移動時間は道路の距離からの目安です（渋滞・通行止めは含みません）",
                "Travel times are estimates based on road distances, excluding traffic and road closures.",
            ),
            "note.evening": (
                "日の入り（{sunset}）のあとは、屋内の施設だけにしています。帰りは暗い道の運転になるので、時間に余裕を。",
                "After sunset ({sunset}) the plan keeps to indoor facilities only. The drive back will be in the dark—allow extra time.",
            ),
            "note.count_unavailable": (
                "指定の体験数では組めないため、時間内で最も近い数にしました。",
                "The requested count does not fit; this plan uses the closest feasible count.",
            ),
            "note.pin_dropped": ("「{title}」は{reason}ため、固定を外しました。", "Unpinned {title} because {reason}."),
            "lunch.check_hours": ("営業時間は要確認", "Check opening hours"),
            "lunch.check_food": ("食事の提供は事前に確認してください", "Confirm food availability in advance"),
            "lunch.named_unavailable": (
                "指定のお昼の場所は、営業時間または移動時間の条件に合いませんでした。",
                "The requested lunch spot does not fit the opening hours or travel time.",
            ),
            "lunch.none_near": (
                "この近くに、体験と結びついたお昼の場所は見つかりませんでした。",
                "No lunch spot connected with the local experiences was found within reach.",
            ),
            "lunch.packed": (
                "行程の途中でお昼をとります（お弁当などの用意は事前に確認してください）",
                "Have lunch during the activity; confirm in advance whether to bring a packed lunch.",
            ),
            "lunch.included": ("昼食つきのプログラムです", "Lunch is included in the program."),
            "lunch.option.between": ("行程の途中で食べる", "On the way"),
            "lunch.option.morning": ("午前の体験の近くで食べる", "Near the morning stop"),
            "lunch.option.afternoon": ("午後の体験の近くで食べる", "Near the afternoon stop"),
            "lunch.kind.michinoeki": ("道の駅", "Roadside station"),
            "lunch.kind.farm": ("牧場", "Farm"),
            "lunch.kind.restaurant": ("食堂", "Restaurant"),
            "lunch.kind.lodge": ("山荘", "Lodge"),
            "lunch.kind.food_experience": ("食の体験", "Food experience"),
            "lunch.kind.onsen": ("温泉施設", "Hot spring facility"),
            "lunch.kind.visitor_center": ("ビジターセンター", "Visitor center"),
            "lunch.official": ("公式サイト", "Official site"),
            "lunch.position.between": ("行程の途中", "on the way"),
            "lunch.position.morning": ("午前の体験の近く", "near the morning stop"),
            "lunch.position.afternoon": ("午後の体験の近く", "near the afternoon stop"),
            "experience.more": (
                "こんなのはどうですか？気になるものを選んでください。",
                "How about these? Choose anything that interests you.",
            ),
            "experience.exhausted": (
                "今の条件で合うのはここまでです。ほかに気になる場所があれば、入力欄に名前を書いてください。",
                "These are all the options matching your conditions. If you have another place in mind, type its name in the message box.",
            ),
            "intake.named_add": ("{title}も入れますね。", "I’ll include {title} too."),
            "experience.unavailable": (
                "「{title}」は{reason}ため、この日は組めません。近い体験から選んでください。",
                "{title} cannot be planned on this day because {reason}. Please choose a similar experience.",
            ),
            "experience.reason.weather": (
                "気象の警報・風などの利用条件に合わない",
                "weather warnings or wind conditions prevent the activity",
            ),
            "experience.reason.road": (
                "鳥海ブルーラインが冬期閉鎖中（例年11月上旬〜4月下旬）の",
                "the Chokai Blue Line is closed for winter (usually early November to late April)",
            ),
            "experience.reason.actual_open": (
                "鳥海ブルーラインが冬期閉鎖中（今年の開通は{date}）の",
                "the Chokai Blue Line is closed for winter (it opens on {date} this year)",
            ),
            "experience.reason.deadline": (
                "予約の締切（{date}）を過ぎている",
                "the booking deadline ({date}) has passed",
            ),
            "experience.reason.effort": (
                "歩く量の目安（{effort}）を超える",
                "it exceeds your walking effort level ({effort})",
            ),
            "experience.reason.access": (
                "車なしで利用できる交通手段が合わない",
                "the available transport does not work without a car",
            ),
            "experience.reason.booking": (
                "予約の締切・受付条件を満たさない",
                "the booking deadline or booking requirements are not met",
            ),
            "experience.reason.ferry": (
                "航路が運休中、または運航を確認できない",
                "the ferry is suspended or its operation cannot be confirmed",
            ),
            "experience.reason.volcano": ("火山の警報・立入規制がある", "volcanic alerts or access restrictions apply"),
            "experience.reason.time": (
                "営業時間・日照や、この日の時間枠に収まらない",
                "it does not fit the opening hours, daylight or available time",
            ),
            "experience.reason.stay": ("宿泊が必要な体験の", "it requires an overnight stay"),
            "experience.reason.expired": ("体験情報の有効期限を過ぎている", "the activity information has expired"),
            "experience.reason.season_unknown": ("実施期間を確認できない", "its operating season cannot be confirmed"),
            "experience.reason.snow": (
                "積雪期の利用条件を満たさない",
                "the snow season access requirements are not met",
            ),
            "experience.reason.bear": ("クマの出没による利用制限がある", "bear activity restricts access"),
            "experience.reason.age": ("お子さんの年齢の利用条件を満たさない", "the child age requirements are not met"),
            "experience.reason.party": ("参加人数の利用条件を満たさない", "the group size requirements are not met"),
            "experience.reason.mobility": (
                "移動・車椅子の利用条件を満たさない",
                "the mobility or wheelchair access requirements are not met",
            ),
            "experience.reason.pets": ("ペット同伴では利用できない", "pets are not permitted"),
            "experience.reason.detail": ("{reason}（{detail}）", "{reason} ({detail})"),
            "experience.reason.rule": (
                "「{detail}」という利用制限がある",
                "the following restriction applies: {detail}",
            ),
            "experience.reason.range": ("{dates}の体験", "it runs {dates}"),
            "answer.party_count": ("{n}人で行きます", "There will be {n} of us"),
            "question.party_size": (
                "お子さんも入れて、何人で行きますか？",
                "Including the children, how many of you are going?",
            ),
            "experience.reason.conditions": ("この日の条件に合わない", "it does not meet the day's conditions"),
            "experience.reason.rain": ("雨の予報の", "rain is forecast"),
            "experience.reason.rain_snow": ("雪の予報の", "snow is forecast"),
            "experience.reason.rain_likely": ("降水確率が高く雨になりそうな", "rain looks likely"),
            "experience.reason.rain_asked": ("雨の日向けにするご希望の", "you asked for a rainy-day plan"),
            "experience.reason.season_edge": (
                "例年の期間の境目に近く、今年の日程が分からない",
                "it is near the edge of its usual season and this year's dates are not known",
            ),
            "experience.reason.season": ("期間外の", "it is outside its season"),
            "experience.reason.closed": ("休みの", "it is closed"),
            "change.day.pace": ("一日のペースを変えました。", "Updated the pace of the day."),
            "change.day.count_morning": ("午前の体験数を変えました。", "Updated the morning activity count."),
            "change.day.count_afternoon": ("午後の体験数を変えました。", "Updated the afternoon activity count."),
            "change.day.count_total": ("一日の体験数を変えました。", "Updated the day's activity count."),
            "change.day.period_tag": (
                "時間帯の体験の種類を変えました。",
                "Updated the activity type for that part of the day.",
            ),
            "change.day.lunch_position": ("お昼の位置を変えました。", "Updated the lunch position."),
            "change.day.lunch_spot": ("お昼の場所を変えました。", "Updated the lunch spot."),
            "change.day.lunch_near": (
                "お昼をとる場所の近くを指定しました。",
                "Updated the location to have lunch near.",
            ),
        }
    )
)

T.update(
    _kv(
        {
            "note.travel_no_car": (
                "車なしの場合も車の所要時間を目安にしています（バス・タクシーの待ち時間は含みません）",
                "Without a car, driving times are still used as a guide; bus and taxi waiting times are excluded.",
            )
        }
    )
)

T.update(
    _kv(
        {
            "change.day.lunch_position_to": ("お昼を{position}にしました。", "Set lunch to {position}."),
            "change.day.count": (
                "{period}の体験数を{count}件にしました。",
                "Set the {period} activity count to {count}.",
            ),
        }
    )
)

T.update(
    _kv(
        {
            "change.day.count_unavailable": (
                "{period}にもう1つ入れようとしましたが、この日の時間と条件に合う体験が見つかりませんでした",
                "I tried to add one more stop {period}, but nothing else fits the time and conditions that day.",
            ),
            "change.day.added": ("{period}に{titles}を足しました", "I added {titles} {period}."),
            "change.day.reduced": (
                "{titles}を外して、ゆとりを持たせました",
                "I removed {titles} to leave more breathing room.",
            ),
            "change.day.lunch_unavailable": (
                "{place}の近くに、体験と結びついたお昼の場所が見つかりませんでした",
                "I could not find an activity-linked lunch spot near {place}.",
            ),
            "change.day.lunch_already": (
                "お昼はすでに{place}の近くです（{name}{travel}）",
                "Lunch is already near {place} ({name}{travel}).",
            ),
            "change.day.lunch_named": ("お昼を{name}にしました{travel}", "Lunch is now at {name}{travel}."),
            "change.day.lunch_selected": (
                "お昼は{place}の近くの{name}にしました{travel}",
                "I set lunch at {name} near {place}{travel}.",
            ),
        }
    )
)

T.update(_kv({"dismiss.booking": ("予約なしを希望", "Prefer no booking")}))

# 条件シートの表示語に合わせる
T.update(
    {
        "req.adults": {"ja": "大人だけ", "en": "Adults only"},
        "req.preschool": {"ja": "未就学", "en": "Preschool"},
        "req.elementary_low": {"ja": "小学1〜3年", "en": "Grades 1–3"},
        "req.elementary_high": {"ja": "小学4〜6年", "en": "Grades 4–6"},
        "req.junior_high_plus": {"ja": "中学生以上", "en": "Junior high or older"},
        "req.available": {"ja": "あり", "en": "Available"},
        "req.no_car": {"ja": "なし", "en": "No car"},
        "req.easy": {"ja": "らく", "en": "Easy"},
        "req.normal": {"ja": "ふつう", "en": "Normal"},
        "req.hard": {"ja": "しっかり", "en": "Active"},
        "req.car": {"ja": "車", "en": "Car"},
        "req.effort": {"ja": "体力", "en": "Activity level"},
        "req.interest": {"ja": "関心", "en": "Interests"},
        "req.label_date": {"ja": "日にち", "en": "Date"},
        "req.start": {"ja": "出発", "en": "Departure"},
        "req.end": {"ja": "終了", "en": "Finish"},
        "req.sunset": {"ja": "日の入りまで", "en": "Until sunset"},
        "req.size": {"ja": "人数", "en": "Party size"},
        "req.youngest": {"ja": "いちばん年下の人", "en": "Youngest person"},
        "req.senior": {"ja": "75歳以上がいる", "en": "Age 75 or older"},
        "req.wheelchair": {"ja": "車椅子", "en": "Wheelchair"},
        "req.pets": {"ja": "ペット", "en": "Pets"},
        "req.origin": {"ja": "出発", "en": "From"},
        "req.return_trip": {"ja": "到着地を出発地と同じにする", "en": "Finish back at the start"},
        "req.tag.mountain": {"ja": "山歩き・登山", "en": "Hiking & climbing"},
        "req.tag.wetland_forest": {"ja": "湿原・森・花", "en": "Wetlands, forests & flowers"},
        "req.tag.water": {"ja": "滝・湧水・海", "en": "Waterfalls, springs & sea"},
        "req.tag.faith_history": {"ja": "歴史・信仰・祭り", "en": "History, faith & festivals"},
        "req.tag.food": {"ja": "食・酒・牧場", "en": "Food, sake & farms"},
        "req.tag.onsen": {"ja": "温泉・ひと休み", "en": "Hot springs & rest"},
        "req.tag.snow": {"ja": "雪あそび", "en": "Snow play"},
        "req.tag.drive_cycle": {"ja": "ドライブ・自転車", "en": "Driving & cycling"},
        "req.kept": {
            "ja": "新しい条件でも、この日の候補では今の体験がいちばん合っていたので、プランはそのままにしました。",
            "en": "With the new conditions, the current experiences were still the best fit for that day, so I kept the plan.",
        },
        "req.unavailable": {"ja": "なし", "en": "Not available"},
        "req.updated": {"ja": "条件を更新しました。", "en": "I updated the conditions."},
    }
)
