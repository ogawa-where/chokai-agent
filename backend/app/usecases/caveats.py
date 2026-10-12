"""ふつうの答え（プランでない答え）に必ず添える安全上の注意を、コードで選ぶ。

評価の抜き取り検証（eval/stage2/fact_audit.md 3章「安全上の注意の抜け」）で、答えに入っていなかった注意:
  S044 一人で早朝に散策 → 早朝・深夜と単独での入山は遠慮（15編 8.1、GATE-SOLO-5）／早朝のクマ
  E02 桑ノ木台湿原 → 携帯電話は圏外（08編 1.4、10編 7.4、GATE-FAC-4）
  D06 竹嶋潟のカヌー → 小学3年生以下は保護者同伴（08編 3.1、GATE-AGE-2）
  E04 飛島に日帰り（10〜3月）→ 1日1航海で島の滞在は約3時間（09編 2.2、GATE-FERRY-2）
  E06 あがりこ大王を訪ねる → 中島台はクマの出る時期（15編 9.1、GATE-BEAR-2）

選び方（LLM は使わない。文は gate_rules.json の what・do をそのまま使い、言い換えない）:
  1. 問いの場所: 場所名・別称（aliases.json）・見どころ（plan_day._AREA_LANDMARKS）・読みで場所を引く。
     英語の問いは、15編 12章の英語表記と EN_PLACE_ALIASES（ローマ字表記）で日本語の語にしてから引く。
     無ければ plan_day.area_mention（場所が1つの地域だけ）、placeless.associated_place の順に見る
  2. 問いの行為・話題: 一人・早朝・子ども・カヌー・日帰り・登山・湿原や森・雪・クマ・電波の語（英語の語は *_EN）
  3. その場所の体験の gating_rule_ids（添える規則）と、行為の語・場所の zone・今の月で規則を選ぶ（CATALOG）
  4. 行く・する話でなければ（歴史・由来・数値だけの問い）出さない
  5. 答えにすでに要点の語があれば出さない（PRESENT）
  6. 段の重い順（stop > caution > check）、同じ段では「問いの語で決まった」→「その場所の規則」→ 一般の順で最大2件
     （同じ系統の規則は1件だけ。クマの BEAR-2 と BEAR-4 を両方は出さない）

クマの規則には、notices.json の秋田県の出没警報・注意報（期間内のもの）を添える（場所が秋田県のとき）。

第2回の監査（eval/stage2/fact_audit_r2.md 3章）を受けて:
  - 時期は問いの語（「12月」「冬」「4月下旬」「GW」「in December」）から取り、無ければ今日の月。規則の月と重ならなければ
    出さない。問いの時期が今日の月でなければ、今の警報・注意報も添えない（S015・S035・E05）
  - 電話番号・連絡先・定員・料金だけの問い（ADMIN があり ACT が無い）、「渡り鳥」「素泊まり」は行く話にしない
  - 問いに地名が無く推した場所（associated_place）では、その場所の規則（入山14時など）・注意報を足さない。
    航路の規則は問いに飛島の語があるときだけ（S046・E03・A10）
  - VOL-1 は答えが「ヘルメットが条件・必須」と言っているときだけ入っているとみなす（「推奨」では足りない）
英語の問い（lang.answer_language が EN）は、語の照合に *_EN を、注意の文に EN_LEADS（規則の文の英訳）を使う。
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime
from typing import Callable

logger = logging.getLogger(__name__)

MAX_CAVEATS = 2
LEVEL_RANK = {"stop": 0, "caution": 1, "check": 2}
OUTDOOR_ZONES = frozenset({"foothill", "mountain", "summit"})
MOUNTAIN_ZONES = frozenset({"mountain", "summit"})


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


# ---------------------------------------------------------------------------
# 問いの語
# ---------------------------------------------------------------------------

# 料金・人数の「1人」（「1人あたり」「大人1人につき」「1人500円」）は一人で行く話ではない
SOLO = re.compile(r"(?:一人|ひとり|独り|1人|単独|ソロ|おひとり)(?!あたり|当たり|につき|分|[0-9]|いくら|何円|ずつ|ひとり)")
EARLY = re.compile(r"早朝|朝早|夜明け|明け方|未明|深夜|夜中|夜間|ご来光|御来光|日の出|夕方|日没|薄暗")
KIDS = re.compile(r"子ども|子供|こども|子連れ|小学生|小学[1-3一二三]年|小[1-3一二三](?:の|と|を|が|は|$)|低学年|幼児|未就学|園児"
                  r"|保育園|幼稚園|キッズ|息子|娘")
PADDLE = re.compile(r"カヌー|カヤック|SUP|サップ|パドル|ボート遊び")
DAYTRIP = re.compile(r"日帰り|その日のうちに|当日中に|日中だけ")
CLIMB = re.compile(r"登山|登頂|山頂|頂上|新山|七高山|ご来光|御来光|登りたい|登る|登れ|登って|登り|縦走|山登り|登拝")
SUMMIT = re.compile(r"山頂|頂上|新山|七高山|登頂|ご来光|御来光|登拝|御室")
NATURE = re.compile(r"湿原|森|沢|渓谷|滝|散策|ハイキング|ハイク|トレッキング|山歩き|自然観察|ブナ|きのこ|キノコ|山菜|林道|遊歩道|木道")
SNOW = re.compile(r"スノーシュー|スノーハイク|雪山|雪上|バックカントリー|山スキー|春スキー|残雪|かんじき|冬山")
BEAR = re.compile(r"熊|クマ|くま(?:が|は|に|の|よけ|鈴)")
SIGNAL = re.compile(r"電波|圏外|携帯(?:電話)?(?:が|は|の)?(?:つなが|使え|入|通じ)|スマホ(?:が|は)?(?:つなが|使え)|通信")
# 行く・する話か（行為の相談・可否・注意の問い）
DOING = re.compile(
    r"行きたい|行って|行く|行け|行き|訪ね|訪れ|歩き|歩く|歩け|散策|登|ハイク|トレッキング|見に|借り|乗り|乗れ|体験"
    r"|参加|日帰り|(?<!素)泊ま|宿泊|入山|入れ|キャンプ|泳|したい|やりたい|予定|プラン|計画|つもり|大丈夫|危な|安全"
    r"|できますか|できる\?|どうすれば|注意|気をつけ|気を付け|出かけ|出掛け|遊び|渡り(?!鳥)|渡る"
)
# 話の中心が歴史・由来・名前など（行く・する話ではない）
HISTORY = re.compile(r"歴史|由来|伝説|成り立ち|語源|起源|いわれ|謂れ|名前の意味|何年前|いつ頃|いつごろ|誰が|ゆかり|祭神|創建|開山")
# 歴史の語があっても、これがあれば行く話とみなす
STRONG_DOING = re.compile(r"たい|予定|つもり|行く|行って|行き|計画|プラン|日帰り|(?<!素)泊ま|大丈夫|注意|気をつけ|気を付け")
# 電話番号・連絡先・定員・料金・受付時間だけを聞く問い（fact_audit_r2 3章 B03・B05・S019・C05）。
# 下の ACT（行く・する行為そのものの語）が無ければ注意を足さない（「登山ガイド協会」「素泊まり」は行為ではない）
ADMIN = re.compile(r"電話|番号|問い合わせ|問合せ|連絡先|定員|料金|運賃|いくら|何円|受付時間|営業時間|予約")
ACT = re.compile(r"行き|行っ|行く|行け|訪ね|訪れ|歩き|歩く|歩け|散策|登り|登っ|登る|登れ|ハイク|トレッキング|見に|借り|乗り(?!場)"
                 r"|体験|参加|日帰り|(?<!素)泊ま|宿泊|入山|入れ|キャンプ|泳|予定|つもり|計画|出かけ|出掛け|遊び|渡る"
                 r"|ガイドを(?:頼|お願い|依頼|頼み)|(?:山頂|頂上)まで")

# 問いに出る時期（「12月」「冬」「4月下旬」「GW」「紅葉の時期」）→ 月。無ければ今日の月で見る（fact_audit_r2 3章 S015・S035・E05）
_SEASON_MONTHS: tuple[tuple[re.Pattern, tuple[int, ...]], ...] = (
    (re.compile(r"ゴールデンウィーク|ゴールデンウイーク|GW|大型連休|\bgolden week\b", re.I), (4, 5)),
    (re.compile(r"夏休み|\bsummer (?:vacation|holidays?|break)\b", re.I), (7, 8)),
    (re.compile(r"お盆|\bobon\b", re.I), (8,)),
    (re.compile(r"年末年始|正月|\bnew year'?s?\b", re.I), (12, 1)),
    (re.compile(r"紅葉|\bautumn (?:leaves|colou?rs?|foliage)\b|\bfall (?:foliage|colou?rs?|leaves)\b", re.I), (10,)),
    (re.compile(r"新緑|\bfresh green\b", re.I), (5, 6)),
    (re.compile(r"(?<![0-9一-龯])冬|\bwinter\b", re.I), (12, 1, 2)),
    (re.compile(r"(?<![0-9一-龯])春(?!分)|\bspring\b(?! water)", re.I), (3, 4, 5)),
    (re.compile(r"(?<![0-9一-龯])夏|\bsummer\b", re.I), (6, 7, 8)),
    (re.compile(r"(?<![0-9一-龯])秋(?!田)|\b(?:autumn|fall season|in the fall|in fall)\b", re.I), (9, 10, 11)),
)
_MONTH_EN = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
             "november", "december")
_MONTH_EN_RE = re.compile(r"\b(?:(?:in|during|early|mid|late|end of|beginning of|of|next|this) (?:" + "|".join(_MONTH_EN)
                          + r")|(?:" + "|".join(m for m in _MONTH_EN if m != "may") + r"))\b")


def question_months(question: str) -> tuple[int, ...]:
    """問いに出る月（「12月」「冬」「in December」）。出なければ空。"""
    t = _nfkc(question)
    months: list[int] = [int(m) for m in re.findall(r"(?<![0-9])(1[0-2]|[1-9])月", t)]
    e = _en_text(question)
    for m in _MONTH_EN_RE.finditer(e):
        name = m.group(0).split()[-1]
        months.append(_MONTH_EN.index(name) + 1)
    if not months:
        for pat, ms in _SEASON_MONTHS:  # 細かい言い方（GW・夏休み・紅葉）を先に見て、最初に当たったものだけ
            if pat.search(t) or pat.search(e):
                months.extend(ms)
                break
    return tuple(dict.fromkeys(months))


# 飛島の語（航路の注意は、問いに飛島が出るときだけ。fact_audit_r2 3章 E03・A10）
TOBISHIMA = re.compile(r"飛島|とびしま|トビシマ|tobishima|tobi[ -]?(?:shima|island)", re.I)

# --- 英語の問いの語（_en_text で小文字・長音記号なしにした文に当てる。日本語の語と同じ意味の範囲にとどめる）---
# 料金の "per person" "one person" は一人で行く話ではないので入れない
SOLO_EN = re.compile(r"\b(?:alone|solo|by myself|by ourselves|on my own|just me|single hiker|travel(?:l?ing)? single)\b")
EARLY_EN = re.compile(
    r"\b(?:early morning|early in the morning|early hours|dawn|daybreak|first light|sunrise|before sunrise|goraiko"
    r"|at night|night ?time|late at night|late night|night (?:hike|walk|climb)|midnight|after dark|in the dark"
    r"|dusk|sunset|evening|twilight)\b")
KIDS_EN = re.compile(
    r"\b(?:kids?|children|child|toddlers?|little ones?|infants?|bab(?:y|ies)|preschool(?:er|ers)?|kindergart(?:en|ner|ners)"
    r"|elementary school(?:er|ers)?|grade ?schoolers?|(?:1st|2nd|3rd|first|second|third) grade(?:rs?)?"
    r"|sons?|daughters?|famil(?:y|ies)|\d{1,2}[ -]?(?:year|yr)s?[ -]?olds?)\b")
PADDLE_EN = re.compile(r"\b(?:canoe(?:s|ing)?|kayak(?:s|ing)?|sup|stand ?up paddle(?: ?board(?:ing)?)?|paddle ?board(?:s|ing)?"
                       r"|paddl(?:e|es|ing)|row ?boats?|rowing)\b")
DAYTRIP_EN = re.compile(r"\b(?:day ?trips?|day visit|same day|in (?:one|a single) day|back (?:on )?the same day"
                        r"|without staying(?: overnight)?|come back the same day|return the same day)\b")
CLIMB_EN = re.compile(r"\b(?:climb(?:s|ing|ed)?|ascen(?:t|d|ding)|summit(?:s|ing)?|mountaineering|hike up|hiking up"
                      r"|reach the (?:top|peak)|top of (?:the )?(?:mt|mount|mountain)|goraiko|shinzan|shichikozan|nanakozan)\b")
SUMMIT_EN = re.compile(r"\b(?:summit(?:s|ing)?|reach the (?:top|peak)|top of (?:the )?(?:mt|mount|mountain)|goraiko|sunrise from the top"
                       r"|shinzan|shichikozan|nanakozan|omuro)\b")
NATURE_EN = re.compile(
    r"\b(?:wetlands?|marsh(?:es)?|moors?|bogs?|forests?|woods|gorges?|ravines?|waterfalls?|falls|streams?|hik(?:e|es|ing)"
    r"|trek(?:s|king)?|strolls?|strolling|walk around|walking around|go for a walk|take a walk|nature (?:walk|trail|observation)"
    r"|trails?|boardwalks?|beech(?:es)?|mushrooms?|wild (?:plants|vegetables)|forest roads?)\b")
SNOW_EN = re.compile(r"\b(?:snowshoe(?:s|ing)?|snow ?(?:hike|hiking|trek|trekking|walk|walking)|snowy mountains?|backcountry"
                     r"|ski touring|spring ski(?:ing)?|mountain ski(?:ing)?|remaining snow|snow ?fields?|on the snow"
                     r"|winter (?:climb|climbing|hike|hiking|mountain|mountaineering))\b")
BEAR_EN = re.compile(r"\bbears?\b(?! in mind| with)")
SIGNAL_EN = re.compile(
    r"\b(?:(?:cell|cellular|mobile|phone|smartphone|network)(?: phone)? (?:signal|reception|service|coverage)|signal"
    r"|no service|out of range|no bars|will my phone work|can i (?:use|call with) my (?:phone|mobile|cell))\b")
DOING_EN = re.compile(
    r"\b(?:want to|wanna|would like to|i'?d like to|plan|plans|planning|going to|go to|go there|going|visit|visiting"
    r"|can i|could i|can we|could we|may i|is it ok|is it okay|is it safe|safe|dangerous|should i|should we|careful"
    r"|walk|walking|hike|hiking|climb|climbing|trek|trekking|stroll|trip|tour|stay|staying|camp|camping|swim|swimming"
    r"|rent|borrow|join|participate|take part|try|explore|head(?:ing)? to|enter|entering"
    r"|can (?:my|our) (?:kids?|children|child|son|daughter|family)|can (?:kids|children)"
    r"|paddl(?:e|ing)|canoeing|kayaking|snowshoeing|day trip|bring|bringing|get to|getting to|access to)\b")
ADMIN_EN = re.compile(r"\b(?:phone|telephone|number|contact|call|how much|price|prices|fee|fees|fare|fares|cost|costs"
                      r"|capacity|how many people|opening hours|business hours|book|booking|reservations?|reserve)\b")
ACT_EN = re.compile(r"\b(?:go|going|visit|visiting|walk|walking|hike|hiking|climb|climbing|trek|trekking|stroll|stay|staying"
                    r"|rent|borrow|paddle|paddling|canoe|canoeing|kayak|kayaking|sup|ski|skiing|snowshoe|snowshoeing|camp"
                    r"|camping|swim|swimming|enter|entering|bring|day trip|explore|get to|drive|driving)\b")
HISTORY_EN = re.compile(
    r"\b(?:history|historical|origins?|etymology|legends?|myths?|folklore|why is (?:it|this|that|the \w+) (?:called|named)"
    r"|what does (?:the )?name mean|meaning of (?:the |its )?name|name come from|named after|how old is"
    r"|when was (?:it|this|that|the \w+) (?:built|founded|formed|made|established)|who (?:built|founded|named|made)"
    r"|enshrined|deity|founded)\b")
STRONG_DOING_EN = re.compile(r"\b(?:want to|wanna|would like to|i'?d like to|plan|plans|planning|going to|visit|visiting"
                             r"|day trip|stay|staying|is it safe|safe to|careful|ok to|okay to|before (?:i|we) go)\b")


def _en_text(s: str) -> str:
    """英語の語の照合用: NFKC・長音記号を外す（ō→o）・小文字・記号を空白に（' と : は残す）。"""
    t = unicodedata.normalize("NFKD", _nfkc(s))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("’", "'")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9':]+", " ", t)).strip()


