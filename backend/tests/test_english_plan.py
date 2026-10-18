"""英語のプラン（計画6 Task 2。設計書 2026-10-17-field-experiment-design.md §7）:
判定の文・確認先を lang="en" で英語にする（text_en・label_en）。

- 英訳の無い規則は日本語のまま出て、空文字や "None" にならない（Review Focus 3）
- lang="ja"（既定）は今までと1字も変わらない（golden）
- 旧 EN_LEADS の12規則は text_en の what（状況）と do（指示）に分けてあり、答えの注意の英語の文は what＋do
"""
from __future__ import annotations

import dataclasses
import hashlib
import re
import sys
from datetime import date as Date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from app.crud.activity_store import get_planning_data  # noqa: E402
from app.usecases import caveats  # noqa: E402
from app.usecases.caveats import render_caveats, required_caveats  # noqa: E402
from app.usecases.planning import render  # noqa: E402
from app.usecases.planning.context import Hit, PlanContext  # noqa: E402
from app.usecases.planning.engine import build_plan, plan  # noqa: E402
from planning_fakes import NOW, fair, rain, state  # noqa: E402

D = get_planning_data()
OCT18 = Date(2026, 10, 18)
JA = re.compile(r"[ぁ-ゖァ-ヺ一-龯]")
DAY5_STATE = dict(start_time=13 * 60)  # 13時出発 → ACT-0205 が GATE-DAY-5 で入らない

# 実装前（3ab6491）の日本語の出力の sha256 の先頭16字。日本語の出力が1字でも変われば落ちる
GOLDEN_PLAN = {
    (OCT18, "start_time", "fair"): "0a10b9d430c5f635",
    (OCT18, "start_time", "rain"): "0668b1f2e7330059",
    (Date(2027, 5, 15), "effort", "fair"): "c01b01392c46c156",
    (Date(2027, 5, 15), "effort", "rain"): "d2f6c683de9d1bba",
    (Date(2027, 7, 24), "effort+car", "fair"): "a046157c9039f4a0",
    (Date(2027, 7, 24), "effort+car", "rain"): "dbfb6eb614b486df",
    (OCT18, "none", "fair"): "c85d82af131168a3",
    (OCT18, "none", "rain"): "cc407e3f582143b4",
}
_COND = {"start_time": DAY5_STATE, "effort": dict(effort="normal"), "effort+car": dict(effort="hard", has_car=True),
         "none": {}}
GOLDEN_CAVEATS_JA = "3bb8adb87e064e54"


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def _all_notices(p):
    return [*(n for s in p.slots for n in (*s.notices, *s.access_notes)), *p.day_checks]


def _texts(p):
    out = []
    for n in _all_notices(p):
        out += [n.what, n.do, n.why] + ([n.link.label] if n.link else [])
    out += [e.reason.text for e in p.excluded]
    return out


# --- 日本語は今までどおり（golden） -----------------------------------------------------


@pytest.mark.parametrize("key", sorted(GOLDEN_PLAN, key=str))
def test_japanese_plan_is_byte_identical(key):
    day, cond, wname = key
    w = {"fair": fair, "rain": rain}[wname]
    p = plan(state(day, **_COND[cond]), NOW, w(day))
    assert _hash(p.model_dump_json()) == GOLDEN_PLAN[key]
    assert plan(state(day, **_COND[cond]), NOW, w(day), lang="ja") == p


def test_japanese_caveats_are_unchanged():
    import test_caveats as J
    import test_caveats_en as E

    qs = [J.E02, J.E04, J.E06, J.S044, J.E03, J.E05, J.S046, E.S044, E.E02, E.E04, E.E06]
    out = "\n---\n".join(render_caveats(required_caveats(q, "", E.OCT, D)) for q in qs)
    assert _hash(out) == GOLDEN_CAVEATS_JA
    assert out == "\n---\n".join(render_caveats(required_caveats(q, "", E.OCT, D), lang="ja") for q in qs)


# --- 英語 ----------------------------------------------------------------------


def test_rule_text_english_and_fallback():
    r = D.rules["GATE-DAY-5"]
    assert render.rule_text(r, "ja") == (r.what, r.do, r.why)
    what, do, why = render.rule_text(r, "en")
    assert what == r.text_en["what"] and "14:00" in what and "16:00" in what
    assert do == r.text_en["do"] == "Do not plan to enter in the afternoon."  # 指示は do だけにある
    assert why == r.text_en["why"]
    bare = dataclasses.replace(r, text_en=None)
    assert render.rule_text(bare, "en") == (r.what, r.do, r.why)


def test_rule_text_always_keeps_do_and_does_not_repeat_it():
    # do は常に出す（空にしない）。指示が what に重ねて入っている規則は無い
    for r in D.rules.values():
        if not r.text_en:
            continue
        what, do, _ = render.rule_text(r, "en")
        assert do == r.text_en["do"] and do.strip(), r.id
        assert do.rstrip(".") not in what, r.id


def test_same_japanese_merges_in_english_too():
    # SAFE-13 と GATE-FAC-4 は日本語が同じ → 英語でも同じ文にして merge_notices で1つにまとめる
    ctx = PlanContext.build(D, state(OCT18), NOW, fair(OCT18))
    ns = [render.notice_of(Hit(D.rules[i]), ctx, None, "en") for i in ("SAFE-13", "GATE-FAC-4")]
    merged = render.merge_notices(ns)
    assert len(merged) == 1 and set([merged[0].rule_id, *merged[0].merged_rule_ids]) == {"SAFE-13", "GATE-FAC-4"}


