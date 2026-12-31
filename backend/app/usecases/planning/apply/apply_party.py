"""発話の語から人数・同行者・年齢・車・安全条件を拾って条件に当てる。"""

from __future__ import annotations

import re
import unicodedata

from app.usecases.i18n import t as tr
from app.usecases.planning.apply.args_context import ApplyContext, logger
from app.usecases.planning.core.plan_context import active as intake_active
from app.usecases.planning.read.condition_mentions import (
    CHILD_COUNT_JA,
    CHILD_JA,
    CHILD_NEG_JA,
    COMPANIONS,
    NEG_AFTER_EN,
    NEG_BEFORE_EN,
    SAFETY_BOOLS,
    car_mention,
    safety_mentions,
)
from app.usecases.planning.read.matching import evidence_ok, grade_specific
from app.usecases.planning.read.party_roster import (
    friends_count,
    party_restated,
    party_talk,
    restated_party,
    roster_total,
)
from app.usecases.text import nfkc


def apply_safety_mentions(ctx: ApplyContext) -> None:
    """安全に関わる条件（人数・年齢・車・ペット・体力）を、LLM の引数と語の照合の両方で当てる。"""
    args, out, user_text = ctx.args, ctx.out, ctx.user_text
    act = ctx.act
    mentions = safety_mentions(user_text)
    # 75歳以上・車椅子は LLM が「70代」「ベビーカー」を取り違えやすいので、safety_mentions（語の照合）だけで決める
    for key in ("party_size", "youngest", "has_car", "pets", "effort"):
        arg = getattr(args, key)
        if arg is None:
            continue
        if not evidence_ok(arg.evidence, user_text):
            out.dropped.append(f"{key}:{arg.evidence}")
            continue
        if key == "party_size" and party_restated(user_text):
            out.dropped.append(f"party_size:restated:{arg.evidence}")
            continue
        if key == "youngest" and only_for_children(user_text) and not grade_specific(arg.evidence):
            out.dropped.append(f"youngest:child_friendly:{arg.evidence}")  # 「子ども向け」は同行者の学年ではない
            continue
        if key == "youngest" and party_restated(user_text) and not grade_specific(arg.evidence):
            out.dropped.append(f"youngest:restated:{arg.evidence}")  # 言い直しの「子ども」から学年を推測しない
            continue
        # 子どもの人数から大人の人数をモデルが補わないよう、明示の人数だけ受ける
        if key == "party_size" and re.search(
            r"子ども|子供|子連れ|\b(?:kids?|children|son|daughter)\b", user_text, re.I
        ):
            if not re.search(
                r"大人\s*\d+人|(?<!子ども)(?<!子供)\b\d+ (?:adults?|people)\b|家族\d+人|family of", user_text, re.I
            ):
                out.dropped.append(f"party_size:children_only:{arg.evidence}")
                continue
        if (
            key == "youngest"
            and arg.value == "none"
            and re.search(r"家族|\bfamily\b", user_text, re.I)
            and not re.search(r"大人のみ|大人だけ|adults? only", user_text, re.I)
        ):
            out.dropped.append("youngest:family_unknown")
            continue
        cond = getattr(out.state.conditions, key)
        if (
            key in SAFETY_BOOLS
            and cond.value is True
            and arg.value is False
            and cond.status == "confirmed"
            and mentions.get(key, (None,))[0] is not False
        ):
            # 利用者が確かめた安全条件は、発話に明示の否定が無ければ下げない
            out.dropped.append(f"{key}:lower_without_negation")
            continue
        if cond.value == arg.value and cond.status == "confirmed":
            continue
        act(key, arg.value)
        if key == "youngest" and arg.value != "none" and not grade_specific(arg.evidence):
            # 「子ども」だけでは年齢の区分が決まらない。値は使うが推定（前提の1行で(仮)）にする
            out.state.conditions.youngest.status = "inferred"

    # 安全に関わる条件は LLM が引数を埋めなくてもコードが拾う（LLM の値のあとに当てる）
    for key, (value, ev) in mentions.items():
        cond = getattr(out.state.conditions, key)
        if cond.value == value and cond.status == "confirmed":
            continue
        if key == "youngest" and cond.value == "preschool":
            cond.status = "confirmed"
            continue
        logger.debug("plan_day: 発話の語から %s=%s（%s）", key, value, ev)
        act(key, value)


