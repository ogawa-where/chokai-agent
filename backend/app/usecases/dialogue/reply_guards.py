"""通常の答えとプランの答えに共通の、返事の整え（履歴との重複・繰り返しの除去。純粋な関数）。"""

import re

from app.usecases.text import reply_key


def strip_plan_marks(old):
    return re.sub(
        r"（プランを表示しました。[^）]*）|\(Plan displayed\.[^)]*\)|［前のプラン：[^］]*］|\[Previous plan:[^\]]*\]",
        "",
        old or "",
    )


def distinct_plan_reply(text, history, lang="ja", *, changed=False):
    # 履歴のプランの返事は印＋最初の1文（history_message）なので、印を除いて「同じか、最初の文が同じ」を見る
    key = reply_key(text or "")
    first = reply_key(sentences(text)[0]) if text and sentences(text) else ""
    if text and any(
        (k := reply_key(strip_plan_marks(old))) and (key == k or (len(first) >= 8 and first == k) or key in k)
        for old in history[-3:]
    ):
        if changed:
            return "I updated the plan." if lang == "en" else "プランを更新しました。"
        variants = (
            ("The plan remains unchanged.", "We are keeping the current itinerary.", "The stops stay as they are.")
            if lang == "en"
            else ("行程はこのままです。", "プランは変えていません。", "今の行程を残しています。")
        )
        return next((v for v in variants if all(reply_key(v) != reply_key(old) for old in history[-3:])), variants[0])
    return text


def strip_history_markers(text, lang="ja", *, changed=False):
    cleaned = re.sub(
        r"（プランを表示しました。[^）]*）|\(Plan displayed\.[^)]*\)|［前のプラン：[^］]*］|\[Previous plan:[^\]]*\]",
        "",
        text,
    ).strip()
    if not cleaned and not (text or "").strip():
        return (
            ""  # 印を取ったのではなく元から空（空の返事は呼び出し側の定型に任せる。「プランは変えていません」にしない）
        )
    return cleaned or (
        ("I updated the plan." if lang == "en" else "プランを更新しました。")
        if changed
        else ("The plan remains unchanged." if lang == "en" else "プランは変えていません。")
    )


def activity_hint_known(addition, user_text, history, names=()):
    if any(name and name.casefold() in user_text.casefold() for name in names):
        return True
    if re.search(r"最初の場所|さっきの|その場所|その滝|first stop|the walk|that place|that waterfall", user_text, re.I):
        return True
    name = re.split(r"はもうプランに入っています| is already in your plan", addition)[0]
    return any(
        name in old and ("はもうプランに入っています" in old or "already in your plan" in old) for old in history
    )


def novel_caveats(caveats, history, user_text, lang, render):
    # 危険を直接聞かれたら、くり返しでも今の注意を残す
    direct = re.search(
        r"クマ|熊|くま|雪|火山|単独|一人|日没|航路|早朝|電波|圏外|子ども|子供|安全|危険|注意|bear|snow|volcan|alone|solo|sunset|ferry|signal|child|safe|danger|precaution",
        user_text,
        re.I,
    )
    return [
        c
        for c in caveats
        if direct
        or not any(
            c.rule_id in old
            or reply_key(c.text(lang) if callable(getattr(c, "text", None)) else render([c], lang=lang))
            in reply_key(old)
            for old in history[-6:]
        )
    ]


def dedupe_confirmation(text):
    parts = re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)|(?<=\n)", text)
    indices = [
        i
        for i, p in enumerate(parts)
        if re.search(r"一次情報.*(?:確認|参照)|(?:check|confirm|consult|verify).*?(?:official|primary)", p, re.I)
    ]
    for i in indices[:-1]:
        # 単独の確認の促しだけを落とし、事実・安全の条件は残す
        if (
            len(parts[i]) < 100
            and not _SAFETY.search(parts[i])
            and "【注意】" not in text
            and not re.search(
                r"\d|必須|禁止|閉鎖|警戒|危険|注意|安全|クマ|熊|雪|火山|単独|一人|日没|航路|must not|closed|risk|danger|bear|snow|volcan|alone|sunset|ferry|warning|caution",
                parts[i],
                re.I,
            )
        ):
            parts[i] = ""
    return "".join(parts) if len(indices) > 1 else text


_SKIP_ACKS = (
    "わかりました。",
    "承知しました。",
    "では、そのまま進めます。",
    "Got it.",
    "Understood.",
    "Let's carry on.",
)
_STILL_OPEN = {"ja": "答えは、決まったらで大丈夫です。", "en": "No rush, just answer whenever you are ready."}


