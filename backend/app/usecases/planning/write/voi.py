"""質問の価値判定。条件を変えてプランが実質変わるかを決定的に調べる（結果はキャッシュ）。"""

from collections import Counter, OrderedDict

from app.schemas.plan import Interest
from app.usecases.planning.apply import preferences
from app.usecases.planning.core import verify
from app.usecases.planning.core.assemble import Evaluator, is_usable, mode_for
from app.usecases.planning.write import change_notes

VOI_MIN_CHANGED = 1
VOI_MODE = "any"
VOI_MAX_CALLS = 6
RESULT_CACHE = OrderedDict()


def interest_tags(data):
    counts = Counter(
        tag for a in data.activities.values() for tag in (a.primary_tag, a.secondary_tag) if tag is not None
    )
    return sorted(counts, key=lambda tag: (-counts[tag], tag))[:4]


def material(base_ctx, base_res, alt_ctx, alt_res):
    base = [it.act for it in base_res.plan.items if it.act] if base_res.plan else []
    alt = [it.act for it in alt_res.plan.items if it.act] if alt_res.plan else []
    evaluator = Evaluator(alt_ctx)
    for act in base:
        area = alt_ctx.data.site_of(act).area
        if not is_usable(evaluator.all(mode_for(alt_ctx, area))[act.id], alt_ctx):
            return "blocked"
    if bool(base) != bool(alt):
        return "status"
    if VOI_MODE == "feasibility":
        return None
    if len(base) != len(alt):
        return "count"
    if len({a.id for a in base} - {a.id for a in alt}) >= VOI_MIN_CHANGED:
        return "changed"
    return None


def matters(state, key, now, weather, data):
    # 状態・天気・時刻・しきい値が同じなら前回の結果を返す
    cache_key = (
        state.model_dump_json(exclude={"history"}),
        key,
        now.date(),
        change_notes.weather_signature(weather, state.conditions.visit_date.value or now.date()),
        weather.model_dump_json() if weather else None,
        id(data),
        VOI_MODE,
        VOI_MIN_CHANGED,
        VOI_MAX_CALLS,
        # 今日の使える時間は時刻で変わるので、時刻もキーに入れる
        now.hour,
        now.minute,
        now.second,
        now.microsecond,
    )
    if cache_key in RESULT_CACHE:
        RESULT_CACHE.move_to_end(cache_key)
        return RESULT_CACHE[cache_key][1]
    values = {"party_count": (1, 3), "has_car": (False,), "effort": ("easy", "hard"), "interest": interest_tags(data)}[
        key
    ]
    if 1 + len(values) > VOI_MAX_CALLS:
        return True, "cap"
    base = state.model_copy(deep=True)
    if key == "party_count":
        base.conditions.youngest.value = "none"
    preferences.apply_weakest_member(base)
    base_ctx, base_res = verify.assemble_day(base, now, weather, data)
    result = (False, "same_plan")
    for value in values:
        alt = state.model_copy(deep=True)
        if key == "interest":
            alt.interests[value] = Interest(mean=2.0, n=1, status="confirmed")
        else:
            cond = getattr(alt.conditions, "party_size" if key == "party_count" else key)
            cond.value, cond.status = value, "confirmed"
            if key == "party_count":
                alt.conditions.youngest.value = "none"
        preferences.apply_weakest_member(alt)
        alt_ctx, alt_res = verify.assemble_day(alt, now, weather, data)
        reason = material(base_ctx, base_res, alt_ctx, alt_res)
        if reason:
            result = True, reason
            break
    RESULT_CACHE[cache_key] = (data, result)  # data を一緒に持ち、id(data) の再利用による取り違えを防ぐ
    if len(RESULT_CACHE) > 256:
        RESULT_CACHE.popitem(last=False)
    return result