def _without_friend_counts(text: str) -> str:
    """友人の人数（「友達4人」）は話し手を足した N+1 人で数える（friends_count）ので、ここでは総人数に数えない。"""
    return re.sub(
        r"(?:友人|友達|友だち|ともだち|仲間|同僚)(?:たち)?\s*(?:\d+|[一二三四五六七八九十])\s*(?:人|名|にん)", "", text
    )


def party_size_from_text(ctx: ApplyContext) -> None:
    """聞き取りの途中は、人数の言い方（夫婦・一人・N of us）から人数を読む。"""
    state, user_text = ctx.state, ctx.user_text
    act = ctx.act
    if party_restated(user_text):
        # 言い直しのあとの人数が決められるときだけ採る。決められない（「大人2人子ども2人、いや大人3人」）ときは変えずに聞き直す
        fixed = restated_party(user_text)
        if fixed and 1 <= fixed[0] <= 50:
            act("party_size", fixed[0])
            if fixed[1] is not None:
                ctx.out.state.child_count = fixed[1]
        elif party_talk(user_text):
            ctx.out.hints.append(tr("answer.party_restated", ctx.lang))
        return
    if intake_active(state):
        count = re.search(
            r"(?:大人)?(\d+)人|大人(\d+)(?![\d歳才年人名])|\b(\d+) (?:adults?|people)\b",
            _without_friend_counts(CHILD_COUNT_JA.sub("", unicodedata.normalize("NFKC", user_text))),
            re.I,
        )
        # 「男3人女2人」は5人
        split = re.search(
            r"男(\d+)人[、,]?女(\d+)人|女(\d+)人[、,]?男(\d+)人", unicodedata.normalize("NFKC", user_text)
        )
        if split:
            count = None
            total = sum(int(x) for x in split.groups() if x)
            if 1 <= total <= 50:
                act("party_size", total)
                act("youngest", "none")
        if count:
            size = int(count.group(1) or count.group(2) or count.group(3))
            if 1 <= size <= 50:
                act("party_size", size)
                if (
                    not re.search(r"家族|\bfamily\b", user_text, re.I)
                    and not CHILD_JA.search(user_text)
                    and not re.search(r"\b(?:kids?|children|son|daughter)\b", user_text, re.I)
                ):
                    act("youngest", "none")

    if intake_active(state):
        party_text = CHILD_COUNT_JA.sub("", unicodedata.normalize("NFKC", user_text)).casefold()
        size = None
        if re.search(
            r"妻と二人|夫と二人|ふたり|二人|\b(?:my wife and i|my husband and i|me and my (?:wife|husband)|a couple)\b",
            party_text,
        ) or (
            "夫婦" in party_text
            and not re.search(r"娘|息子|孫|子ども|子供|こども|小学生|中学生|高校生|幼児|園児|赤ちゃん", party_text)
        ):
            size = 2
        if re.fullmatch(
            r"(?:やっぱり|今日は|実は)?(?:一人|ひとり)(?:で|です|で行きます)?[。.!]*|(?:actually[, ]*)?(?:just me|alone|solo|by myself)[.!]*",
            party_text,
        ):
            size = 1
        elif re.search(
            r"(?:^|[、,。\s])(?:一人|ひとり|独り)(?:で|です|だけ)?(?=$|[、,。.!！\s]|車|くるま|クルマ|電車|レンタカー)",
            party_text,
        ) and not COMPANIONS.search(party_text):
            # 「一人、車」「ひとり 車で」
            size = 1
        else:
            of_us = re.search(r"\b(?:the\s+)?(\d+|one|two|three|four|five|six) of us\b", party_text)
            if of_us:
                word = of_us[1]
                size = int(word) if word.isdigit() else ("one", "two", "three", "four", "five", "six").index(word) + 1
        count = re.search(r"(?:家族)([1-9]\d*)人|\bfamily of (one|two|three|four|five|six|\d+)\b", party_text)
        if count:
            word = count[1] or count[2]
            size = int(word) if word.isdigit() else ("one", "two", "three", "four", "five", "six").index(word) + 1
        if size and size <= 50:
            act("party_size", size)
            if not re.search(r"家族|子ども|子供|\b(?:family|children|kids?|youngest)\b", party_text):
                act("youngest", "none")