def omit_repeated_pending_question(text, payload, previous, lang="ja"):
    """待っている問いは、直前の返事がその問いでなかったときだけ繰り返す（カードに見えている）。

    問いの文を落として受け答えの定型（「では、そのまま進めます」）しか残らなければ、急がなくてよいことを短く言う
    （空の返事にも、同じ定型の繰り返しにもしない）。"""
    if not payload.status.startswith("need_") or not previous or not text:
        return text
    question = payload.question.text if payload.question else (payload.notes[0] if payload.notes else "")
    parts = re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)", question)
    tail = next((p.strip() for p in reversed(parts) if p.strip()), "")
    if not tail or reply_key(tail) not in reply_key(previous):
        return text
    rest = text.replace(tail, "").strip()
    if (
        not reply_key(rest)
        or any(reply_key(rest) == reply_key(a) for a in _SKIP_ACKS)
        or reply_key(rest) == reply_key(previous)
    ):
        still = _STILL_OPEN["en" if lang == "en" else "ja"]
        return still if reply_key(still) not in reply_key(previous) else rest or still
    return rest


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)|\n+", text or "") if s.strip()]


def _grams(text, n=4):
    k = reply_key(text)
    return {k[i : i + n] for i in range(max(len(k) - n + 1, 1))} if k else set()


def repeats_recent(text, history, *, last=3, threshold=0.5):
    """返事が直近の返事のどれかと似すぎている（同じ文がある・文字 4-gram の Jaccard が高い）。"""
    recent = [h for h in history[-last:] if h]
    if text and any(reply_key(text) == reply_key(h) for h in recent):
        return True  # 短い返事（「ええ。」）でも、まるごと同じなら繰り返し
    keys = {reply_key(s) for h in recent for s in sentences(h) if len(reply_key(s)) >= 6}
    if any(reply_key(s) in keys for s in sentences(text) if len(reply_key(s)) >= 6):
        return True
    mine = _grams(text)
    return any(mine and (g := _grams(h)) and len(mine & g) / len(mine | g) >= threshold for h in recent)


def drop_recent_sentences(text, history, *, last=3):
    """直近の返事にすでにある文（6字以上）を落とす。全部落ちたら空文字。"""
    keys = {reply_key(s) for h in history[-last:] if h for s in sentences(h) if len(reply_key(s)) >= 6}
    return "".join(
        s
        for s in re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)", text or "")
        if not (len(reply_key(s)) >= 6 and reply_key(s) in keys)
    ).strip()


def small_talk_retry_instruction(previous, lang="ja"):
    if lang == "en":
        return (
            'Your draft repeated what you said a moment ago: "'
            + previous[:160]
            + '". Reply with a different short sentence '
            "that picks up something from the conversation, without repeating any earlier sentence or closing."
        )
    return (
        "下書きが直前の返事「" + previous[:120] + "」と同じ言い回しになりました。前の返事のどの文・締めも繰り返さず、"
        "会話の中の別のことに一言触れる、違う短い一文で返してください（「ええ。」だけにしない）。"
    )


_MINIMAL = {
    "ja": {
        "thanks": ("どういたしまして。", "お役に立ててよかったです。", "いえいえ。"),
        "closing": ("楽しい一日になりますように。", "いってらっしゃい。良い旅を。", "お気をつけて。"),
        "feeling": ("そう言ってもらえてうれしいです。", "ほんとうに、楽しみですね。", "いいですよね。"),
        "ack": ("ええ、そうなんです。", "そうですね。", "ええ。"),
    },
    "en": {
        "thanks": ("You're welcome.", "Happy to help.", "Any time."),
        "closing": ("Have a lovely day out.", "Enjoy the trip.", "Take care out there."),
        "feeling": ("Glad you like it.", "It really is.", "I think so too."),
        "ack": ("Yes, exactly.", "Right.", "Indeed."),
    },
}


# プランが表示されているときの相づちへの返事。プランの中身（体験・お昼・時刻）には触れない。次にできることを1つだけ添える
_PLAN_ACK = {
    "ja": {
        "thanks": (
            "どういたしまして。時間や順番を変えたいときは、そのまま伝えてください。",
            "いえいえ。気になる体験があれば、入れ替えもできます。",
        ),
        "feeling": (
            "そう言ってもらえてうれしいです。気になるところは、いつでも直せます。",
            "ありがとうございます。時間や体験を変えたいときは、そのまま伝えてください。",
        ),
        "ack": ("はい。変えたいところがあれば、そのまま伝えてください。", "ええ。時間や順番の変更もできます。"),
    },
    "en": {
        "thanks": (
            "You're welcome. If you want to change the timing or the order, just tell me.",
            "Happy to help. I can swap an experience if you'd like.",
        ),
        "feeling": (
            "Glad you like it. Anything you'd like to adjust, just say so.",
            "Thank you. If you want to change the timing or an experience, just tell me.",
        ),
        "ack": (
            "Sure. If there's anything to change, just tell me.",
            "Right. I can also change the timing or the order.",
        ),
    },
}


