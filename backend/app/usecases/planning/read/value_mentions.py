"""発話から「何を大切にしたいか」（価値）の語を読む。聞き返し・状態への反映は run/pending_answers.py。
"""
from __future__ import annotations

import re
import unicodedata

from app.catalog.activity_store import PlanningData, get_planning_data
from app.schemas.plan import ValueId
from app.usecases.planning.read.preference_mentions import mask_place_names
from app.usecases.planning.read.request_kind import is_question
from app.usecases.text import nfkc

# Lexical families: Japanese stems cover inflections; English alternatives keep word boundaries.
# Bare seeing/walking and biographical "一人暮らし" are deliberately not value cues.
_VALUE_BROAD_CUES = {
    "view": r"景色|風景|眺[めむ]|ながめ|見渡|絶景|夕日|夕陽|朝日|朝焼け|夕焼け|紅葉|花(?!火大会)|星空|海を見|きれいな|綺麗な|美し|写真|五感|自然を感じ|\b(?:scenery|scenic|views?|vistas?|sunsets?|sunrises?|beautiful|photograph\w*|photos?|pictures?|soak in)\b(?!\s+hotel\b)",
    "learn": r"知[るりろ]|学[ぶびべばん]|まな[ぶびべばん]|解説|ガイドの話|仕組み|成り立ち|由来|歴史|なぜ|なるほど|\b(?:learn\w*|discover\w*|histor\w*|stories behind|explain\w*|guides?|understand\w*|how .{0,30}formed)\b",
    "move": r"登[るりろ]|のぼ[るりろ]|登山|山登り|ハイキング|トレッキング|カヌー|サイクリング|自転車|汗|達成感|(?:体|からだ)を動か|運動|アクティブ|思いっきり|しっかり歩|歩きごたえ|やり[き切]|\b(?:hik(?:e|es|ing)|active|climb\w*|paddl\w*|cycl\w*|bik\w*|exercise\w*|adventur\w*|work ?out|challenge\w*|sweat)\b",
    "rest": r"^気分転換(?:したい)?$|まったり|ゆったり|のんびり|くつろ|寛[ぐぎげ]|癒|ほっと|疲れを[と取]|予定を詰めず|ひと息|ひといき|ひと(?:休|やす)み|ぼ[ーお]+っと|ぼんやり|ゆっくり(?!歩)|静か|リラックス|\b(?:peaceful|quiet|rest(?:ing|ful)?|relax\w*|laid[- ]back|slow pace|chill\w*|take it easy|unwind\w*|slow down)\b",
    "local": r"地元(?!の(?:友|家族|親戚))|郷土|文化|(?<!一人)暮らし|伝統|祭[り典]?|信仰|神社(?!の(?:由来|歴史))|人と[ふ触]れあ|方言|土地の|\b(?:locals?|shrines?|cultur\w*|tradition\w*|way of life|community|people used to live)\b",
    "unique": r"ここだけ|ここでしか|ここならでは|(?:ほか|他)では(?:味わえ|でき)ない|この(?:時期|季節)(?:にしか|だけ)|今だけ|限定|珍し|特別な|\b(?:unique|one[- ]of[- ]a[- ]kind|only here|rare|special|unusual|(?:can't|cannot|can not) do anywhere else)\b",
}


# Strong cues describe how to spend the day; subjects/activities require the values question.
_VALUE_STRONG_CUES = {
    "view": r"景色を(?:見[たにる]|眺め|ながめ|楽し)|風景を(?:見[たにる]|眺め|楽し)|眺[めむ]|ながめ|見渡|絶景|五感|自然を感じ|\b(?:scenery|views?|vistas?|soak in)\b(?!\s+hotel\b)",
    "learn": r"知りたい|学[ぶびべばん]|まな[ぶびべばん]|解説を聞|ガイドの話を聞|仕組み|成り立ちを知|由来を知|なるほど|\b(?:learn\w*|discover\w*|stories behind|understand\w*|how .{0,30}formed)\b",
    "move": r"運動したい|思い切り|汗をか|達成感|(?:体|からだ)を動か|アクティブ|思いっきり|歩きごたえ|やり[き切]|\b(?:get active|active day|challenge\w*|work ?out|work up a sweat|get(?:ting)? moving|keep moving|stay active|move (?:around|my body))\b",
    "rest": r"^気分転換(?:したい)?$|まったり|ゆったり|のんびり|くつろ|寛[ぐぎげ]|癒|ほっと|疲れを[と取]|予定を詰めず|ひと息|ひといき|ひと(?:休|やす)み|ぼ[ーお]+っと|ぼんやり|ゆっくり(?!歩)|静かに(?:過ご|自然を感じ)|リラックス|\b(?:peaceful day|quieter day|rest(?:ing|ful)?|relax\w*|laid[- ]back|slow pace|chill\w*|take it easy|unwind\w*|slow down)\b",
    "local": r"地元の(?:暮らし|人|食|味|文化|生活|行事|お?祭)|地元ならでは|郷土|暮らしに[ふ触]れ|土地の|信仰に[ふ触]れ|人と[ふ触]れあ|\b(?:local (?:life|culture|way of life)|meet locals|way of life|people used to live)\b",
    "unique": r"ここだけ|ここでしか|ここならでは|(?:ほか|他)では.{0,12}ない|この(?:時期|季節)(?:にしか|だけ)|珍しい体験|\b(?:unique to|one[- ]of[- ]a[- ]kind|only here|(?:can|could) only (?:do|see|find|experience|have) (?:\w+ ){0,2}here|(?:can't|cannot|can not) do anywhere else|once[- ]in[- ]a[- ]lifetime)\b",
}