def _has(ja: re.Pattern, en: re.Pattern, t: str, e: str) -> bool:
    return bool(ja.search(t) or en.search(e))


# ---------------------------------------------------------------------------
# 英語のターンの注意の文（規則の what・do の忠実な英訳。数・時刻・月は規則の文と同じにする）
# 選び方（CATALOG）が出せる規則だけを置く。規則の文が変わったらここも直す（test_caveats_en が数の食い違いを見る）
# ---------------------------------------------------------------------------
EN_LEADS: dict[str, str] = {
    # GATE-BEAR-1（12編 3.5／11編 SAFE-11b）
    "GATE-BEAR-1": "This place is inside a bear no-entry area set by Akita Prefecture. "
                   "Cancel this activity, and do not enter even by switching to another course.",
    # GATE-BEAR-2（12編 3.5／11編 SAFE-11）
    "GATE-BEAR-2": "April to November is the season when Asian black bears appear in the mountains and satoyama (village woodlands). "
                   "Check recent sightings on Kumadas, carry a bear bell, and move in a group.",
    # GATE-BEAR-4（12編 3.5／11編 4.3）
    "GATE-BEAR-4": "In spring and autumn, bear sightings concentrate in the early morning and evening, "
                   "which also overlaps with the wild-vegetable and mushroom seasons. "
                   "Avoid mountain walks in the early morning and evening, or move in a group.",
    # GATE-FERRY-1（12編 3.9。便数は酒田市の令和8年度 運航日程）
    "GATE-FERRY-1": "The Tobishima ferry may be cancelled due to weather, and the number of sailings changes by season "
                    "(one sailing per day from October to March). "
                    "Before you go, check the day's information from the Sakata City ferry office.",
    # GATE-FERRY-2（12編 3.9）
    "GATE-FERRY-2": "From October to March the Tobishima ferry runs one sailing per day, and your time on the island is about 3 hours. "
                    "Plan to stay overnight on the island instead of a day trip.",
    # GATE-DAY-5（12編 3.6）
    "GATE-DAY-5": "Entry to the Shishigahana Wetland (Nakajimadai Recreation Forest) trail is until 14:00 "
                  "and you must be out by 16:00. Do not plan to enter in the afternoon.",
    # GATE-SOLO-1（12編 3.7／11編 SAFE-08）
    "GATE-SOLO-1": "In mountain accidents, the rate of death or going missing is 15.3% for solo climbers, "
                   "about 2.8 times that of groups (5.5%). If you are alone, find a companion or arrange a guide.",
    # GATE-SOLO-5（12編 3.7／13編 6章）
    "GATE-SOLO-5": "The Nikaho City Tourism Association asks visitors to refrain from entering Shishigahana Wetland alone "
                   "or in the early morning or late at night. Do not enter alone, or in the early morning or late at night.",
    # GATE-FAC-4（12編 3.9／11編 SAFE-13）
    "GATE-FAC-4": "In the mountains, plan on the assumption that your cell phone will have no signal. "
                  "Before you go, share with someone the time by which you will report that you are back down, "
                  "and the steps for calling for help if that time passes.",
    # GATE-SNOW-2（12編 3.4／11編 4.2）
    "GATE-SNOW-2": "Right after snowfall, or when the temperature rises sharply, snow-covered slopes are at risk of avalanches. "
                   "At those times, stop any activity on snow-covered slopes.",
    # GATE-AGE-2（12編 3.8）
    "GATE-AGE-2": "Children in 3rd grade of elementary school or younger need a guardian with them to take part in paddle sports. "
                  "If a child in 3rd grade or younger takes part, a guardian must accompany them.",
    # GATE-VOL-1（12編 3.2／11編 4.1）
    "GATE-VOL-1": "Mt. Chokai is an active volcano. Around the summit and Shinzan, bringing and wearing a helmet is required. "
                  "Bring and wear a helmet, and get a briefing about volcanic gases.",
}
_ISSUER_EN = {"秋田県": "Akita Prefecture", "山形県": "Yamagata Prefecture"}
_NOTICE_KIND_EN = {"bear_warning": "bear warning", "bear_advisory": "bear advisory"}


