"""通常のターンの違反を、コードで決めた書き直しに差し替える。"""

from __future__ import annotations

import re
from typing import cast

from app.usecases.answer_check.assertions import (
    HEDGE,
    assertion_in,
    english_assertion_in,
    hedge_english,
    hedge_sentence,
)
from app.usecases.answer_check.common import NUM_TOKEN, phone_norm, split_sentences, tidy
from app.usecases.answer_check.facts import drop_relation_phrase
from app.usecases.answer_check.scope import (
    CONTACT_POINTER,
    EMERGENCY_WORDS,
    OOS_DECL,
    OOS_POINTER,
    REGION_EMERGENCY_POINTER,
    VOLCANO_SHISHIGAHANA_NOTE,
    oos_declaration,
    other_pref,
    out_of_scope_terms,
    region_violations,
    scoped_phones,
    strip_region_parens,
)
from app.usecases.answer_check.turn_types import TurnCheck, TurnSources, TurnViolation
from app.usecases.text import nfkc


class _Repair:
    """repair_deterministic の作業状態。文を 1 つずつ feed して out に積み、finish で全体を整える。"""

    def __init__(self, text: str, check: TurnCheck, sources: TurnSources, name_groups: tuple[tuple[str, ...], ...]):
        self.text, self.check, self.sources = text, check, sources
        self.sents = split_sentences(text)
        self.by_sent: dict[int, list[TurnViolation]] = {}
        for v in check.violations:
            self.by_sent.setdefault(v.sentence, []).append(v)
        self.unresolved: list[TurnViolation] = []
        self.hedged = "確認ください" in text
        self.oos_terms = out_of_scope_terms(sources.user_text, sources, name_groups)
        self.declared = bool(OOS_DECL.search(nfkc(text)))
        self.out: list[str] = []
        self.lost_pointer = False
        self.pointer_added = False
        self.need_decl = False  # 定型の宣言を答えの頭に置く（途中に差し込むと前後の文がつながらない）
        self.prev_gone = False  # 直前の文を落とした／置き換えた（次の文の頭の「そのため、」がつながらなくなる）
        self.scoped = (
            scoped_phones(sources.tool_texts, other_pref(sources.region.prefecture))
            if sources.region is not None
            else frozenset()
        )

    def _keep_paragraph_break(self, s: str) -> None:
        if s.endswith("\n") and self.out and not self.out[-1].endswith("\n"):
            self.out[-1] += "\n"  # 段落の区切りは残す

    def feed(self, i: int, s: str) -> None:
        out, sents = self.out, self.sents
        vs = self.by_sent.get(i)
        if not vs:
            out.append(_strip_connective(s) if self.prev_gone else s)
            self.prev_gone = False
            return
        self.prev_gone = True
        kinds = {v.kind for v in vs}
        if (
            kinds == {"name"}
            and not "".join(out).strip()
            and i + 1 < len(sents)
            and i + 1 not in self.by_sent
            and _DEPENDENT_HEAD.match(sents[i + 1])
        ):
            # 名前だけの違反で冒頭の文を消すと、残りが「〜で、」と前の文に依る形になる → 元の文を残す
            out.append(s)
            self.prev_gone = False
            return
        if kinds & {"count", "name", "period", "number"} or ("out_of_scope" in kinds and not OOS_DECL.search(nfkc(s))):
            if "out_of_scope" in kinds and CONTACT_POINTER.search(s):
                self.lost_pointer = True
            self._keep_paragraph_break(s)
            return  # 文ごと落とす
        if "out_of_scope" in kinds:  # 宣言の文に推測が混ざっている → 定型の宣言を頭に（既に宣言があれば落とす）
            self.need_decl = True
            self._keep_paragraph_break(s)
            return
        new = self._fix_sentence(s, vs)
        if new is None:
            return
        new = self._fix_region(s, new, vs, kinds)
        if new is None:
            return
        if "volcano" in kinds and self.sources.foothill_stop_level:
            new = self._fix_volcano(new)
        self.prev_gone = False
        out.append(new)

    def _fix_sentence(self, s: str, vs: list[TurnViolation]) -> str | None:
        """電話・位置の関係・言い切りを直す。文ごと落とすなら None。"""
        sources = self.sources
        new = s
        drop = False
        for v in vs:
            if v.kind == "phone":
                stripped = re.sub(r"[（(][^）)]*" + re.escape(v.span) + r"[^）)]*[）)]", "", phone_norm(new))
                if stripped != phone_norm(new):
                    new = stripped
                else:
                    drop = True
            elif v.kind == "relation":
                # 位置の関係は軽い違反。語句だけ外し、外すと文が崩れるときは文を残す
                # （根拠のある所在地の文が丸ごと落ちたため）
                stripped = drop_relation_phrase(new, v.span)
                if stripped is not None:
                    new = stripped
            elif v.kind == "assertion":
                fixed, recorded = hedge_sentence(new, sources.tools)
                fixed = hedge_english(fixed)
                if assertion_in(fixed, sources.tools) is not None or english_assertion_in(fixed) is not None:
                    self.unresolved.append(v)
                    continue
                if recorded and not self.hedged:
                    fixed = _append_hedge(fixed)
                    self.hedged = True
                new = fixed
        return None if drop else new

    def _fix_region(self, s: str, new: str, vs: list[TurnViolation], kinds: set[str]) -> str | None:
        """別の県の連絡先を直す。文ごと落とすなら None。"""
        sources = self.sources
        if "region" in kinds and sources.region is not None:
            # 別の県の連絡先: 括弧の補足なら括弧ごと外す。文の中心なら、緊急の話は定型の1文に、それ以外は落とす
            spans = [v.span for v in vs if v.kind == "region"]
            stripped = strip_region_parens(new, spans)
            if not region_violations(stripped, sources.region, self.scoped):
                new = stripped
            elif (
                EMERGENCY_WORDS.search(nfkc(s)) or EMERGENCY_WORDS.search(nfkc(sources.user_text))
            ) and not self.pointer_added:
                new = REGION_EMERGENCY_POINTER + ("\n" if s.endswith("\n") else "")
                self.pointer_added = True
            else:
                return None
        return new

    def _fix_volcano(self, new: str) -> str:
        """噴火警戒レベルを、麓で止める水準まで引き上げ、獅子ヶ鼻の一言を添える。"""
        sources = self.sources
        level = cast(int, sources.foothill_stop_level)  # 呼び出し側が None でないと確かめている
        new = re.sub(
            r"レベル(\s*)([1-5１-５])",
            lambda m: f"レベル{m.group(1)}{level}" if int(nfkc(m.group(2))) < level else m.group(0),
            new,
        )
        if "獅子ヶ鼻" in new and "即時退避" not in self.text and "即時退避" in nfkc(sources.tools):
            body = new.rstrip("\n")
            stem = body[:-1] if body.endswith("。") else body
            new = stem + VOLCANO_SHISHIGAHANA_NOTE + body[len(stem) :] + new[len(body) :]
        return new

    def finish(self) -> str:
        out = self.out
        if self.pointer_added:
            rest = "".join(o for o in out if not o.startswith(REGION_EMERGENCY_POINTER))
            if "110番" in rest and "119番" in rest:  # 残した本文に通報先がそろっている → 定型の1文は要らない
                out = [o for o in out if not o.startswith(REGION_EMERGENCY_POINTER)]
        fixed_text = "".join(out)
        if len(out) < len(self.sents):
            fixed_text = tidy(fixed_text)
        if self.need_decl or (
            self.oos_terms and not self.declared and any(v.kind == "out_of_scope" for v in self.check.violations)
        ):
            rest = tidy(fixed_text)
            if not self.need_decl or not OOS_DECL.search(nfkc(rest)):
                sep = "\n\n" if "\n" in rest else "\n"
                fixed_text = oos_declaration(self.oos_terms) + (sep + rest if rest else "")
            else:
                fixed_text = rest
        if self.lost_pointer and not CONTACT_POINTER.search(fixed_text):
            fixed_text = _insert_after_declaration(fixed_text, OOS_POINTER)
        return fixed_text


