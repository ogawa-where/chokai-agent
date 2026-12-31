"""test_planning_invariants.py と、それを読む試験が共有する部品。"""

from __future__ import annotations


class _Plan:
    """payload の枠から verify_plan 用の組を作り直す（出力そのものを検査する）。"""

    def __init__(self, payload, ctx):
        from app.usecases.planning.core.assemble import Item
        from app.usecases.planning.core.dates import parse_hm
        from app.usecases.planning.core.plan_context import Hit
        from app.usecases.planning.core.templates import T

        self.mode = payload.mode
        self.items = []
        idx = {"morning": 0, "lunch": 1, "afternoon": 2}
        common = {r for n in payload.day_checks for r in (n.rule_id, *n.merged_rule_ids)}
        for s in payload.slots:
            act = ctx.data.activities.get(s.activity_id) if s.activity_id else None
            ids = {r for n in s.notices for r in (n.rule_id, *n.merged_rule_ids)} | common
            hits = [Hit(ctx.data.rules.get(r) or T[r]) for r in sorted(ids)]
            access = [Hit(T["PLAN-ACCESS"])] * len(s.access_notes)
            self.items.append(
                Item(
                    start=idx[s.slot],
                    span=s.span,
                    act=act,
                    hits=hits,
                    access=access,
                    order=s.order_in_slot,
                    begin=parse_hm(s.start),
                    end=parse_hm(s.end),
                    kind="lunch" if s.lunch else s.kind,
                    packed=bool(s.lunch and s.lunch.packed),
                    spot=ctx.data.lunch_spots.get(s.lunch.spot_id) if s.lunch else None,
                    travel=s.travel_minutes,
                    travel_est=s.travel_estimated,
                )
            )