def has_car_from_text(ctx: ApplyContext) -> None:
    """車の有無の語を拾って has_car に当てる。"""
    out, user_text = ctx.out, ctx.user_text
    act = ctx.act
    car = car_mention(user_text)
    if car is not None and not (
        out.state.conditions.has_car.value == car[0] and out.state.conditions.has_car.status == "confirmed"
    ):
        logger.debug("plan_day: 発話の語から has_car=%s（%s）", car[0], car[1])
        act("has_car", car[0])


_CHILD_FOR = re.compile(
    r"(?:子ども|子供|こども|キッズ)(?:たち)?(?:向け|むけ)|\b(?:kids?|child(?:ren)?)[- ]friendly\b", re.I
)
_CHILD_WORD_EN = re.compile(r"\b(?:kids?|children|child|son|daughter)\b", re.I)


def only_for_children(text: str) -> bool:
    """子どもの語が「子ども向け」「kid friendly」の形でしか出ていない（同行者ではなく行程への頼み）。"""
    rest = _CHILD_FOR.sub(" ", nfkc(text))
    return bool(_CHILD_FOR.search(nfkc(text))) and not CHILD_JA.search(rest) and not _CHILD_WORD_EN.search(rest)


def _guess_child_group(user_text: str, t_ja: str) -> str | None:
    """子どもの語から、年齢の区分を推定する（否定・言い直しは推定しない）。"""
    child = re.search(r"\b(?:kids?|children|child|son|daughter)\b(?![-']|\s+friendly)", user_text, re.I)
    child_guess: str | None = None
    if (
        child
        and not NEG_BEFORE_EN.search(" ".join(user_text[: child.start()].lower().split()[-5:]))
        and not NEG_AFTER_EN.search(" ".join(user_text[child.end() :].lower().split()[:5]))
    ):
        child_guess = "elementary_low"
    # 日本語の子どもの語。LLM が年齢を渡さなくても「大人のみ」にしないよう、語から区分を推定する
    # 否定（「子ども抜きで」「子どもは留守番」「大人だけ」）は推定しない（小学生→小1〜3、中学生→中学生以上、幼児→未就学）
    m_ja = CHILD_JA.search(t_ja)
    if (
        m_ja
        and child_guess is None
        and not CHILD_NEG_JA.search(t_ja[m_ja.end() : m_ja.end() + 8])
        and not only_for_children(user_text)
        and not CHILD_NEG_JA.search(t_ja[max(0, m_ja.start() - 6) : m_ja.start()])
    ):
        word = m_ja.group(0)
        child_guess = (
            "junior_high_plus"
            if "中学" in word or "高校" in word
            else "preschool"
            if re.search(r"幼|園|赤ちゃん|乳児|未就学", word)
            else "elementary_low"
        )
    if party_restated(user_text):
        # 言い直しの発話の「子ども」から学年を推測しない
        child_guess = None
    return child_guess