def repair_deterministic(
    text: str, check: TurnCheck, sources: TurnSources, *, name_groups
) -> tuple[str, list[TurnViolation]]:
    """決まった直し方で直す。戻り値は（直した本文, 決まった直し方が無かった違反）。

    - assertion: 言い切りを必ず言い換える（文は落とさない）。「行けます」→「行けると記載されています」
      （一次情報の確認の一言が無ければ添える）、「安全です」→「安全とは限りません」、
      ツール結果にある「通年営業」→「「通年営業」と記載されています」（hedge_sentence）
    - out_of_scope: 宣言の文は定型の宣言に、それ以外の説明の文は落とす。宣言が無ければ先頭に足す
    - phone: 括弧の中の電話番号は括弧ごと消す。それ以外はその文を落とす
    - count・name・period・number: その文を落とす（根拠の無い記述）
    """
    work = _Repair(text, check, sources, name_groups)
    for i, s in enumerate(work.sents):
        work.feed(i, s)
    return work.finish(), work.unresolved


# 前の文を受ける接続の語（前の文を落としたあとに残るとつながらない。「…ご確認ください。そのため、…」）
_CONNECTIVE = re.compile(
    r"^(\s*(?:[-・*]\s+)?)(?:そのため|このため|したがって|従って|よって|それで|つまり|ですので|なので|ただし|しかし)[、，,]\s*"
)


