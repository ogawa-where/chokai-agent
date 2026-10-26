# 計画35 → 計画36 比較

同じ seed=35 の240人（希望条件は維持、別 RNG で出発地を追加）。旧値は移動を含まない指標なので違反率・満足率を直接比較できない。B35 は旧 B-any-1 の聞き取りを現行エンジンで再現し、新指標で往復移動も判定する。

| Flow | 35 問数 | 36 問数 | 35 違反率* | 36 違反率 | 35 満足* | 36 満足 | 35 修正 | 36 修正 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 7.33 | 7.33 | 2.5% | 92.5% | 96.2% | 7.5% | 0.05 | 1.02 |
| B-any-1 | 5.81 | 7.05 | 2.5% | 2.5% | 96.2% | 93.8% | 0.04 | 0.10 |
| B-any-2 | 5.75 | 7.00 | 2.9% | 2.5% | 95.8% | 93.8% | 0.05 | 0.10 |
| B-any-3 | 5.72 | 7.00 | 2.9% | 2.5% | 95.8% | 93.8% | 0.05 | 0.10 |
| B-feasibility-1 | 5.55 | 6.97 | 4.6% | 2.5% | 95.0% | 93.8% | 0.07 | 0.10 |
| B-feasibility-2 | 5.55 | 6.97 | 4.6% | 2.5% | 95.0% | 93.8% | 0.07 | 0.10 |
| B-feasibility-3 | 5.55 | 6.97 | 4.6% | 2.5% | 95.0% | 93.8% | 0.07 | 0.10 |
| B35 | 5.81 | 5.75 | 2.5% | 92.5% | 96.2% | 7.5% | 0.04 | 1.02 |
| C | 3.00 | 3.00 | 61.7% | 95.4% | 38.3% | 4.6% | 0.81 | 2.08 |

B35 と B-any-1 の問数差は stay の追加・custom picker・origin、および移動を考慮した後の VOI 判定差。A/C/B35 は出発地を聞かないため、新指標では移動が希望時間からはみ出す。B の残る違反には未申告の同行者条件等と、30分以内の stay 近似による希望終了超過がある。満足率は価値の一致も要求し、移動を入れると置ける体験が減る。全日程は前日現在として実行し、今日の stay は単体テストで確認する。

以下に全指標・質問別件数・事例。
# 計画36 rule-based simulated intake

seed=35; n=240; runtime=11.0s. No LLM or network. Weather=None; now=visit day−1 20:00 JST.
Start weights 8/9/10/13h=15/45/25/15; end default/15/16h=60/20/20. One child when present; party size=adults+child. Truth effort is never weakened.
C confirms its default start status because the date action resets prompted_time; the value remains None (09:00).
Stay chips match both true endpoints within 30 minutes, otherwise use custom. B35 uses stay_custom/origin markers (old picker; no origin). Origin RNG is separate to preserve plan35 preferences. Fit uses the true origin, rounded five-minute outbound/return travel and the raw preferred departure. All dates are tomorrow, so start_past should remain zero. UI clamps 8h to 9h and end to sunset/17h. B overlapping party attributes: children, then wheelchair, then 75+; only one card. Additional unavailable-focus cards count as questions.
Violations sum unusable activities + activities outside true time + departure/return outside the true window + false no_plan. Travel checks include located lunch rows. The usable-value ceiling remains activity-based, not a search for a complete origin-aware itinerary. Coverage includes no_plan; relative coverage is conditional on a true usable ceiling (all requires all chosen values possible). Satisfaction follows the specified proxy, including impossible-value/no-plan cases.
Correction size counts old activity IDs absent after the correction; means include zero corrections and give-ups. Explanatory corrections test one assumed condition in the otherwise true context. Ties use specified condition order.

