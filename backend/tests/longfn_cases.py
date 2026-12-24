"""長い関数を分けるときの挙動の固定用：シードから入力を作り、出力の全体をハッシュにする。

対象は assemble・verify_plan・build_candidates・decide・plan_thought（状態・天気・言語をシードから決めて流す）、
compute_highlights・repair_deterministic（文の部品をシードで組む）、contextual_reply・rebuild_preferences（表示中のプランに依頼や好みを当てる）。
ハッシュは出力の model_dump 全体（リストは順序込み）を JSON にしたもの。期待値は分ける前（c51c67e8）の実際の出力。
tests/test_longfn_characterization.py が使う。
"""

from __future__ import annotations

import copy
import dataclasses
import datetime as dt
import json
import os
import random
import re
import typing
from pathlib import Path

from planning_fakes import fair, rain, state, unknown, volcano, warning_all
from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import DayShape, Dismissed, InterestTag, Origin, PlanTraceRow
from app.usecases import thought
from app.usecases.answer_check import (
    RegionScope,
    TurnSources,
    check_turn_answer,
    fact_name_groups,
    repair_deterministic,
)
from app.usecases.highlights import compute_highlights
from app.usecases.planning.apply.preferences import observe
from app.usecases.planning.core import verify as V
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.preference_feedback import rebuild_preferences
from app.usecases.planning.run.shown_plan_replies import contextual_reply
from app.usecases.planning.write import experience, situational

D = get_planning_data()
ACTS = sorted(D.activities)
TAGS = list(typing.get_args(InterestTag))
ORIGINS = list(D.origins)
NOW = dt.datetime(2026, 10, 26, 10, tzinfo=JST)