def test_day5_notice_is_english():
    ctx = PlanContext.build(D, state(OCT18, **DAY5_STATE), NOW, fair(OCT18))
    n = render.notice_of(Hit(D.rules["GATE-DAY-5"]), ctx, None, "en")
    assert n.what.startswith("Entry to the Shishigahana Wetland") and "14:00" in n.what
    assert n.do == "Do not plan to enter in the afternoon." and n.why.startswith("The round trip")
    ja = render.notice_of(Hit(D.rules["GATE-DAY-5"]), ctx, None)
    assert ja.what == D.rules["GATE-DAY-5"].what


def test_day5_excluded_reason_is_english_in_plan():
    p = plan(state(OCT18, **DAY5_STATE), NOW, fair(OCT18), lang="en")
    ex = {e.activity_id: e.reason for e in p.excluded}
    assert ex["ACT-0205"].rule_id == "GATE-DAY-5"
    t = ex["ACT-0205"].text
    assert t.startswith("Entry to the Shishigahana Wetland") and "The round trip" in t and not JA.search(t)


def test_english_plan_notices_and_links():
    p = plan(state(Date(2027, 5, 15), effort="normal"), NOW, fair(Date(2027, 5, 15)), lang="en")
    ns = _all_notices(p)
    bear = [n for n in ns if n.rule_id == "GATE-BEAR-2"]
    assert bear and bear[0].what.startswith("April to November")
    for n in ns:
        r = D.rules.get(n.rule_id)
        if r is not None and r.text_en:
            assert n.what in (r.text_en["what"],) or JA.search(n.what), n.rule_id  # 動的な文は日本語のまま
        if n.link:
            l = D.links[next(k for k, v in D.links.items() if v["url"] == n.link.url)]
            assert n.link.label == l.get("label_en", l["label"])
    for t in _texts(p):
        assert t != "None"


def test_link_label_en():
    ctx = PlanContext.build(D, state(OCT18), NOW, fair(OCT18))
    n = render.notice_of(Hit(D.rules["GATE-BEAR-2"]), ctx, None, "en")
    assert n.link and n.link.label == D.links["kumadas"]["label_en"]
    assert render.notice_of(Hit(D.rules["GATE-BEAR-2"]), ctx, None).link.label == D.links["kumadas"]["label"]


def test_rule_without_english_stays_japanese(monkeypatch):
    r = D.rules["GATE-DAY-5"]
    monkeypatch.setitem(D.rules, "GATE-DAY-5", dataclasses.replace(r, text_en=None))
    ctx = PlanContext.build(D, state(OCT18, **DAY5_STATE), NOW, fair(OCT18))
    n = render.notice_of(Hit(D.rules["GATE-DAY-5"]), ctx, None, "en")
    assert (n.what, n.do, n.why) == (r.what, r.do, r.why)
    assert all(x and x != "None" for x in (n.what, n.do, n.why))
    p = plan(state(OCT18, **DAY5_STATE), NOW, fair(OCT18), lang="en")
    t = {e.activity_id: e.reason.text for e in p.excluded}["ACT-0205"]
    assert t == f"{r.what}。{r.why}"


def test_dynamic_text_stays_japanese_but_not_empty():
    ctx = PlanContext.build(D, state(OCT18), NOW, fair(OCT18))
    r = D.rules["GATE-LEAD-2"]
    n = render.notice_of(Hit(r, what="予約の受付は10/20からです"), ctx, None, "en")
    assert n.what == "予約の受付は10/20からです"
    assert n.do and n.do != "None"


@pytest.mark.asyncio
async def test_build_plan_passes_lang(monkeypatch):
    from app.usecases.planning import engine

    async def no_weather(settings=None):
        return fair(OCT18)

    monkeypatch.setattr(engine, "fetch_weather_context", no_weather)
    p = await build_plan(state(OCT18, **DAY5_STATE), now=NOW, lang="en")
    assert {e.activity_id: e.reason.text for e in p.excluded}["ACT-0205"].startswith("Entry to")


# --- 答えに添える注意（caveats.py） ----------------------------------------------------


def test_en_leads_table_is_gone():
    assert not hasattr(caveats, "EN_LEADS")


def test_english_caveat_uses_text_en_and_label_en():
    import test_caveats_en as E

    cs = required_caveats(E.E06, "", E.OCT, D)
    out = render_caveats(cs, lang="en").splitlines()
    for c, line in zip(cs, out):
        en = D.rules[c.rule_id].text_en
        assert line.startswith(f"Caution: {en['what']} {en['do']}")
        assert f"(Japanese: {c.ja_text()})" in line
    assert out[1].endswith(f"(Check: {D.links['kumadas']['label_en']} https://kumadas.net/)")


def test_english_caveat_without_text_en_is_japanese(monkeypatch):
    import test_caveats_en as E

    r = D.rules["GATE-DAY-5"]
    monkeypatch.setitem(D.rules, "GATE-DAY-5", dataclasses.replace(r, text_en=None))
    cs = required_caveats(E.E06, "", E.OCT, D)
    line = render_caveats(cs, lang="en").splitlines()[0]
    assert line == f"Caution: {cs[0].ja_text()}"


@pytest.mark.parametrize("day", [OCT18, Date(2027, 5, 15), Date(2027, 7, 24)])
def test_english_plan_keeps_required_notices(day):
    from app.usecases.planning.verify import verify_payload

    for effort in ("easy", "normal", "hard"):
        st = state(day, effort=effort)
        p = plan(st, NOW, fair(day), lang="en")
        ctx = PlanContext.build(D, p.plan_state, NOW, fair(day))
        assert verify_payload(p, ctx) == []
        assert all(t != "None" for t in _texts(p))
        assert [s.activity_id for s in p.slots] == [s.activity_id for s in plan(st, NOW, fair(day)).slots]