| Flow | Questions mean/median | Violation % | Violations mean | Value any/all | Relative any/all | Interest | Satisfied | Corrections | Replaced | Give up | Total turns | Wrong %/mean | Shown %/mean | Silent %/mean | Realistic turns | After-fix corrections | Fix replaced all/fixed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 7.33/7 | 92.5% | 1.30 | 95.0%/67.1% | 98.7%/70.5% | 30.8% | 7.5% | 1.02 | 0.73 | 4.2% | 8.35 | 20.8%/0.21 | 0.0%/0.00 | 20.8%/0.21 | 8.53 | 0.99 | 0.05/0.22 |
| B-any-1 | 7.05/7 | 2.5% | 0.03 | 92.9%/62.5% | 96.1%/65.6% | 30.0% | 93.8% | 0.10 | 0.03 | 3.8% | 7.15 | 60.8%/0.75 | 57.9%/0.69 | 6.2%/0.06 | 7.72 | 0.06 | 0.06/0.10 |
| B-any-2 | 7.00/7 | 2.5% | 0.03 | 92.9%/62.5% | 96.1%/65.6% | 30.2% | 93.8% | 0.10 | 0.03 | 3.8% | 7.10 | 62.1%/0.78 | 59.2%/0.71 | 6.2%/0.06 | 7.68 | 0.06 | 0.07/0.11 |
| B-any-3 | 7.00/7 | 2.5% | 0.03 | 92.9%/62.5% | 96.1%/65.6% | 30.2% | 93.8% | 0.10 | 0.03 | 3.8% | 7.10 | 62.1%/0.78 | 59.2%/0.71 | 6.2%/0.06 | 7.68 | 0.06 | 0.07/0.11 |
| B-feasibility-1 | 6.97/7 | 2.5% | 0.03 | 92.9%/62.5% | 96.1%/65.6% | 30.1% | 93.8% | 0.10 | 0.03 | 3.8% | 7.08 | 62.1%/0.79 | 59.2%/0.72 | 6.2%/0.06 | 7.66 | 0.06 | 0.07/0.12 |
| B-feasibility-2 | 6.97/7 | 2.5% | 0.03 | 92.9%/62.5% | 96.1%/65.6% | 30.1% | 93.8% | 0.10 | 0.03 | 3.8% | 7.08 | 62.1%/0.79 | 59.2%/0.72 | 6.2%/0.06 | 7.66 | 0.06 | 0.07/0.12 |
| B-feasibility-3 | 6.97/7 | 2.5% | 0.03 | 92.9%/62.5% | 96.1%/65.6% | 30.1% | 93.8% | 0.10 | 0.03 | 3.8% | 7.08 | 62.1%/0.79 | 59.2%/0.72 | 6.2%/0.06 | 7.66 | 0.06 | 0.07/0.12 |
| B35 | 5.75/6 | 92.5% | 1.29 | 95.4%/65.4% | 98.7%/68.7% | 31.5% | 7.5% | 1.02 | 0.74 | 3.8% | 6.78 | 57.5%/0.72 | 54.6%/0.66 | 5.8%/0.06 | 7.32 | 0.99 | 0.04/0.07 |
| C | 3.00/3 | 95.4% | 2.58 | 100.0%/74.6% | 99.6%/74.9% | 29.4% | 4.6% | 2.08 | 1.93 | 12.1% | 5.08 | 97.1%/2.64 | 0.0%/0.00 | 97.1%/2.64 | 4.98 | 1.01 | 0.95/0.97 |

Long true window (start ≤ 10:00, end sunset), FIRST B-any-1 plan spare at return (minutes): {"n": 135, "min": 0, "p25": 16.0, "median": 35, "p75": 58.5, "max": 220, "share_ge90": 0.1259259259259259, "offers": 13}
Same personas, unused minutes in the window (window − activities − lunch − travel incl. the return): {"n": 135, "min": 0, "p25": 30.0, "median": 57, "p75": 80.0, "max": 240, "share_ge90": 0.2074074074074074}