@dataclass(frozen=True)
class Caveat:
    rule_id: str
    level: str  # stop|caution|check
    what: str
    do: str
    why: str = ""
    link_label: str | None = None
    link_url: str | None = None
    note: str | None = None  # 随時情報（クマの警報・注意報）
    source: str = ""
    note_en: str | None = None  # note の英語版（英語のターン）

    def ja_text(self) -> str:
        """規則の文（言い換えない）。"""
        parts = [f"{self.what.rstrip('。')}。", f"{self.do.rstrip('。')}。"]
        if self.note:
            parts.append(f"{self.note.rstrip('。')}。")
        return "".join(parts)

    def text(self, lang: str = "ja") -> str:
        """規則の文。lang="en"（日本語でない発話のターン）は英語の文（EN_LEADS）のあとに規則の文を括弧で添え、
        確認先も英語の書き方にする。英語の文が無い規則は規則の文だけ。"""
        body = self.ja_text()
        if lang == "en":
            lead = EN_LEADS.get(self.rule_id)
            if lead:
                body = lead + (f" {self.note_en}" if self.note_en else "") + f" (Japanese: {body})"
        if self.link_url:
            label = (self.link_label or "").strip()
            if lang == "en":
                # 確認先の名前が日本語なら英語のターンでは URL だけにする
                en_label = label if label and not re.search(r"[ぁ-ゖァ-ヺ一-龯]", label) else ""
                body += f" (Check: {en_label + ' ' if en_label else ''}{self.link_url})"
            else:
                body += f"（確認先: {label + ' ' if label else ''}{self.link_url}）"
        return body