def _stated_age_groups(user_text: str, t_ja: str) -> list[str]:
    """年齢・学年の明示（日本語・英語）を、年齢の区分の並びにする。"""
    ages = []
    for age in re.finditer(
        r"(?<!\d)(\d{1,2})(?:歳|才|さい)|(?:中学(?:校)?|高校|高等学校)(?:[1-3一二三]年生|生)|(?:小学校|小学|小)?([1-6一二三四五六])年生|小([1-6一二三四五六])|年[少中長]",
        t_ja,
    ):
        if CHILD_NEG_JA.search(t_ja[age.end() : age.end() + 8]):
            continue
        if age[1]:
            n = int(age[1])
            value = (
                "preschool"
                if n < 6
                else "elementary_low"
                if n < 9
                else "elementary_high"
                if n < 12
                else "junior_high_plus"
                if n < 18
                else None
            )
        elif age[0].startswith(("中学", "高校", "高等学校")):
            value = "junior_high_plus"
        elif age[2] or age[3]:
            grade = age[2] or age[3]
            n = int(grade) if grade.isdigit() else "一二三四五六".index(grade) + 1
            value = "elementary_low" if n <= 3 else "elementary_high"
        else:
            value = "preschool"
        if value:
            ages.append(value)
    for age in re.finditer(
        r"\b(\d{1,2})[ -](?:years? old|year-old)|\b(?:age[ds]?\s+)(\d{1,2})|\b(first|second|third|fourth|fifth|sixth|[1-6](?:st|nd|rd|th)) grade\b",
        user_text,
        re.I,
    ):
        if age[3]:
            ages.append(
                "elementary_low"
                if age[3].lower() in ("first", "second", "third", "1st", "2nd", "3rd")
                else "elementary_high"
            )
        else:
            n = int(age[1] or age[2])
            if n < 18:
                ages.append(
                    "preschool"
                    if n < 6
                    else "elementary_low"
                    if n < 9
                    else "elementary_high"
                    if n < 12
                    else "junior_high_plus"
                )
    en_ages = re.search(r"\b(?:kids?|children)(?: are| aged| ages)?\s+(\d{1,2})\s+and\s+(\d{1,2})\b", user_text, re.I)
    if en_ages:
        for n in map(int, en_ages.groups()):
            if n < 18:
                ages.append(
                    "preschool"
                    if n < 6
                    else "elementary_low"
                    if n < 9
                    else "elementary_high"
                    if n < 12
                    else "junior_high_plus"
                )
    return ages


def children_from_text(ctx: ApplyContext) -> None:
    """子どもの語・年齢・学年・人数を読み、youngest と child_count に当てる。"""
    args, out, state, user_text = ctx.args, ctx.out, ctx.state, ctx.user_text
    act = ctx.act
    t_ja = re.sub(r"\s+", "", nfkc(user_text))
    child_guess = _guess_child_group(user_text, t_ja)
    # 年齢・学年の明示は LLM の引数がなくても確定する
    ages = _stated_age_groups(user_text, t_ja)
    if ages and intake_active(state):
        child_guess = min(ages, key=("preschool", "elementary_low", "elementary_high", "junior_high_plus").index)
        act("youngest", child_guess)
    if child_guess is not None:
        if out.state.conditions.youngest.value == "none" and (args.youngest is None or args.youngest.value == "none"):
            act("youngest", child_guess)
            out.state.conditions.youngest.status = "inferred"
        if "party_children" not in out.state.asked:
            out.state.asked.append("party_children")
        count = CHILD_COUNT_JA.search(unicodedata.normalize("NFKC", user_text)) or re.search(
            r"\b(one|two|three|four|\d+) (?:kids?|children)\b", user_text, re.I
        )
        if count:
            word = count[1].lower()
            if word in ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十"):
                n = "一二三四五六七八九十".index(word) + 1
            elif word.isdigit():
                n = int(word)
            elif word in ("one", "two", "three", "four"):
                n = ("one", "two", "three", "four").index(word) + 1
            else:
                # 読めない人数は補わない
                n = 51
            if n <= 50:
                out.state.child_count = n


def party_details_from_text(ctx: ApplyContext) -> None:
    """聞き取りの途中は、大人と子どもの人数・友達の人数・高齢の同行者を読む。"""
    out, state, user_text = ctx.out, ctx.state, ctx.user_text
    act = ctx.act
    if intake_active(state):
        # 続柄の語と人数の足し算（「娘2人と夫婦」「my wife and two kids」）。決められないときは None
        roster = roster_total(user_text)
        if roster and 1 <= roster[0] <= 50:
            act("party_size", roster[0])
            out.state.child_count = roster[1]
        # 足し算で決めたあとに友達の人数で上書きしない
        friends = None if roster else friends_count(user_text)
        if friends:
            # 友人N人と話し手
            act("party_size", friends + 1)
            if not re.search(r"家族|子ども|子供|\b(?:family|children|kids?)\b", user_text, re.I):
                act("youngest", "none")
        senior = re.search(
            r"(?:父|母|祖父|祖母)(?:が|は)?\s*(7[5-9]|[89]\d)|\b(?:father|mother|dad|mom)(?: is| aged)?\s+(7[5-9]|[89]\d)\b",
            user_text,
            re.I,
        )
        if senior:
            act("has_75plus", True)