Per-question ask counts and custom picker rate: {"A": {"asked": {"visit_date": 240, "start_time": 240, "values": 240, "experience": 266, "party": 240, "has_car": 240, "effort": 228, "youngest": 65, "stay": 0, "origin": 0, "start_past": 0}, "custom_picker_rate": 0}, "B-any-1": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 60, "start_time": 90, "has_car": 4, "start_past": 0}, "custom_picker_rate": 0.375}, "B-any-2": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 52, "start_time": 90, "start_past": 0}, "custom_picker_rate": 0.375}, "B-any-3": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 52, "start_time": 90, "start_past": 0}, "custom_picker_rate": 0.375}, "B-feasibility-1": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 47, "start_time": 90, "start_past": 0}, "custom_picker_rate": 0.375}, "B-feasibility-2": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 47, "start_time": 90, "start_past": 0}, "custom_picker_rate": 0.375}, "B-feasibility-3": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 47, "start_time": 90, "start_past": 0}, "custom_picker_rate": 0.375}, "B35": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 78, "has_car": 6, "stay": 0, "origin": 0, "start_past": 0}, "custom_picker_rate": 0}, "C": {"asked": {"visit_date": 240, "values": 240, "experience": 240, "stay": 0, "origin": 0, "start_past": 0}, "custom_picker_rate": 0}}

Chosen: **B-feasibility-1**. Among variants meeting the constraints, prefer lowest violation rate, then highest satisfaction, then fewest questions. Constraints: satisfied ≥ A−2 percentage points and violations ≤ A+1 point; remaining ties use flow order. Eligible: B-any-1, B-any-2, B-any-3, B-feasibility-1, B-feasibility-2, B-feasibility-3.

## Groups

| Group | Flow | n | Questions | Violations |
|---|---|---:|---:|---:|
| children | A | 65 | 7.92 | 84.6% |
| children | B-any-1 | 65 | 7.89 | 1.5% |
| children | B-any-2 | 65 | 7.83 | 1.5% |
| children | B-any-3 | 65 | 7.83 | 1.5% |
| children | B-feasibility-1 | 65 | 7.80 | 1.5% |
| children | B-feasibility-2 | 65 | 7.80 | 1.5% |
| children | B-feasibility-3 | 65 | 7.80 | 1.5% |
| children | B35 | 65 | 6.43 | 84.6% |
| children | C | 65 | 3.00 | 93.8% |
| older | A | 36 | 7.36 | 91.7% |
| older | B-any-1 | 36 | 6.83 | 5.6% |
| older | B-any-2 | 36 | 6.83 | 5.6% |
| older | B-any-3 | 36 | 6.83 | 5.6% |
| older | B-feasibility-1 | 36 | 6.83 | 5.6% |
| older | B-feasibility-2 | 36 | 6.83 | 5.6% |
| older | B-feasibility-3 | 36 | 6.83 | 5.6% |
| older | B35 | 36 | 5.58 | 91.7% |
| older | C | 36 | 3.00 | 94.4% |
| wheelchair | A | 7 | 7.29 | 100.0% |
| wheelchair | B-any-1 | 7 | 7.14 | 14.3% |
| wheelchair | B-any-2 | 7 | 7.00 | 14.3% |
| wheelchair | B-any-3 | 7 | 7.00 | 14.3% |
| wheelchair | B-feasibility-1 | 7 | 7.00 | 14.3% |
| wheelchair | B-feasibility-2 | 7 | 7.00 | 14.3% |
| wheelchair | B-feasibility-3 | 7 | 7.00 | 14.3% |
| wheelchair | B35 | 7 | 5.57 | 100.0% |
| wheelchair | C | 7 | 3.00 | 100.0% |
| no_car | A | 48 | 7.31 | 93.8% |
| no_car | B-any-1 | 48 | 7.10 | 2.1% |
| no_car | B-any-2 | 48 | 7.00 | 2.1% |
| no_car | B-any-3 | 48 | 7.00 | 2.1% |
| no_car | B-feasibility-1 | 48 | 6.94 | 2.1% |
| no_car | B-feasibility-2 | 48 | 6.94 | 2.1% |
| no_car | B-feasibility-3 | 48 | 6.94 | 2.1% |
| no_car | B35 | 48 | 5.79 | 93.8% |
| no_car | C | 48 | 3.00 | 93.8% |
| solo | A | 37 | 7.30 | 97.3% |
| solo | B-any-1 | 37 | 6.84 | 8.1% |
| solo | B-any-2 | 37 | 6.81 | 8.1% |
| solo | B-any-3 | 37 | 6.81 | 8.1% |
| solo | B-feasibility-1 | 37 | 6.81 | 8.1% |
| solo | B-feasibility-2 | 37 | 6.81 | 8.1% |
| solo | B-feasibility-3 | 37 | 6.81 | 8.1% |
| solo | B35 | 37 | 5.57 | 97.3% |
| solo | C | 37 | 3.00 | 100.0% |
| winter | A | 54 | 7.41 | 85.2% |
| winter | B-any-1 | 54 | 7.20 | 1.9% |
| winter | B-any-2 | 54 | 7.19 | 1.9% |
| winter | B-any-3 | 54 | 7.19 | 1.9% |
| winter | B-feasibility-1 | 54 | 7.13 | 1.9% |
| winter | B-feasibility-2 | 54 | 7.13 | 1.9% |
| winter | B-feasibility-3 | 54 | 7.13 | 1.9% |
| winter | B35 | 54 | 5.80 | 85.2% |
| winter | C | 54 | 3.00 | 88.9% |