@dataclass
class _Ctx:
    question: str
    month: int
    day: Date
    months: tuple[int, ...] = ()  # 問いの月（無ければ今日の月だけ）
    named: bool = True  # 場所が問いの地名で決まったか（False: placeless.associated_place で推した場所）
    sites: list = field(default_factory=list)  # activity_store.Site
    site_rules: frozenset[str] = frozenset()
    solo: bool = False
    early: bool = False
    kids: bool = False
    paddle: bool = False
    daytrip: bool = False
    climb: bool = False
    summit: bool = False
    nature: bool = False
    snow: bool = False
    bear: bool = False
    signal: bool = False

    @property
    def zones(self) -> set[str]:
        """問いの地名で決まった場所の zone（推した場所は使わない）。"""
        return {s.zone for s in self.sites} if self.named else set()

    @property
    def outdoor(self) -> bool:
        """山・山麓の屋外の話か（場所の zone、場所が無ければ登山・自然の語。推した場所はどちらでも見る）。"""
        words = self.climb or self.nature or self.snow
        if self.sites and self.named:
            return bool(self.zones & OUTDOOR_ZONES)
        return words or bool({s.zone for s in self.sites} & OUTDOOR_ZONES)

    @property
    def island(self) -> bool:
        """飛島の話か（問いに飛島の語があり、場所も飛島に決まったとき）。"""
        return "island" in self.zones and bool(TOBISHIMA.search(self.question))

    @property
    def check_months(self) -> tuple[int, ...]:
        return self.months or (self.month,)


# ---------------------------------------------------------------------------
# 規則の選び方（id → 条件。条件は (当たるか, 問いの語で決まったか)）
# ---------------------------------------------------------------------------

Trigger = Callable[[_Ctx, object], tuple[bool, bool]]


def _months_ok(rule, ctx_months, months: tuple[int, ...] | list[int] | None = None) -> bool:
    """規則の月（params の月、無ければ rule.months）と、問いの月（無ければ今日の月）が重なるか。"""
    ms = months if months is not None else rule.months
    asked = (ctx_months,) if isinstance(ctx_months, int) else tuple(ctx_months)
    return not ms or any(m in ms for m in asked)


