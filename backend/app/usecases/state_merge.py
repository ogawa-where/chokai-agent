"""状態の分割と合成（usecases層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.3）。

PlanState を項目単位で2か所に分けて置く。
  preferences（ユーザー、会話をまたぐ）: interests、dismissed のうち理由が「行ったことがある」（visited）のもの、
                                        prompted_avoid・learned
  plan_snapshots.state（会話ごと）      : それ以外（conditions・weather_mode・pinned・difficulty_cap・
                                        excluded_areas・weather_sig・history、dismissed の残り）
読み出しは最新 snapshot の state を土台に、preferences の項目を上書きする（会話Aのチップで変わった嗜好が
会話Bにも効く）。更新の式（preferences.observe）はそのまま使い、ここは置き場所を分けるだけ。
"""
from __future__ import annotations

from app.schemas.plan import Dismissed, PlanState

# preferences に丸ごと置く項目。dismissed は reason == "visited" のものだけが preferences
PREFERENCE_KEYS = ("interests", "values", "prompted_avoid", "learned")
_VISITED = "visited"


def split_state(state: PlanState) -> tuple[dict, dict]:
    """(prefs, conv) に分ける。どちらも JSON にそのまま入る dict（JSONB で往復する）。"""
    data = state.model_dump(mode="json")
    prefs = {key: data.pop(key) for key in PREFERENCE_KEYS}
    dismissed = data.pop("dismissed")
    prefs["dismissed"] = [d for d in dismissed if d["reason"] == _VISITED]
    data["dismissed"] = [d for d in dismissed if d["reason"] != _VISITED]
    return prefs, data


def merge_state(snapshot_state: dict | None, prefs: dict | None) -> PlanState:
    """snapshot を土台に prefs を上書きして PlanState を作る。両方 None なら既定の PlanState()。

    interests・prompted_avoid は prefs にあれば丸ごと prefs のもの（snapshot の写しは古い）。
    dismissed は snapshot の visited 以外＋prefs の分。同じ id は prefs が勝つ。
    """
    if prefs is None:
        return PlanState() if snapshot_state is None else PlanState.model_validate(snapshot_state)
    data = dict(snapshot_state or {})
    for key in PREFERENCE_KEYS:
        if key in prefs:
            data[key] = prefs[key]
    if "dismissed" in prefs:
        kept = [Dismissed.model_validate(d) for d in prefs["dismissed"]]
        kept_ids = {d.id for d in kept}
        base = [Dismissed.model_validate(d) for d in data.get("dismissed", [])]
        data["dismissed"] = [d for d in base if d.reason != _VISITED and d.id not in kept_ids] + kept
    return PlanState.model_validate(data)


def rebase_preferences(base: dict, mine: dict, latest: dict) -> dict:
    """このターンが変えた嗜好の項目だけを、最新の嗜好（latest）へ当てる。

    base はターンの始めに読んだ嗜好、mine は終わりの嗜好（どちらも split_state の prefs）。項目の単位は、
    interests・values・learned がキー、prompted_avoid が値、dismissed（visited）が id。base と mine で違う項目だけを
    latest に写し（消した項目は消す）、ほかは latest のまま残す。同じ項目を別の保存も変えていたら、このターンの値が勝つ。
    interests・values の mean と n は加算的な学習値に見えるが、足し算の差分にはしない：observe の式は mean を
    [-1, 2] に丸め、ほかにも mean を直接 0 や FOCUS_LOWERED に置く操作・avoid や status の旗の変更があり、
    「差を足す」と、置き直した値や旗を壊すため。項目ごとに片方が勝つ。ただし同じ項目を両方が観測した（どちらも n が
    増えた）ときだけは、観測を足し合わせる（_add_observations）。
    """
    def entries(prefs: dict, key: str) -> dict:
        raw = prefs.get(key) or ([] if key in _LIST_KEYS else {})
        if key == "dismissed":
            return {d["id"]: d for d in raw}
        if key == "prompted_avoid":
            return {tag: tag for tag in raw}
        return dict(raw)

    out: dict = {}
    for key in (*PREFERENCE_KEYS, "dismissed"):
        merged, old, new = entries(latest, key), entries(base, key), entries(mine, key)
        for name in old.keys() | new.keys():
            if name not in new:
                merged.pop(name, None)
            elif old.get(name) != new[name]:
                merged[name] = _add_observations(old.get(name), new[name], merged.get(name))
        out[key] = list(merged.values()) if key in _LIST_KEYS else merged
    return out


def _add_observations(old: dict | None, new: dict, latest: dict | None) -> dict:
    """同じ項目を、このターン（new）と別の保存（latest）が同じ土台（old）から観測したとき、2 つの観測を足し合わせる。

    更新の式（mean ← (mean·n + v·w)/(n + w)、n ← n + w）は mean·n と n が足し算なので、mean·n と n の増分を
    足せば 2 件とも入る。両方の n が増えていないとき（置き直し・旗だけの変更）は、このターンの値をそのまま使う。
    旗（status・avoid など）はこのターンの値。mean は −1〜+2 に収める。
    """
    if not (latest and isinstance(new, dict) and "n" in new):
        return new
    old = old or {"mean": 0.0, "n": 0.0}  # 土台に無かった項目（初期値は mean=0, n=0）
    if not (new["n"] > old.get("n", 0) and latest.get("n", 0) > old.get("n", 0)):
        return new
    n = latest["n"] + new["n"] - old["n"]
    total = latest["mean"] * latest["n"] + new["mean"] * new["n"] - old["mean"] * old["n"]
    return {**new, "n": n, "mean": min(2.0, max(-1.0, total / n))}


_LIST_KEYS = ("prompted_avoid", "dismissed")