Premise mismatch counts unasked conditions differing from truth, even when the plan is usable. Times compare effective UI-clamped windows. Shown means explicitly stated by B’s premise sentence (count, selected party qualifier, car, effort); all other assumptions are silent in prose, though editable in condition pills. Realistic turns = questions + one batch set_conditions turn if any mismatch + remaining usability/value corrections. Fix replaced reports old activity IDs removed, averaged over all personas / only personas needing a fix. Shown and silent rates overlap when both occur. Each session starts with a generic request (empty plan call). B asks values first, as production does; the baseline A/C engine flows ask date first. No date or values are supplied before the first question.

## Wrong premise keys (personas)

- A: shown {}; silent {"effort": 8, "has_75plus": 36, "wheelchair": 7}
- B-any-1: shown {"effort": 97, "has_car": 47, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1, "end_time": 1}
- B-any-2: shown {"effort": 101, "has_car": 48, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1, "end_time": 1}
- B-any-3: shown {"effort": 101, "has_car": 48, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1, "end_time": 1}
- B-feasibility-1: shown {"effort": 104, "has_car": 48, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1, "end_time": 1}
- B-feasibility-2: shown {"effort": 104, "has_car": 48, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1, "end_time": 1}
- B-feasibility-3: shown {"effort": 104, "has_car": 48, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1, "end_time": 1}
- B35: shown {"effort": 89, "has_car": 47, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1}
- C: shown {}; silent {"effort": 132, "start_time": 106, "youngest": 65, "has_car": 48, "party_size": 164, "has_75plus": 36, "end_time": 75, "wheelchair": 7}

## Asked and skipped