def mkstate(r):
    day = dt.date(2026, 10, 1) + dt.timedelta(days=r.choice([0, 3, 8, 13, 20, 28, 36, 45, 70, 120, 160, 200, 230, 270]))
    st = state(
        day,
        party_size=r.choice([1, 2, 3, 5]),
        start_time=r.choice([420, 480, 540, 600, 720, 780, 840]),
        has_car=r.choice([True, True, False]),
    )
    if r.random() < 0.3:
        st.conditions.effort.value = r.choice(["easy", "hard", "normal"])
        st.conditions.effort.status = r.choice(["confirmed", "inferred"])
    if r.random() < 0.15:
        st.conditions.youngest.value = r.choice(["preschool", "elementary_low", "elementary_high"])
        st.conditions.youngest.status = "confirmed"
    if r.random() < 0.1:
        st.conditions.has_75plus.value = True
        st.conditions.has_75plus.status = "confirmed"
    if r.random() < 0.08:
        st.conditions.wheelchair.value = True
        st.conditions.wheelchair.status = "confirmed"
    if r.random() < 0.06:
        st.conditions.pets.value = True
        st.conditions.pets.status = "confirmed"
    if r.random() < 0.15:
        st.conditions.end_time.value = r.choice([840, 960, 1080, 1200])
        st.conditions.end_time.status = "confirmed"
    for tag in r.sample(TAGS, r.choice([0, 0, 1, 2, 3])):
        observe(st, tag, r.choice([2.0, 1.0, 1.5]), r.choice([1.0, 2.0]), r.choice(["confirmed", "inferred"]))
        if r.random() < 0.3:
            st.interests[tag].evidence = r.choice(
                ["滝を見たい", "hot springs please", "山に登りたい", "温泉", "see a waterfall"]
            )
        if r.random() < 0.15:
            st.interests[tag].avoid = True
        if r.random() < 0.1:
            st.interests[tag].registered = True
    if r.random() < 0.3:
        st.preferences = r.sample(["quiet", "less_walking", "scenery", "local_food", "kids"], r.choice([1, 2]))
    if r.random() < 0.3:
        o = r.choice(ORIGINS)
        st.origin = Origin(kind="station", ref=o.id, label=o.label, lat=o.lat, lon=o.lon)
    if r.random() < 0.15:
        st.weather_mode = r.choice(["rain", "fair"])
    if r.random() < 0.2:
        st.dismissed = [Dismissed(id=a, automatic=r.random() < 0.3) for a in r.sample(ACTS, 2)]
    if r.random() < 0.15:
        st.pinned = {r.choice(["morning", "afternoon"]): r.choice(ACTS)}
    if r.random() < 0.15:
        st.focus = r.choice(ACTS)
    if r.random() < 0.1:
        st.excluded_areas = [r.choice(list(D.areas))]
    if r.random() < 0.15:
        st.peak_first = r.choice([True, False])
    if r.random() < 0.08:
        st.avoid_previous = r.choice([True, False])
    if r.random() < 0.15:
        st.previous_activities = r.sample(ACTS, 3)
    if r.random() < 0.08:
        st.chosen_values = r.sample(sorted(D.value_labels), r.choice([1, 2]))
    if r.random() < 0.08:
        st.difficulty_cap = "L1"
    if r.random() < 0.3:
        d = DayShape()
        if r.random() < 0.3:
            d.include = {
                a: r.choice(["any", "morning", "afternoon", "evening"]) for a in r.sample(ACTS, r.choice([1, 2]))
            }
        if r.random() < 0.25:
            d.want_tags = r.sample(TAGS, r.choice([1, 2]))
        if r.random() < 0.25:
            d.counts = {r.choice(["morning", "afternoon"]): r.choice([0, 1, 2])}
        if r.random() < 0.15:
            d.period_tags = {r.choice(["morning", "afternoon"]): r.choice(TAGS)}
        if r.random() < 0.15:
            d.evening_until = r.choice([1140, 1200, 1290])
        if r.random() < 0.12:
            d.keep_only = r.sample(ACTS, r.choice([1, 2]))
        if r.random() < 0.1:
            d.edit_area = r.choice(list(D.areas))
        if r.random() < 0.1:
            d.addon = r.choice(ACTS)
        if r.random() < 0.1:
            d.pace = r.choice(["slow", "normal", "full"])
        if r.random() < 0.1:
            d.lunch_skip = True
        if r.random() < 0.1:
            d.lunch_position = r.choice(["between", "morning", "afternoon"])
        if r.random() < 0.08:
            d.edit_protected = r.sample(ACTS, 2)
        if r.random() < 0.08:
            d.short_activities = r.sample(ACTS, 2)
        if r.random() < 0.08 and D.lunch_spots:
            d.lunch_spot = r.choice(sorted(D.lunch_spots))
        try:
            st.day = DayShape(**d.model_dump())
        except ValidationError:
            pass
    if r.random() < 0.3:
        st.intake = True
        st.asked = r.sample(
            ["voi", "agentq", "values", "experience", "rain_concern", "has_car", "effort"], r.choice([2, 3, 4])
        ) + ["voi", "agentq"]
    if r.random() < 0.1:
        st.learned = {r.choice(["rain_outdoor", "peak_first", "avoid_previous"]): r.choice([True, False])}
    return st, day


def mkweather(r, day):
    k = r.choice(["fair", "fair", "rain", "warning", "volcano", "volcano4", "unknown", None])
    if k == "fair":
        return fair(day, now=NOW)
    if k == "rain":
        return rain(day, now=NOW)
    if k == "warning":
        return warning_all(
            day, level=r.choice(["warning", "special", "advisory"]), kind=r.choice(["大雨", "暴風", "波浪"]), now=NOW
        )
    if k == "volcano":
        return volcano(day, 2, now=NOW)
    if k == "volcano4":
        return volcano(day, 4, now=NOW)
    if k == "unknown":
        return unknown(day, now=NOW)
    return None


def _plain(o):
    """JSON にできない値（pydantic・dataclass・集合）を読める形にする。それ以外は repr（アドレスは snap で落とす）。"""
    if hasattr(o, "model_dump"):
        return o.model_dump()
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return {f.name: getattr(o, f.name) for f in dataclasses.fields(o)}
    if isinstance(o, (set, frozenset)):
        return sorted(o, key=repr)
    return repr(o)


def snap(x):
    """出力の全体を、保存して比べられる JSON の値（辞書は sort_keys で整列）にする。"""
    text = json.dumps(x, sort_keys=True, default=_plain, ensure_ascii=False)
    return json.loads(re.sub(r" at 0x[0-9a-f]+", "", text))