def plan_ack(history, lang="ja", kind="ack"):
    """プラン表示中の相づち・お礼・感想への決まった返事（LLM に書かせると、無い昼食や変わっていない点を語るため）。別れの言葉は別の表。"""
    if kind == "closing":
        return minimal_ack(history, lang, kind)
    table = _PLAN_ACK["en" if lang == "en" else "ja"]
    options = table.get(kind) or table["ack"]
    recent = {reply_key(h) for h in history[-3:] if h}
    return next((o for o in options if reply_key(o) not in recent), options[-1])


def minimal_ack(history, lang="ja", kind="ack"):
    """相づちの返事の最後の受け皿。種類（お礼・締め・感想・相づち）に合わせ、直近3件と違うものを選ぶ。"""
    table = _MINIMAL["en" if lang == "en" else "ja"]
    options = table.get(kind) or table["ack"]
    recent = {reply_key(h) for h in history[-3:] if h}
    return next((o for o in options if reply_key(o) not in recent), options[-1])


_CONFIRM = re.compile(
    r"一次情報.*(?:確認|参照)|最新(?:の)?(?:情報|状況).*(?:確認|ご覧)|(?:check|confirm|verify).{0,60}(?:latest|current|official|primary|before (?:you go|visiting|planning))",
    re.I,
)
_VOLATILE = re.compile(
    r"\d+\s*円|料金|入浴料|運賃|電話|\d+[-‐−]\d+|営業|開館|運行|運航|開通|予約|締切|休業|休館|定休|期間|連絡先|\b(?:yen|fees?|prices?|fares?|phone|telephone|deadline|schedule|season|opening hours|open from|operat\w*|reservations?|booking)\b",
    re.I,
)
_SAFETY = re.compile(
    r"【注意】|ないでください|を控えて|避けて|近づかない|禁止|立入|中止|増水|雷|落石|do not|don.t|avoid|stay away|never|must|prohibited|closed|クマ|熊|雪|火山|警戒|噴火|単独|日没|危険|注意|安全|bear|snow|volcan|alert|alone|sunset|danger|caution|safety",
    re.I,
)


def drop_repeated_confirmation(text, history, *, last=2):
    """「最新情報は一次情報でご確認ください」を毎ターン付けない。

    直近の返事にすでに確認の促しがあり、今の返事が変わりうる値（料金・営業・運行・予約）を書いていなければ、
    確認の促しだけの短い文を落とす。安全に関わる文・数値を含む文は残す。"""
    if (
        not text
        or "【注意】" in text
        or not any(_CONFIRM.search(h or "") for h in history[-last:])
        or _VOLATILE.search(text)
    ):
        return text
    parts = re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)|(?<=\n)", text)
    kept = [
        p
        for p in parts
        if not (_CONFIRM.search(p) and len(p) < 140 and not _SAFETY.search(p) and not re.search(r"\d", p))
    ]
    out = "".join(kept).strip()
    return out if out else text


_CITATION = re.compile(r"出典|Sources?:|\.md\s*>|確認先")
_ALREADY_SAID = {
    "ja": "先ほどお伝えしたとおりで、そこは変えられませんでした。",
    "en": "As I mentioned, that part couldn't be changed.",
}


def drop_consecutive_repeats(text, previous, *, keep_safety=True):
    """直前の返事と一字一句同じ文（8字以上）を今の返事から落とす。

    モデルが前の返事の口癖（「…はもうプランに入っています」）を真似る・コードの返事が同じ一文を毎回添えるのを止める。
    出典の行・安全に関わる文は残す。全部落ちたら空文字（呼び出し側が決める）。"""
    if not text or not previous or "【注意】" in text:
        return text
    keys = {reply_key(s) for s in sentences(previous) if len(reply_key(s)) >= 8}
    if not keys:
        return text
    out = []
    for line in re.split(r"(\n)", text):
        if line == "\n":
            out.append(line)
            continue
        parts = re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)", line)
        kept = [
            p
            for p in parts
            if not (
                len(reply_key(p)) >= 8
                and reply_key(p) in keys
                and not _CITATION.search(p)
                and not (_VOLATILE.search(text) and (_CONFIRM.search(p) or re.search(r"年度|year|season", p, re.I)))
                and not (keep_safety and _SAFETY.search(p))
            )
        ]
        out.append("".join(kept).strip() if len(kept) != len(parts) else line)
    result = re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()
    return result