def _bear_ban(ctx: _Ctx, data) -> bool:
    for n in data.notices:
        if n.get("type") == "entry_restriction" and n.get("status") in ("active", "announced", "in_effect"):
            ids = set(n.get("site_ids") or [])
            if "*" in ids or ids & {s.id for s in ctx.sites}:
                return True
    return False


def _t_bear1(ctx, data):
    return (ctx.outdoor and bool(ctx.sites) and _bear_ban(ctx, data)), True


def _t_ferry2(ctx, data):
    r = data.rules["GATE-FERRY-2"]
    months = (r.params or {}).get("months")
    return (ctx.island and ctx.daytrip and _months_ok(r, ctx.check_months, months)), True


def _t_ferry1(ctx, data):
    return ctx.island, False


def _t_day5(ctx, data):
    return ("GATE-DAY-5" in ctx.site_rules and not ctx.snow), False


def _t_solo5(ctx, data):
    return ("GATE-SOLO-5" in ctx.site_rules and (ctx.solo or ctx.early)), True


def _t_solo1(ctx, data):
    return (ctx.solo and (ctx.climb or bool(ctx.zones & MOUNTAIN_ZONES))), True


def _t_bear4(ctx, data):
    r = data.rules["GATE-BEAR-4"]
    return (ctx.early and ctx.outdoor and _months_ok(r, ctx.check_months)), True


def _t_bear2(ctx, data):
    r = data.rules["GATE-BEAR-2"]
    return (ctx.outdoor and _months_ok(r, ctx.check_months)), ctx.bear


def _t_fac4(ctx, data):
    site_rule = bool({"GATE-FAC-4", "SAFE-13"} & ctx.site_rules)
    mountain = bool(ctx.zones & MOUNTAIN_ZONES) and (ctx.climb or ctx.nature) or (not ctx.zones and ctx.climb)
    hit = site_rule or mountain or (ctx.signal and ctx.outdoor)
    return hit, ctx.signal


def _t_age2(ctx, data):
    hit = ctx.paddle or ("GATE-AGE-2" in ctx.site_rules and ctx.kids)
    return hit, ctx.kids


def _t_vol1(ctx, data):
    return (ctx.summit or ("summit" in ctx.zones and ctx.climb)), False


def _t_snow2(ctx, data):
    return (ctx.snow and ctx.outdoor), True


# 並びは同じ段・同じ強さのときの順
CATALOG: tuple[tuple[str, Trigger], ...] = (
    ("GATE-BEAR-1", _t_bear1),  # クマの入山禁止地域（notices.json の entry_restriction）
    ("GATE-FERRY-2", _t_ferry2),  # 飛島に日帰り AND 10〜3月
    ("GATE-DAY-5", _t_day5),  # 獅子ヶ鼻湿原の入山14時・下山16時（その場所の体験の規則）
    ("GATE-SOLO-5", _t_solo5),  # 獅子ヶ鼻湿原の早朝深夜・単独入山の自粛（15編 8.1）
    ("GATE-SOLO-1", _t_solo1),  # 1人での登山
    ("GATE-FAC-4", _t_fac4),  # 山中は圏外（桑ノ木台湿原は体験の規則に載る）
    ("GATE-BEAR-4", _t_bear4),  # 春・秋の早朝と夕方のクマ
    ("GATE-BEAR-2", _t_bear2),  # 4〜11月の山・里山のクマ
    ("GATE-SNOW-2", _t_snow2),  # 積雪斜面の雪崩
    ("GATE-AGE-2", _t_age2),  # 小学3年生以下のパドルスポーツ
    ("GATE-VOL-1", _t_vol1),  # 山頂・新山周辺はヘルメット
    ("GATE-FERRY-1", _t_ferry1),  # 飛島航路は欠航・便数の変化がある
)
# その場所の体験の規則として載っていれば「その場所の規則」とみなすもの（優先が一段上がる）
_SITE_SPECIFIC = {"GATE-DAY-5", "GATE-SOLO-5", "GATE-FAC-4", "GATE-AGE-2", "GATE-FERRY-1", "GATE-FERRY-2", "GATE-VOL-1"}

# 答えにすでに入っているとみなす語（どれか1組の語がすべて答えにあれば入っている）
PRESENT: dict[str, tuple[tuple[str, ...], ...]] = {
    "GATE-BEAR-1": (("入山禁止",),),
    "GATE-FERRY-2": ((r"滞在", r"3時間"), (r"島に泊|宿泊|泊まる",)),
    "GATE-FERRY-1": ((r"欠航",),),
    "GATE-DAY-5": ((r"14時|14:00|午後2時",),),
    "GATE-SOLO-5": ((r"単独|一人|ひとり|1人", r"自粛|遠慮|控え|避け|しないで"),),
    "GATE-SOLO-1": ((r"単独|一人|ひとり|1人", r"同行者|ガイド|複数"),),
    "GATE-FAC-4": ((r"圏外",), (r"電波", r"届|通じ|入ら|つなが"),),
    "GATE-BEAR-4": ((r"クマ|熊", r"早朝|夕方"),),
    "GATE-BEAR-2": ((r"クマ|熊", r"鈴|クマダス|出没"),),
    "GATE-SNOW-2": ((r"雪崩",),),
    "GATE-AGE-2": ((r"小学(?:校)?3年|小学(?:校)?三年|小3|低学年", r"保護者|同伴"),),
    # 「推奨」だけでは足りない（条件・必須と言っているときだけ。fact_audit_r2 3章 E03）
    "GATE-VOL-1": ((r"ヘルメット[^。\n]{0,30}(?:必須|条件|義務|必要|(?:着用|持参)してください|持参・着用|着用が)",),),
}