SNAPSHOT_DIR = Path(__file__).parent / "snapshots"


def check_snapshot(kind, key, got):
    """tests/snapshots/longfn_<kind>.json の保存値と出力の全体を比べる。UPDATE_SNAPSHOT=1 のときだけ書く。"""
    path = SNAPSHOT_DIR / f"longfn_{kind}.json"
    got = snap(got)
    if os.environ.get("UPDATE_SNAPSHOT") == "1":
        saved = json.loads(path.read_text()) if path.exists() else {}
        saved[str(key)] = got
        SNAPSHOT_DIR.mkdir(exist_ok=True)
        path.write_text(json.dumps(saved, sort_keys=True, indent=1, ensure_ascii=False) + "\n")
        return
    assert got == json.loads(path.read_text())[str(key)]


def dump(o):
    if hasattr(o, "model_dump"):
        return o.model_dump()
    return o


def run_case(i):
    """シード i から状態を作って 1 件流し、[種類, 出力全体のハッシュ] を返す。"""
    r = random.Random(i)
    kind = r.choice(["plan", "plan", "plan", "verify", "decide", "cands", "thought"])
    st, day = mkstate(r)
    w = mkweather(r, day)
    lang = r.choice(["ja", "en"])
    if kind == "plan":
        val = plan(st, NOW, w, lang=lang, data=D).model_dump()
    elif kind == "thought":
        p = plan(st, NOW, w, lang=lang, data=D)
        prev = plan(mkstate(random.Random(i + 7))[0], NOW, w, lang=lang, data=D) if r.random() < 0.5 else None
        val = [
            thought.plan_thought(
                p,
                prev,
                [PlanTraceRow(key=k) for k in r.choice([["plan"], ["weather", "plan"], ["weather"]])],
                D,
                lang,
                avoid=r.choice([None, "x"]),
            )
            for _ in range(1)
        ]
    elif kind == "verify":
        ctx, res0 = V.assemble_day(st, NOW, w, D)
        vals = []
        if res0.plan:
            for m in range(8):
                pl = copy.deepcopy(res0.plan)
                for _ in range(r.choice([0, 1, 2, 3])):
                    if not pl.items:
                        break
                    it = r.choice(pl.items)
                    op = r.choice(
                        [
                            "act",
                            "begin",
                            "end",
                            "start",
                            "kind",
                            "packed",
                            "drop",
                            "dup",
                            "mode",
                            "area",
                            "span",
                            "hits",
                            "access",
                        ]
                    )
                    if op == "act" and it.act:
                        it.act = D.activities[r.choice(ACTS)]
                    elif op == "begin" and it.begin is not None:
                        it.begin += r.choice([-90, -30, 30, 120, 400])
                    elif op == "end" and it.end is not None:
                        it.end += r.choice([-90, -30, 30, 120, 400])
                    elif op == "start":
                        it.start = r.choice([0, 1, 2])
                    elif op == "kind":
                        it.kind = r.choice(["lunch", "free", "activity"])
                    elif op == "packed":
                        it.packed = not it.packed
                    elif op == "drop":
                        pl.items.remove(it)
                    elif op == "dup":
                        pl.items.append(copy.deepcopy(it))
                    elif op == "mode":
                        pl.mode = "rain" if pl.mode == "fair" else "fair"
                    elif op == "area":
                        pl.area = r.choice(list(D.areas))
                    elif op == "span":
                        it.span = r.choice([1, 2, 3])
                    elif op == "hits":
                        it.hits = []
                    elif op == "access":
                        it.access = []
                for c2 in range(2):
                    ctx2 = ctx
                    if c2:
                        st2, _ = mkstate(random.Random(i * 31 + m))
                        st2.conditions.visit_date.value = day
                        st2.conditions.visit_date.status = "confirmed"
                        ctx2 = PlanContext.build(D, st2, NOW, mkweather(random.Random(i * 17 + m), day))
                    try:
                        vals.append(V.verify_plan(pl, ctx2))
                    except Exception as e:  # noqa: BLE001 - 壊した組が投げる例外も出力として固定する
                        vals.append("EXC " + type(e).__name__ + str(e)[:60])
        val = [vals, res0.plan is not None]
    elif kind == "decide":
        val = dump(
            experience.decide(
                st,
                NOW,
                w,
                D,
                lang,
                area=r.choice([None, None, "chokai_south"] if False else [None, None] + list(D.areas)[:2]),
                place_label=r.choice([None, "象潟"]),
                exclude=r.choice([None, None, set(r.sample(ACTS, 5))]),
            )
        )
    else:
        ctx = PlanContext.build(D, st, NOW, w)
        cands = situational.build_candidates(st, ctx, lang)
        val = [dump(c) for c in cands]
        st2 = copy.deepcopy(st)
        nq = situational.next_question(st2, ctx, lang)
        val = [val, dump(nq[0]) if nq else None, [dump(c) for c in nq[1]] if nq else None, dump(st2)]
    return [kind, val]