def already_said(lang="ja"):
    return _ALREADY_SAID["en" if lang == "en" else "ja"]


def drop_scope_intake(text, lang="ja"):
    """scope_note が勝手に始めた宿泊・行き先の聞き取りを残さない。"""
    forbidden = re.compile(
        r"何の(?:企画|計画|ご依頼|プラン)か|どういったご依頼|鳥海国定公園での[^。！？?]*でしょうか|何の企画|何の計画|何のプラン|どんなご依頼"
        r"|what (?:kind of|sort of) (?:plan|request)|do you mean[^.!?]*chokai|宿泊|何泊|どこへ(?:の)?旅行|どこへの旅行|別の地域|\bovernight\b|how many nights|where.*(?:trip|travel)|another (?:area|region)",
        re.I,
    )
    kept = [s for s in sentences(text) if not forbidden.search(s)]
    return (" " if lang == "en" else "").join(kept).strip() or (
        "What would you like to do in Chokai Quasi-National Park?"
        if lang == "en"
        else "鳥海国定公園で、どんなことをしたいですか？"
    )


def drop_pending_prompt(text, payload, lang="ja"):
    """事実の返答には、画面に残っている聞き取りの問いを付けない。"""
    from app.usecases.dialogue.plan_day_routing import with_pending_card

    current = with_pending_card(payload)
    q = current.question if current else None
    if not q:
        return text
    subjects = {
        "visit_date": r"日付|何日|いつ|\b(?:date|which day|when)\b",
        "start_time": r"時刻|何時|\b(?:time|start|leave)\b",
    }.get(q.key)
    tail = sentences(q.text)[-1] if sentences(q.text) else ""
    # 問いかけ・頼みの文だけ（「雪解けの時期（when）が見頃」のような事実の文は残す）。
    ask = r"教え|選ん|決め|知らせ|[？?]|\b(?:tell me|let me know|choose|pick|give me|could you|would you)\b"
    parts = re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)|(?<=\n\n)", text)
    kept = [
        s
        for s in parts
        if not (
            (tail and reply_key(s) == reply_key(tail))
            or (subjects and re.search(subjects, s, re.I) and re.search(ask, s, re.I))
        )
    ]
    return "".join(kept).strip() or text


_PLAN_CLAIM = re.compile(
    r"組みました|組みます|組んでみました|確定(?:します|しました|いたします)|(?:プラン|案|行程|日程)[^。！？!?\n]*?(?:にしました|を作りました|を作成しました|ができました|が完成|をお出しします)"
    r"|\b(?:I(?:'ve| have)\s+(?:put together|planned|built|made|created|set up|finali[sz]ed)|I(?:'ll| will)\s+(?:finali[sz]e|confirm)"
    r"|(?:the |your )?(?:plan|itinerary) is (?:ready|set|confirmed|done)|here(?:'s| is) (?:the|your) (?:plan|itinerary))\b",
    re.I,
)


def drop_plan_claims(text, lang="ja"):
    """プランが 1 つも出ていない返事（聞き取りの途中・最初の相談）の本文から、「組みました」「確定します」のようにプランができたと言う文を落とす。
    プランを返していないのに言うのは偽りになる。全部落ちたら、まだ組めていないと言う。"""
    en = lang == "en"
    parts = [x for x in re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)|(?<=\n)", text) if x.strip()]
    kept = [x for x in parts if not _PLAN_CLAIM.search(x)]
    if len(kept) == len(parts):
        return text
    return "".join(kept).strip() or ("No plan has been made yet." if en else "まだプランは組めていません。")


_BULLET = re.compile(r"^\s*(?:[-*・•●]|\d+[.)）])\s*(.+?)\s*$")


def drop_option_bullets(text, payload):
    """画面に出ている問いの選択肢（ボタン）を、本文の箇条書きでもう一度並べない（押せない同じ一覧が二重に出る）。"""
    from app.usecases.dialogue.plan_day_routing import with_pending_card

    current = with_pending_card(payload)
    q = current.question if current else None
    if not q or not q.options:
        return text
    labels = [k for o in q.options for k in (reply_key(o.label), reply_key(o.answer or "")) if len(k) >= 2]
    lines = text.split("\n")
    kept = []
    for line in lines:
        m = _BULLET.match(line)
        key = reply_key(m[1]) if m else ""
        if key and any(key == k or key in k or k in key for k in labels):
            continue
        kept.append(line)
    cleaned = "\n".join(kept).strip()
    return re.sub(r"\n{3,}", "\n\n", cleaned) or text
