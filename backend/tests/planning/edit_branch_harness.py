"""プランの編集の分岐のテストが共有する、入力の組み立てと、出力を取り出す補助（行程 a〜d の fixture を含む）。"""

import pytest

from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.edit_request import PlanEditOp
from app.usecases.planning.run import edit_apply_ops, edit_dropped, edit_offers, edit_reply_change, edit_spec_offers
from app.usecases.planning.run import plan_edit as pe
from tests.support.edit_engine_inputs import DAY, NOW, run, setup
from tests.support.planning_fakes import fair


def case_registry():
    """テストの本体（case）を名前で集める表と、それに登録する装飾子を返す。"""
    cases = {}

    def case(fn):
        cases[fn.__name__] = fn
        return fn

    return cases, case


def patch_evaluate(mp, fake):
    """evaluate を使う段のすべてで差し替える。"""
    for module in (edit_apply_ops, edit_dropped, edit_offers, edit_reply_change, edit_spec_offers, pe):
        mp.setattr(module, "evaluate", fake)


def turn(shown, text="", lang="ja", previous="", mutate=None):
    t = PlanTurn(
        plan_payload=shown.model_copy(deep=True),
        user_text=text,
        lang=lang,
        now=NOW,
        weather=fair(DAY, now=NOW),
        prev_assistant=previous,
    )
    if mutate:
        mutate(t)
    return t


def _tail(p):
    """枠の時刻・お昼・案の操作（action.value）・日の注意・保存する状態まで含める。"""
    q = p.question
    return dict(
        slots=[
            (s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in p.slots
        ],
        actions=[(o.label, o.action.kind, o.action.value) for o in q.options] if q else None,
        day_checks=[(n.rule_id, n.what) for n in p.day_checks],
        state=p.plan_state.model_dump(mode="json"),
    )


def snap(p, t):
    """返答・状態・失敗の理由・選べる案（turn.edit の options も）・体験と枠の並びを取り出す。"""
    q = p.question
    return dict(
        note=p.change_note,
        status=p.edit_result["status"],
        changed=p.edit_result["changed"],
        applied=p.edit_result["applied"],
        not_applied=[(f["op"], f["reason"]) for f in p.edit_result["not_applied"]],
        options=[o.label for o in q.options] if q else None,
        acts=list(activities(p)),
        edit=(
            t.edit.status,
            t.edit.reason,
            t.edit.text,
            [(label, spec.dumps() if spec else None) for label, spec in t.edit.options],
        ),
        **_tail(p),
    )


def edit(shown, ops, **kw):
    t = turn(shown, **kw)
    return snap(pe.run_plan_edit(ops, t), t)


def op(name, **kw):
    return PlanEditOp(op=name, **kw)


@pytest.fixture(scope="module")
def a():
    """9:00 出発の 3 か所（丸池様・サケの遡上見学・あぽん西浜）にお昼が入った行程。"""
    return run(setup(540))


@pytest.fixture(scope="module")
def b():
    """13:00 出発で 1 か所だけの行程。"""
    return run(setup(780))


@pytest.fixture(scope="module")
def c():
    """15:00 出発で体験が 1 つも入らない行程（no_plan）。"""
    return run(setup(900))


@pytest.fixture(scope="module")
def d():
    """8:00 出発の行程。"""
    return run(setup(480))