G = fact_name_groups(D)
FACT = [
    "入場料は大人500円です。",
    "営業時間は9:00〜17:00です。",
    "電話は0234-72-5886です。",
    "駐車場は約50台です。",
    "予約は不要です。",
    "予約が必要です。",
    "車で約30分かかります。",
    "7月〜9月が見ごろです。",
    "冬季閉鎖があります。",
    "Adults pay 500 yen.",
    "It is open 9:00-17:00.",
    "There are 50 parking spaces.",
    "No reservation is required.",
    "You can walk about 20 minutes.",
    "Best in early July to late September.",
    "free of charge です。",
    "無料で入れます。",
    "**500円**（大人）です。",
    "料金は500円（税込、子ども300円）です。",
    "- 営業時間は9時〜17時です。",
    "1. 駐車場は50台です。",
    "予約制です※要確認",
    "Open 9:00 — note: seasonal.",
    "滝の小屋の定員は30名です。",
]
OTHER = [
    "確認できませんでした。",
    "ナレッジには記載がありません。",
    "注意してください。",
    "I don't know.",
    "鳥海山は美しい山です。",
    "ここは静かです。",
    "クマに注意してください。",
    "最新情報をご確認ください。",
    "[リンク](http://x.y/z)を見てください。",
    "（出典: 05_歴史文化観光.md）",
    "（Source: doc.md）",
    "「500円」とあります。",
    "**つ",
    "（括弧が閉じない",
    "閉じだけ）です。",
    "はい、あります。",
    "ありません。",
    "Yes, there is a toilet.",
    "The area is lovely.",
    "岩木山は対象外です。",
    "ご案内が専門外です。",
]
PLAN = [
    "3件組みました。",
    "I planned three stops.",
    "Added Mototaki Falls.",
    "Got it — Removed the museum.",
    "ですね。",
    "のですね。",
    "温泉を入れました。",
    "ランチを外しました。",
    "絞ってみました。",
    "雨の日向けに替えました。",
]
USERS = [
    "予約は必要？",
    "料金はいくら？",
    "営業時間は？",
    "電話番号は",
    "アクセスは",
    "駐車場は？",
    "いつ行ける？",
    "トイレはある？",
    "どんなところ？",
    "How much is it?",
    "What time does it open?",
    "Is there parking?",
    "Do I need a reservation?",
    "Tell me about it",
    "hi",
    "予約と料金",
    "冬も開いている？",
]
TOOLS = [
    "入場料 大人500円 営業時間 9:00〜17:00 電話 0234-72-5886 駐車場 50台 予約不要 7月〜9月 車で30分",
    "{}",
    "Adults 500 yen open 9:00-17:00 free parking 50 spaces no reservation required",
    "予約が必要です",
    "reservation required",
    "滝の小屋 定員30名 予約 0234-72-5886",
    "冬季閉鎖 4月〜11月",
    "",
]