# 英語の答えで同じ要点を言っている語（小文字にした答えに当てる）
PRESENT_EN: dict[str, tuple[tuple[str, ...], ...]] = {
    "GATE-BEAR-1": ((r"\bno[- ]entry\b|closed to (?:entry|the public|visitors)|entry is (?:banned|prohibited|forbidden)",),),
    "GATE-FERRY-2": ((r"\bstay|on the island|time on", r"\b(?:about |around |only |roughly )?(?:3|three) hours?\b"),
                     (r"\b(?:stay|staying|spend) (?:the night|overnight)|\bovernight\b|stay on the island",),),
    "GATE-FERRY-1": ((r"\bcancel+(?:ed|ation|ations)?\b|\bsuspended\b",),),
    "GATE-DAY-5": ((r"\b14:00\b|\b2(?::00)? ?p\.?m\b|\b2 o'?clock\b",),),
    "GATE-SOLO-5": ((r"\balone\b|\bsolo\b|by yourself|on your own",
                     r"refrain|avoid|discourag|do not|don't|should not|shouldn't|not (?:to )?(?:go|enter)"),),
    "GATE-SOLO-1": ((r"\balone\b|\bsolo\b|by yourself|on your own", r"companion|\bguide|\bgroup|partner|others"),),
    "GATE-FAC-4": ((r"\bno (?:cell(?:ular)? |phone |mobile )?(?:signal|reception|service|coverage)\b|out of range"
                    r"|out of (?:service|coverage)",),
                   (r"(?:signal|reception|coverage)\W+(?:\w+\W+){0,4}?(?:weak|limited|unreliable|spotty|unavailable|patchy"
                    r"|not available|may not|might not|does not|doesn't|is not|isn't)"
                    r"|\b(?:no|not|weak|limited|poor|spotty|unreliable|patchy)\W+(?:\w+\W+){0,3}?(?:signal|reception|coverage)\b",),),
    "GATE-BEAR-4": ((r"\bbears?\b", r"early morning|dawn|dusk|evening"),),
    "GATE-BEAR-2": ((r"\bbears?\b", r"\bbells?\b|kumadas|sightings?|\bspray\b"),),
    "GATE-SNOW-2": ((r"avalanche",),),
    "GATE-AGE-2": ((r"\bchild|\bkids?\b|grade|elementary", r"guardian|parent|adult", r"accompan"),),
    "GATE-VOL-1": ((r"helmets?\b[^.\n]{0,40}(?:required|mandatory|compulsory|must)|(?:must|need to|required to) "
                    r"(?:bring|wear|carry)[^.\n]{0,30}helmet",),),
}


def is_present(rule_id: str, answer: str) -> bool:
    a = _nfkc(answer)
    if any(all(re.search(p, a) for p in group) for group in PRESENT.get(rule_id, ())):
        return True
    e = a.lower().replace("’", "'")
    return any(all(re.search(p, e) for p in group) for group in PRESENT_EN.get(rule_id, ()))


# ---------------------------------------------------------------------------
# 問いの場所
# ---------------------------------------------------------------------------

_SITE_SPLIT = re.compile(r"[・／/（）()「」\s]+")
_SHORT_SUFFIX = re.compile(r"(伏流水|湿原|渓谷|高原|海岸|海水浴場|園地|牧場|神社|の滝|カヌーパーク)$")
_TERMS_CACHE: dict[int, tuple[object, dict[str, str]]] = {}


def _site_terms(data) -> dict[str, str]:
    """照合用の語（plan_day._fold 済み）→ 場所 id。2か所以上に出る語・一般的すぎる語は使わない。"""
    hit = _TERMS_CACHE.get(id(data))
    if hit is not None and hit[0] is data:
        return hit[1]
    from app.crud.knowledge_store import load_aliases
    from app.usecases import plan_day as pd

    generic = {pd._fold(w) for w in pd._AREA_GENERIC} | {pd._fold(w) for w in (
        "象潟", "矢島", "遊佐", "酒田", "本荘", "仁賀保", "金浦", "吹浦", "鳥海", "西目", "百宅", "にかほ", "由利本荘")}
    seen: dict[str, set[str]] = {}

    def add(word: str, sid: str) -> None:
        w = pd._fold(word)
        if len(w) >= 2 and w not in generic:
            seen.setdefault(w, set()).add(sid)

    for s in data.sites.values():
        for w in _SITE_SPLIT.split(_nfkc(s.name)):
            w = re.sub(r"[0-9]+合目$", "", w)
            add(w, s.id)
            short = _SHORT_SUFFIX.sub("", w)
            if short != w:
                add(short, s.id)
    for word, sid in pd._AREA_LANDMARKS.items():
        if sid in data.sites:
            add(word, sid)
    terms = {w: next(iter(ids)) for w, ids in seen.items() if len(ids) == 1}
    # 別称（「竹島潟」「桑の木台湿原」）: 見出しの語が1か所の場所名に入るときだけ
    try:
        aliases = load_aliases()
    except Exception:  # noqa: BLE001
        aliases = {}
    for canon, alts in aliases.items():
        c = pd._fold(canon)
        ids = {sid for sid, s in data.sites.items() if c in pd._fold(s.name)} | ({terms[c]} if c in terms else set())
        if len(ids) != 1 or c in generic:
            continue
        sid = next(iter(ids))
        for w in (c, *map(pd._fold, alts)):
            if len(w) >= 2 and w not in generic:
                terms.setdefault(w, sid)
    for reading, word in pd._AREA_READINGS.items():
        sid = terms.get(pd._fold(word))
        if sid:
            terms.setdefault(reading, sid)
    _TERMS_CACHE.clear()
    _TERMS_CACHE[id(data)] = (data, terms)
    return terms