_DEPENDENT_HEAD = re.compile(r"^\s*(?:[-・*]\s+)?[^。、，,「」（()\n]{1,40}(?:で|が|は|を|に)[、，,]")


def _strip_connective(sentence: str) -> str:
    return _CONNECTIVE.sub(r"\1", sentence, count=1)


def _insert_after_declaration(text: str, sentence: str) -> str:
    """対象外の宣言の文のあとに1文を入れる（宣言が無ければ先頭の文のあと）。"""
    sents = split_sentences(text)
    at = next((i for i, s in enumerate(sents) if OOS_DECL.search(nfkc(s))), 0)
    sents.insert(at + 1, sentence)
    return "".join(sents)


def _append_hedge(sentence: str) -> str:
    """文末（句点・出典の括弧の前）に「（最新は…でご確認ください）」を入れる。"""
    m = re.search(r"(と記載されています)", sentence)
    if m:
        return sentence[: m.end()] + HEDGE + sentence[m.end() :]
    body = sentence.rstrip("。\n")
    return body + HEDGE + sentence[len(body) :]


# 根拠の無い記述（落としてよい違反）。言い切り（assertion）は根拠のある文の言い方の問題なので落とさない
# 位置の関係（relation）は語句だけ外す軽い違反なので、文は落とさない
UNGROUNDED_KINDS = frozenset({"phone", "count", "name", "out_of_scope", "period", "region", "number"})


def drop_ungrounded_sentences(text: str, check: TurnCheck) -> str:
    """根拠の無い記述の文だけを落とす（言い切りだけの文は残す）。"""
    bad = {v.sentence for v in check.violations if v.kind in UNGROUNDED_KINDS}
    return tidy("".join(s for i, s in enumerate(split_sentences(text)) if i not in bad))


def rewrite_keeps_grounded(
    original: str, rewritten: str, check: TurnCheck, sources: TurnSources, *, name_groups
) -> bool:
    """LLM の書き直しが、元の本文の根拠のある数字・名前（違反の文のものを除く）を残しているか。"""
    bad = {v.sentence for v in check.violations if v.kind in UNGROUNDED_KINDS}
    kept = nfkc("".join(s for i, s in enumerate(split_sentences(original)) if i not in bad)).replace(",", "")
    src = phone_norm(sources.tools + "\n" + sources.user_text).replace(",", "")
    new = phone_norm(rewritten).replace(",", "")
    for tok in set(NUM_TOKEN.findall(phone_norm(kept))):
        if len(tok) >= 2 and tok in src and tok not in new:
            return False
    names_src = nfkc(sources.tools + "\n" + sources.user_text + "\n" + sources.history_text)
    for group in name_groups:
        if any(n in kept for n in group) and any(n in names_src for n in group) and not any(n in new for n in group):
            return False
    return True


def describe_violations(check: TurnCheck, text: str) -> list[str]:
    """LLM の書き直しに渡す指摘（文と直し方）。"""
    sents = split_sentences(text)
    how = {
        "assertion": "可否・状況の言い切り。「〜と記載されています」の形にし、一次情報の確認を促す",
        "out_of_scope": "ナレッジの対象外の場所の説明（所在地・特徴）。対象外であることだけを述べ、説明は削る",
        "phone": "ツール結果に無い電話番号。削る",
        "count": "ツール結果に無い人数・定員。削る",
        "name": "ツール結果に無い施設名。その記述を削る",
        "period": "ツール結果に無い時期（◯月末・上旬など）。削るか、ツール結果の言い方に直す",
        "relation": "ツール結果に無い位置の関係（「◯◯付近」「◯◯の隣」など）。その語句だけ削る",
        "number": "ツール結果・発話に無い数字と単位（料金・時間・距離・気温など）。削るか、ツール結果の数字に直す",
        "citation": "このターンの検索結果に無い編・見出しの出典。その出典だけ削る",
        "region": "問いの場所と別の県の連絡先・組織。削る（緊急時は110番・119番とだけ書く）",
        "volcano": "山麓のプログラムが中止になる噴火警戒レベルの誤り。ツール結果のレベルに直す",
    }
    out = []
    for v in check.violations:
        s = sents[v.sentence].strip() if v.sentence < len(sents) else ""
        out.append(f"- 「{s[:120]}」: {how.get(v.kind, v.kind)}（{v.span}）")
    return out