- A: asked {"visit_date": 240, "start_time": 240, "values": 240, "experience": 266, "party": 240, "has_car": 240, "effort": 228, "youngest": 65, "stay": 0, "origin": 0, "start_past": 0}; skipped/premises {}
- B-any-1: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 60, "start_time": 90, "has_car": 4, "start_past": 0}; skipped/premises {"premise:has_car": 236, "skip:has_car:same_plan": 236, "premise:effort": 180, "skip:effort:same_plan": 145, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-any-2: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 52, "start_time": 90, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 188, "skip:effort:same_plan": 153, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-any-3: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 52, "start_time": 90, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 188, "skip:effort:same_plan": 153, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-1: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 47, "start_time": 90, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 193, "skip:effort:same_plan": 158, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-2: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 47, "start_time": 90, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 193, "skip:effort:same_plan": 158, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-3: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "youngest": 65, "effort": 47, "start_time": 90, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 193, "skip:effort:same_plan": 158, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B35: asked {"values": 240, "experience": 272, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 78, "has_car": 6, "stay": 0, "origin": 0, "start_past": 0}; skipped/premises {"premise:has_car": 234, "skip:has_car:same_plan": 234, "premise:effort": 162, "skip:effort:same_plan": 127, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- C: asked {"visit_date": 240, "values": 240, "experience": 240, "stay": 0, "origin": 0, "start_past": 0}; skipped/premises {}

## Findings

Selected B saves 0.35 questions/person; first satisfaction changes by +86.25 points and violations by -90.00 points.
Feasibility thresholds are identical: that mode ignores the replacement threshold. Interest is never asked after the shared experience-card step, so these sessions do not measure the interest VOI probe.
The VOI probe varies one condition at a time under current assumptions. A question can look irrelevant before a different hidden condition is disclosed; group results and the misses below expose those interactions.

Selected-B first-plan violations (persona, truth, blocked activity titles):

- 3: {"has_car": false, "youngest": "none", "has_75plus": true, "wheelchair": false, "party_size": 1, "effort": "normal", "start_time": 600, "end_time": null}; blocked=丸池様・牛渡川 周辺散策; outside=[]; false no_plan=False
- 76: {"has_car": true, "youngest": "elementary_low", "has_75plus": false, "wheelchair": true, "party_size": 3, "effort": "normal", "start_time": 600, "end_time": null}; blocked=遊佐町の無料レンタサイクル; outside=[]; false no_plan=False
- 110: {"has_car": true, "youngest": "none", "has_75plus": false, "wheelchair": false, "party_size": 2, "effort": "easy", "start_time": 600, "end_time": 900}; blocked=竜ヶ原湿原 木道周回（祓川）; outside=[]; false no_plan=False
- 166: {"has_car": true, "youngest": "none", "has_75plus": false, "wheelchair": false, "party_size": 1, "effort": "easy", "start_time": 540, "end_time": 960}; blocked=; outside=[]; false no_plan=False
- 185: {"has_car": true, "youngest": "none", "has_75plus": false, "wheelchair": false, "party_size": 4, "effort": "easy", "start_time": 600, "end_time": 900}; blocked=森子大物忌神社・滝沢口登拝道のフットパス; outside=[]; false no_plan=False
- 222: {"has_car": true, "youngest": "none", "has_75plus": true, "wheelchair": false, "party_size": 1, "effort": "normal", "start_time": 600, "end_time": null}; blocked=元滝伏流水 散策, 象潟・九十九島 周遊; outside=[]; false no_plan=False

## Examples

### adults with car summer

{"id": 5, "visit_date": "2027-08-14", "start_time": 600, "end_time": 960, "adults": 3, "party_size": 3, "youngest": "none", "has_75plus": false, "wheelchair": false, "has_car": true, "effort": "easy", "interests": ["snow"], "values": ["move", "rest"], "origin": "here:39.17,140.02"}

- A: questions → [{"key": "visit_date", "text": ["行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-08-14"}}, {"key": "start_time", "text": ["8月14日（土）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 600}, {"key": "end_time", "value": 960}]}}, {"key": "values", "text": "10時から、16時まで、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "move,rest"}}, {"key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0601"}}, {"key": "party", "text": "遊佐町の無料レンタサイクルですね。何人で行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}, {"key": "youngest", "value": "none"}]}}, {"key": "has_car", "text": "大人3人、承知しました。車で行きますか？", "action": {"kind": "set_condition", "key": "has_car", "value": true}}, {"key": "effort", "text": "車ありですね。歩くのはどのくらいがよいですか？", "action": {"kind": "set_condition", "key": "effort", "value": "easy"}}]; first plan → 遊佐町の無料レンタサイクル / 丸池様・牛渡川 周辺散策; corrections → [{"key": "origin", "action": {"kind": "set_condition", "key": "origin", "value": "here:39.17,140.02"}, "replaced": 2, "ids": ["ACT-0106", "ACT-1002"], "fit": {"violations": 0, "blocked": [], "outside": [], "travel_outside": [], "missing_plan": false, "coverage_any": true, "coverage_all": false, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": false, "interest_match": 0.0, "satisfied": true}}]
- B-feasibility-1: questions → [{"key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "move,rest"}}, {"key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0601"}}, {"key": "visit_date", "text": ["遊佐町の無料レンタサイクルですね。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-08-14"}}, {"key": "stay", "text": "8月14日（土）、いいですね。どのくらい過ごしますか？", "action": {"kind": "chip", "chip_id": "stay:custom"}}, {"key": "start_time", "text": ["何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 600}, {"key": "end_time", "value": 960}]}}, {"key": "origin", "text": "10時から、16時までですね。どこから出発しますか？", "action": {"kind": "set_condition", "key": "origin", "value": "here:39.17,140.02"}}, {"key": "party", "text": "現在地からですね。誰と行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}, {"key": "youngest", "value": "none"}]}}]; first plan → 元滝伏流水 散策 / 道の駅象潟「ねむの丘」展望温泉「眺海の湯」; corrections → []
- C: questions → [{"key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-08-14"}}, {"key": "values", "text": "8月14日（土）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "move,rest"}}, {"key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0601"}}]; first plan → 遊佐町の無料レンタサイクル / 丸池様・牛渡川 周辺散策 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"key": "origin", "action": {"kind": "set_condition", "key": "origin", "value": "here:39.17,140.02"}, "replaced": 1, "ids": ["ACT-0601", "ACT-1001"], "fit": {"violations": 3, "blocked": [], "outside": ["ACT-0601"], "travel_outside": ["departure", "return"], "missing_plan": false, "coverage_any": true, "coverage_all": true, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": true, "interest_match": 0.0, "satisfied": false}}, {"key": "start_time", "action": {"kind": "set_condition", "key": "start_time", "value": 600}, "replaced": 2, "ids": ["ACT-0604", "ACT-0701"], "fit": {"violations": 1, "blocked": [], "outside": [], "travel_outside": ["return"], "missing_plan": false, "coverage_any": true, "coverage_all": false, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": false, "interest_match": 0.0, "satisfied": false}}, {"key": "party_size", "action": {"kind": "set_condition", "key": "party_size", "value": 3}, "replaced": 2, "ids": ["ACT-1002", "ACT-0603"], "fit": {"violations": 2, "blocked": [], "outside": ["ACT-0603"], "travel_outside": ["return"], "missing_plan": false, "coverage_any": true, "coverage_all": true, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": true, "interest_match": 0.0, "satisfied": false}}, {"key": "end_time", "action": {"kind": "set_condition", "key": "end_time", "value": 960}, "replaced": 1, "ids": ["ACT-0106", "ACT-1002"], "fit": {"violations": 0, "blocked": [], "outside": [], "travel_outside": [], "missing_plan": false, "coverage_any": true, "coverage_all": false, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": false, "interest_match": 0.0, "satisfied": true}}]
### children preschool

{"id": 1, "visit_date": "2027-02-15", "start_time": 600, "end_time": null, "adults": 1, "party_size": 2, "youngest": "preschool", "has_75plus": false, "wheelchair": false, "has_car": true, "effort": "hard", "interests": ["food"], "values": ["learn", "local"], "origin": "ORG-0002"}

- A: questions → [{"key": "visit_date", "text": ["行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-02-15"}}, {"key": "start_time", "text": ["2月15日（月）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 600}]}}, {"key": "values", "text": "10時から、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "learn,local"}}, {"key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}, {"key": "party", "text": "土田牧場ですね。土田牧場は1時間〜3時間ほどです。何人で行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}]}}, {"key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？", "action": {"kind": "set_condition", "key": "youngest", "value": "preschool"}}, {"key": "has_car", "text": "いちばん下は未就学の子ども、いいですね。車で行きますか？", "action": {"kind": "set_condition", "key": "has_car", "value": true}}]; first plan → 土田牧場 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"key": "origin", "action": {"kind": "set_condition", "key": "origin", "value": "ORG-0002"}, "replaced": 1, "ids": ["ACT-0701"], "fit": {"violations": 0, "blocked": [], "outside": [], "travel_outside": [], "missing_plan": false, "coverage_any": true, "coverage_all": false, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": false, "interest_match": 1.0, "satisfied": true}}]
- B-feasibility-1: questions → [{"key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "learn,local"}}, {"key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}, {"key": "visit_date", "text": ["土田牧場ですね。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-02-15"}}, {"key": "stay", "text": "2月15日（月）、いいですね。土田牧場は1時間〜3時間ほどです。どのくらい過ごしますか？", "action": {"kind": "chip", "chip_id": "stay:from600"}}, {"key": "origin", "text": "10時からですね。どこから出発しますか？", "action": {"kind": "chip", "chip_id": "origin:ORG-0002"}}, {"key": "party", "text": "道の駅鳥海からですね。誰と行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}]}}, {"key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？", "action": {"kind": "set_condition", "key": "youngest", "value": "preschool"}}]; first plan → 土田牧場; corrections → []
- C: questions → [{"key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-02-15"}}, {"key": "values", "text": "2月15日（月）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "learn,local"}}, {"key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}]; first plan → 土田牧場 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"key": "origin", "action": {"kind": "set_condition", "key": "origin", "value": "ORG-0002"}, "replaced": 0, "ids": ["ACT-0701", "ACT-1001"], "fit": {"violations": 2, "blocked": [], "outside": ["ACT-0701"], "travel_outside": ["departure"], "missing_plan": false, "coverage_any": true, "coverage_all": false, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": false, "interest_match": 0.5, "satisfied": false}}, {"key": "start_time", "action": {"kind": "set_condition", "key": "start_time", "value": 600}, "replaced": 1, "ids": ["ACT-0701"], "fit": {"violations": 0, "blocked": [], "outside": [], "travel_outside": [], "missing_plan": false, "coverage_any": true, "coverage_all": false, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": false, "interest_match": 1.0, "satisfied": true}}]
### no car winter