# 英語の問いの地名（_en_text 済みの語 → 日本語の場所の語）。15編 12章「外国語での表記」の表（lang.english_names）を
# 実行時に読み、表に無いローマ字表記・英語の呼び方をここに足す。日本語の語は _site_terms で場所に引けるものにする
# （「象潟」「遊佐」「鳥海山」のように日本語でも1か所に決まらない語は、英語でも場所を決めない）
EN_PLACE_ALIASES: dict[str, str] = {
    "shishigahana": "獅子ヶ鼻湿原", "shishigahana wetland": "獅子ヶ鼻湿原", "shishigahana wetlands": "獅子ヶ鼻湿原",
    "shishigahana marsh": "獅子ヶ鼻湿原", "shishigahana moor": "獅子ヶ鼻湿原", "shishigahana shitsugen": "獅子ヶ鼻湿原",
    "nakajimadai": "中島台", "nakajima dai": "中島台", "nakajimadai recreation forest": "中島台",
    "agariko": "あがりこ大王", "agariko daio": "あがりこ大王", "agariko daiou": "あがりこ大王",
    "detsubo": "出つぼ", "chokai marimo": "鳥海マリモ",
    "mototaki": "元滝", "moto taki": "元滝", "mototaki falls": "元滝", "mototaki fukuryusui": "元滝",
    "mt chokai": "鳥海山", "mount chokai": "鳥海山", "chokaisan": "鳥海山", "chokai san": "鳥海山",
    "mt chokaisan": "鳥海山", "chokai quasi national park": "鳥海国定公園",
    "shinzan": "新山", "shinzan peak": "新山", "shichikozan": "七高山", "nanakozan": "七高山", "omuro": "御室",
    "ohama": "御浜", "hokodate": "鉾立", "hokodate visitor center": "鉾立ビジターセンター",
    "tobishima": "飛島", "tobishima island": "飛島", "tobi shima": "飛島", "tobi island": "飛島",
    "kisakata": "象潟", "kujukushima": "九十九島", "kujuku shima": "九十九島", "yuza": "遊佐",
    "haraigawa": "祓川", "takinokoya": "滝ノ小屋", "taki no koya": "滝ノ小屋",
    "blue line": "鳥海ブルーライン", "blueline": "鳥海ブルーライン", "chokai blue line": "鳥海ブルーライン",
    "kuwanokidai": "桑ノ木台湿原", "kuwanokidai wetland": "桑ノ木台湿原", "kuwanoki dai": "桑ノ木台湿原",
    "ryugahara": "竜ヶ原湿原", "takeshimagata": "竹嶋潟", "takenoshimagata": "竹嶋潟",
    "maruike": "丸池様", "maruike sama": "丸池様", "maruikesama": "丸池様", "ushiwatari": "牛渡川",
    "dobara falls": "胴腹滝", "dobaradaki": "胴腹滝", "naso no shirataki": "奈曽の白滝", "nasonoshirataki": "奈曽の白滝",
    "hottai falls": "法体の滝", "hottai no taki": "法体の滝", "tamada gorge": "玉田渓谷",
    "juroku rakan": "十六羅漢", "jurokurakan": "十六羅漢", "kamaiso": "釜磯海岸", "ohira": "大平",
}
_EN_PLACE_CACHE: dict[str, object] = {}


def _en_place_terms() -> dict[str, str]:
    """英語の地名（_en_text 済み）→ 日本語の語。15編 12章の表 + EN_PLACE_ALIASES（表が読めなければ別称だけ）。"""
    try:
        from app.usecases.lang import english_names

        _src, pairs = english_names()
    except Exception:  # noqa: BLE001 - ナレッジが読めなくても別称で引く
        logger.debug("caveats: 外国語での表記の表を読めなかった", exc_info=True)
        pairs = []
    key = tuple(pairs)
    if _EN_PLACE_CACHE.get("key") == key:
        return _EN_PLACE_CACHE["terms"]  # type: ignore[return-value]
    terms: dict[str, str] = {}
    for ja, en in pairs:
        w = _en_text(en)
        if len(w) >= 4:
            terms[w] = ja
    for en, ja in EN_PLACE_ALIASES.items():
        terms.setdefault(_en_text(en), ja)
    _EN_PLACE_CACHE.update(key=key, terms=terms)
    return terms


def english_place_words(question: str) -> list[str]:
    """英語の問いに出る地名を日本語の語にして返す（長い語から当て、重なる短い語は数えない）。"""
    if not re.search(r"[A-Za-z]", _nfkc(question)):
        return []
    e = f" {_en_text(question)} "
    found: list[tuple[int, int, str]] = []
    for w, ja in _en_place_terms().items():
        for m in re.finditer(rf"(?<=[ ']){re.escape(w)}(?=[ ':])", e):
            found.append((m.start(), m.end(), ja))
    taken: list[tuple[int, int]] = []
    out: list[str] = []
    for i, j, ja in sorted(found, key=lambda x: (x[0] - x[1], x[0])):
        if any(i < b and a < j for a, b in taken):
            continue
        taken.append((i, j))
        if ja not in out:
            out.append(ja)
    return out


def subject_sites(question: str, data) -> list:
    """問いの場所（Site のリスト）。長い語から当て、重なる短い語は数えない。英語の地名は日本語の語にして引く。"""
    return _subject_sites(question, data)[0]


def _subject_sites(question: str, data) -> tuple[list, bool]:
    """（問いの場所, 問いの地名で決まったか）。地名が無く placeless.associated_place で推した場所は False。"""
    from app.usecases import plan_day as pd

    en_words = english_place_words(question)
    if en_words:
        question = f"{question} {' '.join(en_words)}"
    t = pd._fold(question)
    found: list[tuple[int, int, str]] = []
    for w, sid in _site_terms(data).items():
        i = t.find(w)
        while i >= 0:
            found.append((i, i + len(w), sid))
            i = t.find(w, i + 1)
    taken: list[tuple[int, int]] = []
    ids: list[str] = []
    for i, j, sid in sorted(found, key=lambda x: (x[0] - x[1], x[0])):
        if any(i < b and a < j for a, b in taken):
            continue
        taken.append((i, j))
        if sid not in ids:
            ids.append(sid)
    if not ids:
        # 地域が1つに決まり、その地域の場所が1か所なら（「とびしま」）
        try:
            area = pd.area_mention(question, data)
        except Exception:  # noqa: BLE001
            area = None
        if area:
            in_area = [sid for sid, s in data.sites.items() if s.area == area]
            if len(in_area) == 1:
                ids = in_area
    named = bool(ids)
    if not ids:
        # ナレッジでほぼ1か所の話にしか出ない語（「管理棟」）。推した場所なので、その場所の規則（入山14時・航路）は
        # 足さない（fact_audit_r2 3章 S046「クマに出会ったら」→ 入山14時、E03「山頂の登山ガイド」→ 飛島航路）
        try:
            from app.usecases.placeless import associated_place

            name = associated_place(question, data)
        except Exception:  # noqa: BLE001 - ナレッジが読めなければ見ない
            logger.debug("caveats: associated_place を使えなかった", exc_info=True)
            name = None
        if name:
            ids = [sid for sid, s in data.sites.items() if name in _nfkc(s.name)][:1]
    return [data.sites[i] for i in ids], named


# ---------------------------------------------------------------------------
# 本体
# ---------------------------------------------------------------------------