_VALUE_STRAIN = re.compile(r"疲れ[るた]|きつ[いく]|しんど|\b(?:strenuous|tiring|exhausting)\b", re.I)


_VALUE_NEG_AFTER = re.compile(
    r"^(?:(?:を|が|は|も|する|の|こと|したり|し|た|み|び|き|り|す|く|め|る|たい|たく|するの|したい|はしたく|はし|はする|はするの)|\s){0,8}"
    r"(?:ない|な[いく]|ません|苦手|避けたい|嫌|いや|したくない|たくない|いらない|要らない|結構です|興味[がは]ない|ちょっと)")


_VALUE_NEG_BEFORE_EN = re.compile(
    r"\b(?:not interested in|nothing too|not too|nothing|not|no|don't|do not|never|avoid|hate|dislike)\s+(?:(?:\w+|to)\s+){0,4}$")


_VALUE_FACT_QUESTION = re.compile(
    r"とは|意味|何ですか|どんな意味|\bwhat (?:does|is|are)\b|\bdefine\b", re.I)


OMAKASE_VALUES = re.compile(r"おまかせ|お任せ|任せ|なんでも|何でも|surprise me|up to you|leave it to you", re.I)


def mask_value_names(text: str, data: PlanningData | None = None) -> str:
    text = mask_place_names(nfkc(text).lower())
    data = data or get_planning_data()
    names = {a.title for a in data.activities.values()} | {s.name for s in data.sites.values()}
    names.update(a.name("en") for a in data.activities.values())
    names.update(s.display_name("en") for s in data.sites.values())
    names.update(alias for a in data.activities.values() for alias in (a.raw.get("aliases") or []))
    for name in sorted(names, key=lambda n: (-len(n), n)):
        term = unicodedata.normalize("NFKC", name).lower()
        if len(term) >= 2:
            text = text.replace(term, " " * len(term))
    return text


def value_mentions(text: str, lang: str = "ja", broad: bool = False) -> tuple[list[ValueId], list[ValueId]]:
    """Extract explicit values; broad topics are valid only as values-question answers."""
    text = mask_value_names(text).replace("’", "'")
    # Pace wishes are already observed together with effort (計画31).
    text = re.sub(r"しっかり歩(?:きたい|きたくない)?|体を動かしたい|ゆっくり歩きたい", "", text)
    cues = ({v: f"(?:{cue})|(?:{_VALUE_BROAD_CUES[v]})"
             for v, cue in _VALUE_STRONG_CUES.items()} if broad else _VALUE_STRONG_CUES)
    likes, dislikes = [], []
    # Scope negation to a clause, so "don't relax, learn instead" stays positive for learn.
    for clause in re.split(r"[。.!、,;\n]|\bbut\b|けど|ですが", text):
        if (_VALUE_FACT_QUESTION.search(clause) or is_question(clause)
                or re.search(r"一人暮らし|ひとり暮らし", clause)) and not re.search(r"知りたい", clause):
            continue
        # A bare compound describes a subject rather than a travel preference.
        if re.fullmatch(r"\s*solo climb(?:er|ing)?\s*", clause):
            continue
        hits = sorted((m.start(), v, m) for v, cue in cues.items()
                      for m in re.finditer(cue, clause, re.I))
        for _, value, match in hits:
            before, after = clause[:match.start()], clause[match.end():]
            neg = (_VALUE_NEG_AFTER.search(after) or _VALUE_NEG_BEFORE_EN.search(before)
                   or re.search(r"^.{0,18}(?:興味[がは]ない|いらない|要らない|結構です|したくない|たくない)", after)
                   or re.search(r"^\s*(?:is |are )?(?:not for me|doesn't interest me|isn't for me)", after))
            # Walking aversion is clear; walking difficulty alone is an effort constraint.
            dest = dislikes if neg else likes
            if value not in dest:
                dest.append(value)
        for strain in _VALUE_STRAIN.finditer(clause):
            if (_VALUE_NEG_BEFORE_EN.search(clause[:strain.start()])
                    or re.search(r"^(?:の|こと|は|が|のは|のが|は |が )*(?:ちょっと|嫌|いや|苦手|避けたい|無理)", clause[strain.end():])):
                if "move" not in dislikes:
                    dislikes.append("move")
        if re.search(r"歩(?:く|き)(?:の)?(?:は|が)?(?:嫌|いや|苦手|避けたい|たくない)", clause):
            if "move" not in dislikes:
                dislikes.append("move")
    return [v for v in likes if v not in dislikes], dislikes