{"id": 2, "visit_date": "2027-01-15", "start_time": 540, "end_time": null, "adults": 3, "party_size": 4, "youngest": "elementary_low", "has_75plus": false, "wheelchair": false, "has_car": false, "effort": "normal", "interests": ["water", "drive_cycle"], "values": ["local", "rest"], "origin": "here:39.22,139.90"}

- A: questions → [{"key": "visit_date", "text": ["行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-01-15"}}, {"key": "start_time", "text": ["1月15日（金）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 540}]}}, {"key": "values", "text": "9時から、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "local,rest"}}, {"key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}, {"key": "party", "text": "土田牧場ですね。土田牧場は1時間〜3時間ほどです。何人で行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}]}}, {"key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？", "action": {"kind": "set_condition", "key": "youngest", "value": "elementary_low"}}, {"key": "has_car", "text": "いちばん下は小学1〜3年生、いいですね。車で行きますか？", "action": {"kind": "set_condition", "key": "has_car", "value": false}}, {"key": "effort", "text": "車なしですね。歩くのはどのくらいがよいですか？", "action": {"kind": "set_condition", "key": "effort", "value": "normal"}}]; first plan → 土田牧場 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"key": "origin", "action": {"kind": "set_condition", "key": "origin", "value": "here:39.22,139.90"}, "replaced": 1, "ids": ["ACT-0701", "ACT-1002"], "fit": {"violations": 0, "blocked": [], "outside": [], "travel_outside": [], "missing_plan": false, "coverage_any": true, "coverage_all": true, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": true, "interest_match": 0.0, "satisfied": true}}]
- B-feasibility-1: questions → [{"key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "local,rest"}}, {"key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}, {"key": "visit_date", "text": ["土田牧場ですね。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-01-15"}}, {"key": "stay", "text": "1月15日（金）、いいですね。土田牧場は1時間〜3時間ほどです。どのくらい過ごしますか？", "action": {"kind": "chip", "chip_id": "stay:full"}}, {"key": "origin", "text": "一日ですね。どこから出発しますか？", "action": {"kind": "set_condition", "key": "origin", "value": "here:39.22,139.90"}}, {"key": "party", "text": "現在地からですね。誰と行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}]}}, {"key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？", "action": {"kind": "set_condition", "key": "youngest", "value": "elementary_low"}}]; first plan → 土田牧場 / 道の駅象潟「ねむの丘」展望温泉「眺海の湯」; corrections → []
- C: questions → [{"key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-01-15"}}, {"key": "values", "text": "1月15日（金）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "local,rest"}}, {"key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}]; first plan → 土田牧場 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"key": "origin", "action": {"kind": "set_condition", "key": "origin", "value": "here:39.22,139.90"}, "replaced": 1, "ids": ["ACT-0701", "ACT-1002"], "fit": {"violations": 0, "blocked": [], "outside": [], "travel_outside": [], "missing_plan": false, "coverage_any": true, "coverage_all": true, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": true, "interest_match": 0.0, "satisfied": true}}]