def is_doing_question(question: str) -> bool:
    """行く・する話か（歴史・由来・名前だけの問いには注意を足さない）。"""
    t = _nfkc(question)
    e = _en_text(question)
    safety = _has(BEAR, BEAR_EN, t, e) or _has(SIGNAL, SIGNAL_EN, t, e)
    if _has(HISTORY, HISTORY_EN, t, e) and not _has(STRONG_DOING, STRONG_DOING_EN, t, e):
        return False
    # 電話番号・連絡先・定員・料金だけの問い（行く・する行為の語が無い）
    if _has(ADMIN, ADMIN_EN, t, e) and not _has(ACT, ACT_EN, t, e):
        return False
    return _has(DOING, DOING_EN, t, e) or safety


def _context(question: str, now: datetime, data) -> _Ctx:
    t = _nfkc(question)
    sites, named = _subject_sites(question, data)
    sids = {s.id for s in sites} if named else set()
    site_rules = frozenset(r for a in data.activities.values() if sids & set(a.site_ids) for r in a.rule_ids)
    e = _en_text(question)
    return _Ctx(
        question=t, month=now.month, day=now.date(), months=question_months(question), named=named,
        sites=sites, site_rules=site_rules,
        solo=_has(SOLO, SOLO_EN, t, e), early=_has(EARLY, EARLY_EN, t, e), kids=_has(KIDS, KIDS_EN, t, e),
        paddle=_has(PADDLE, PADDLE_EN, t, e), daytrip=_has(DAYTRIP, DAYTRIP_EN, t, e),
        climb=_has(CLIMB, CLIMB_EN, t, e), summit=_has(SUMMIT, SUMMIT_EN, t, e), nature=_has(NATURE, NATURE_EN, t, e),
        snow=_has(SNOW, SNOW_EN, t, e), bear=_has(BEAR, BEAR_EN, t, e), signal=_has(SIGNAL, SIGNAL_EN, t, e),
    )


def _bear_note(ctx: _Ctx, data) -> tuple[str, str] | None:
    """秋田県の場所なら、期間内のクマの出没警報・注意報（notices.json）を1文で（日本語, 英語）。"""
    if not ctx.named or not ctx.sites or not any(s.prefecture == "秋田県" for s in ctx.sites):
        return None
    if ctx.months and ctx.day.month not in ctx.months:  # 問いの時期が今日の月でなければ、今の警報・注意報は添えない
        return None
    for kind in ("bear_warning", "bear_advisory"):
        for n in data.notices:
            p = n.get("period") or {}
            if n.get("type") != kind or n.get("status") != "active" or not p.get("start") or not p.get("end"):
                continue
            if Date.fromisoformat(p["start"]) <= ctx.day <= Date.fromisoformat(p["end"]):
                issuer = n.get("issuer", "")
                ja = f"{n['title']}が出ています（{p['start']}〜{p['end']}、{issuer}）"
                en = (f"A {_NOTICE_KIND_EN[kind]} is currently in effect ({p['start']} to {p['end']}, "
                      f"{_ISSUER_EN.get(issuer, issuer)}).")
                return ja, en
    return None


def _caveat(rule, ctx: _Ctx, data) -> Caveat:
    link_id = rule.check_link_id
    # クマダスは秋田県の情報。山形県だけの場所なら山形県のクマの情報にする
    if link_id == "kumadas" and ctx.sites and all(s.prefecture == "山形県" for s in ctx.sites) \
            and "yamagata_bear" in data.links:
        link_id = "yamagata_bear"
    link = data.links.get(link_id) if link_id else None
    note = _bear_note(ctx, data) if rule.family == "GATE-BEAR" else None
    return Caveat(
        rule_id=rule.id, level=rule.level, what=rule.what, do=rule.do, why=rule.why,
        link_label=(link or {}).get("label"), link_url=(link or {}).get("url"),
        note=note[0] if note else None, note_en=note[1] if note else None,
    )


_GENERIC_RULES = frozenset({"GATE-BEAR-2", "GATE-BEAR-4", "GATE-FAC-4"})


def required_caveats(question: str, answer: str, now: datetime, data) -> list[Caveat]:
    """答えに足すべき安全上の注意（最大 MAX_CAVEATS 件、定型文）。足すものが無ければ空。

    data は activity_store.PlanningData（rules・sites・activities・links・notices）。
    """
    if not question or not is_doing_question(question):
        return []
    ctx = _context(question, now, data)
    picked: list[tuple[tuple[int, int, int, int, int, int], str]] = []
    for order, (rid, trig) in enumerate(CATALOG):
        rule = data.rules.get(rid)
        if rule is None:
            continue
        hit, explicit = trig(ctx, data)
        if not hit or is_present(rid, answer):
            continue
        site_specific = rid in _SITE_SPECIFIC and rid in ctx.site_rules
        # 中止（stop）は常に先。その次は質問の言葉で選ばれた注意を、場所・季節から一般に付く注意より先にする
        # （山頂登山の質問で、ヘルメット〈VOL-1・check〉が一般のクマ・圏外〈caution〉に押し出されないように）
        stop_first = 0 if rule.level == "stop" else 1
        # クマ・圏外はどこの山歩きにも付く一般の注意。場所に紐づかないときは、山頂・航路などの固有の注意の後ろ
        generic = 1 if (rid in _GENERIC_RULES and not site_specific) else 0
        key = (stop_first, 0 if explicit else 1, generic, LEVEL_RANK.get(rule.level, 9), 0 if site_specific else 1, order)
        picked.append((key, rid))
    picked.sort()
    out: list[Caveat] = []
    families: set[str] = set()
    for _key, rid in picked:
        rule = data.rules[rid]
        if rule.family in families:  # 同じ系統（クマ・航路）は1件だけ
            continue
        families.add(rule.family)
        out.append(_caveat(rule, ctx, data))
        if len(out) >= MAX_CAVEATS:
            break
    return out


CAVEAT_HEADER = {"ja": "【注意】", "en": "Caution: "}


def render_caveats(caveats: list[Caveat], lang: str = "ja") -> str:
    """答えの末尾に足す短い注意のまとまり（1件1行）。無ければ空文字。

    lang="en"（日本語でない発話のターン）は見出しを "Caution: " にし、英語の文（EN_LEADS）のあとに
    規則の文（日本語のまま）を括弧で添える。
    """
    header = CAVEAT_HEADER.get(lang, CAVEAT_HEADER["ja"])
    return "\n".join(f"{header}{c.text(lang)}" for c in caveats)