def run_text_case(i):
    """シード i の文章（強調の対象・直す前の本文）を作って流し、[種類, 出力のハッシュ] を返す。"""
    r = random.Random(1000003 + i)
    if r.random() < 0.55:
        parts = [r.choice(FACT + OTHER + (PLAN if r.random() < 0.4 else [])) for _ in range(r.choice([1, 2, 3, 4, 6]))]
        sep = r.choice(["", "", "\n", " ", "\n\n"])
        text = sep.join(parts)
        kw = dict(
            lang=r.choice(["ja", "en"]),
            tool_texts=[r.choice(TOOLS) for _ in range(r.choice([0, 1, 1, 2]))],
            exclude_from=r.choice([None, None, None, 0, len(text) // 2, len(text), len(text) + 5, -1]),
            plan_mode=r.random() < 0.3,
        )
        if kw["plan_mode"]:
            pl = r.choice(
                [
                    None,
                    {"status": "ok"},
                    {"status": "ok", "change_note": r.choice(PLAN)},
                    {"status": "ok", "theme": {"text": r.choice(PLAN + FACT)}},
                    {"status": "need_date"},
                    {"status": "ok", "suggest_new_conversation": True},
                    {"status": "ok", "change_note": parts[0]},
                ]
            )
            kw["plan_payload"] = pl
        val = ["hl", compute_highlights(text, r.choice(USERS) + r.choice(["", "と時間"]), **kw)]
    else:
        n = r.choice([1, 2, 3, 4])
        SENT = [
            "滝の小屋には約30名まで泊まれます。",
            "滝の小屋の定員は30名です。",
            "予約は0234-99-9999です。",
            "管理棟（0184-00-0000）に管理人がいます。",
            "滝の小屋は40人まで泊まれます。",
            "近くの大平山荘も便利です。",
            "冬でも安全です。",
            "必ず登れます。",
            "救助は無料です。",
            "岩木山は青森県にある山です。",
            "岩木山はナレッジの対象外です。",
            "岩木山（秋田県北西部）は、鳥海国定公園の対象外です。",
            "同山は標高1625mの火山です。",
            "山麓のプログラムも、レベル3以上では中止の方向です。",
            "獅子ヶ鼻湿原はレベル2でも行けます。",
            "酒田警察署（0234-72-5882）へ連絡してください。",
            "119番は酒田地区消防本部につながります。",
            "コテージ村は通年営業です。",
            "遊佐町は山形県です。",
            "乗合タクシーが利用できます。",
            "そのため、行けます。",
            "ただし、冬は通れません。",
            "利用できます。",
            "Hello. It is safe.",
            "最新情報をご確認ください。",
            "確認ください。",
            "元滝伏流水は岩木山の近くです。",
            "月山の近くにあります。",
        ]
        text = "".join(r.choice(SENT) + r.choice(["", "", "\n", "\n\n"]) for _ in range(n + r.choice([0, 1, 2])))
        user = r.choice(
            [
                "滝の小屋に泊まりたい",
                "岩木山に登るプランを作って",
                "噴火警戒レベル3のときは？",
                "園内で怪我をしたら？",
                "酒田で救助を呼びたい",
                "月山と元滝伏流水に行きたい",
                "コテージ村はいつ営業？",
            ]
        )
        tools = r.choice(
            [
                '{"hits":[{"chunk_text":"| 滝の小屋 | 定員30名 | 予約 0234-72-5886 | 湯ノ台口 |"}]}',
                "{}",
                "コテージ・キャンプ場とも通年営業",
                "| 4 | 高齢者等避難 | 山麓プログラムも**中止** |\n獅子ヶ鼻湿原はレベル3以上は即時退避",
                "山形県 酒田警察署 0234-72-5882 秋田県 にかほ 090-8202-2787 119番 消防",
            ]
        )
        reg = r.choice([None, None, RegionScope("秋田県", ("丸池様",)), RegionScope("山形県")])
        src = TurnSources(
            tool_texts=[tools],
            user_text=user,
            history_text=r.choice(["", "大平山荘は休業"]),
            region=reg,
            foothill_stop_level=r.choice([None, 4]),
        )
        chk = check_turn_answer(text, src, name_groups=G)
        fixed, unres = repair_deterministic(text, chk, src, name_groups=G)
        val = [
            "rp",
            fixed,
            [(v.kind, v.span, v.sentence) for v in unres],
            [(v.kind, v.span, v.sentence) for v in chk.violations],
        ]
    return [val[0], val]


TEXTS = [
    "お昼は子どもが食べられるとこがいい",
    "ごはんやすいとこ",
    "ok and lunch somewhere kids like",
    "cheap lunch please",
    "座って食べられる店がいい",
    "雨でも子どもが飽きないとこにしたい",
    "somewhere kids can play even in the rain",
    "もっと早く終わりたい",
    "ok back to the plan, can we finish earlier",
    "早めに帰りたい",
    "wrap up a bit earlier",
    "早く帰りたい 15時に",
    "子どもと雨",
    "hello",
]


def run_reply_case(i):
    """シード i で表示中のプランに依頼文（お昼・雨と子ども・早く帰る）か好みを当て、[種類, 出力のハッシュ] を返す。"""
    r = random.Random(7000003 + i)
    kind = r.choice(["ctx", "ctx", "pref"])
    st, day = mkstate(r)
    st.intake = False
    w = mkweather(r, day)
    lang = r.choice(["ja", "en"])
    if kind == "ctx" and r.random() < 0.5:
        st.conditions.youngest.value = "preschool"
        st.conditions.youngest.status = "confirmed"
    if r.random() < 0.3:
        st.weather_mode = r.choice(["rain", "fair"])
    shown = plan(st, NOW, w, lang=lang, data=D)
    if shown.status != "ok":
        return [kind, "skip"]
    turn = PlanTurn(plan_payload=shown, user_text=r.choice(TEXTS), lang=lang, now=NOW, weather=w, prev_assistant="")
    if kind == "ctx":
        v = contextual_reply(turn)
        val = v.model_dump() if v is not None else None
    else:
        keys = r.sample(["quiet", "less_walking", "scenery", "local_food", "kids"], r.choice([1, 1, 2, 3]))
        v = rebuild_preferences(turn, keys, D)
        val = [v.model_dump(), len(turn.payloads), turn.payloads[-1] is v]
    return [kind, val]


def repeat_question_case(i, learned, lang):
    """前回と同じ場所を避けるかの問い（learned は前回の答え）。戻りは候補の model_dump のリスト。"""
    r = random.Random(i)
    st, day = mkstate(r)
    w = mkweather(r, day)
    plan_lang = r.choice(["ja", "en"])
    shown = plan(st, NOW, w, lang=plan_lang, data=D)
    acts = [s.activity_id for s in shown.slots if s.activity_id]
    st = st.model_copy(deep=True)
    st.intake, st.asked = True, ["voi", "agentq"]
    st.previous_activities, st.learned, st.avoid_previous = acts[:2], {"avoid_previous": learned}, None
    ctx = PlanContext.build(D, st, NOW, w)
    return [c.model_dump() for c in situational.build_candidates(st, ctx, lang)]


def three_liked_tags_case(i, lang):
    """関心が 3 つ以上あり、選んだ価値もあるときの体験の札（decide の戻りの model_dump）。"""
    r = random.Random(i)
    st, day = mkstate(r)
    w = mkweather(r, day)
    r.choice(["ja", "en"])
    plan(st, NOW, w, lang=lang, data=D)
    st = st.model_copy(deep=True)
    for tag in r.sample(TAGS, 3):
        observe(st, tag, 2.0, 1.0, "confirmed")
    st.chosen_values = r.sample(sorted(D.value_labels), 1)
    got = experience.decide(st, NOW, w, D, lang, area=None, place_label=None)
    return {
        "kind": got.kind,
        "question": got.question.model_dump() if got.question else None,
        "liked": got.liked,
        "season_out": got.season_out,
        "option_ids": got.option_ids,
    }


def thought_with_focus_case(i, lang):
    """体験カードで中心の体験を選んで組んだプランの考えの文（実際の流れ：選んだ体験は pinned に移る）。"""
    r = random.Random(i)
    st, day = mkstate(r)
    w = mkweather(r, day)
    shown = plan(st, NOW, w, lang="ja", data=D)
    acts = [s.activity_id for s in shown.slots if s.activity_id]
    st = shown.plan_state.model_copy(deep=True)
    st.focus = acts[0]
    chosen = plan(st, NOW, w, lang=lang, data=D)
    return thought.plan_thought(chosen, None, [PlanTraceRow(key="plan")], D, lang)
