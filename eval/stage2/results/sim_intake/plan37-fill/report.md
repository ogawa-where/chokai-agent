# 計画35 → 計画36 比較

同じ seed=35 の240人（希望条件は維持、別 RNG で出発地を追加）。旧値は移動を含まない指標なので違反率・満足率を直接比較できない。B35 は旧 B-any-1 の聞き取りを現行エンジンで再現し、新指標で往復移動も判定する。

| Flow | 35 問数 | 36 問数 | 35 違反率* | 36 違反率 | 35 満足* | 36 満足 | 35 修正 | 36 修正 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 7.33 | 7.33 | 2.5% | 91.7% | 96.2% | 8.3% | 0.05 | 1.01 |
| B-any-1 | 5.81 | 7.27 | 2.5% | 2.1% | 96.2% | 94.2% | 0.04 | 0.10 |
| B-any-2 | 5.75 | 7.21 | 2.9% | 2.1% | 95.8% | 94.2% | 0.05 | 0.10 |
| B-any-3 | 5.72 | 7.21 | 2.9% | 2.1% | 95.8% | 94.2% | 0.05 | 0.10 |
| B-feasibility-1 | 5.55 | 7.19 | 4.6% | 2.1% | 95.0% | 94.2% | 0.07 | 0.10 |
| B-feasibility-2 | 5.55 | 7.19 | 4.6% | 2.1% | 95.0% | 94.2% | 0.07 | 0.10 |
| B-feasibility-3 | 5.55 | 7.19 | 4.6% | 2.1% | 95.0% | 94.2% | 0.07 | 0.10 |
| B35 | 5.81 | 5.77 | 2.5% | 91.7% | 96.2% | 8.3% | 0.04 | 1.01 |
| C | 3.00 | 3.00 | 61.7% | 94.6% | 38.3% | 5.4% | 0.81 | 2.06 |

B35 と B-any-1 の問数差は stay の追加・custom picker・origin、および移動を考慮した後の VOI 判定差。A/C/B35 は出発地を聞かないため、新指標では移動が希望時間からはみ出す。B の残る違反には未申告の同行者条件等と、30分以内の stay 近似による希望終了超過がある。満足率は価値の一致も要求し、移動を入れると置ける体験が減る。全日程は前日現在として実行し、今日の stay は単体テストで確認する。

以下に全指標・質問別件数・事例。
# 計画36 rule-based simulated intake

seed=35; n=240; runtime=15.8s. No LLM or network. Weather=None; now=visit day−1 20:00 JST.
Start weights 8/9/10/13h=15/45/25/15; end default/15/16h=60/20/20. One child when present; party size=adults+child. Truth effort is never weakened.
C confirms its default start status because the date action resets prompted_time; the value remains None (09:00).
Stay chips match both true endpoints within 30 minutes, otherwise use custom. B35 uses stay_custom/origin markers (old picker; no origin). Origin RNG is separate to preserve plan35 preferences. Fit uses the true origin, rounded five-minute outbound/return travel and the raw preferred departure. All dates are tomorrow, so start_past should remain zero. UI clamps 8h to 9h and end to sunset/17h. B overlapping party attributes: children, then wheelchair, then 75+; only one card. Additional unavailable-focus cards count as questions.
Violations sum unusable activities + activities outside true time + departure/return outside the true window + false no_plan. Travel checks include located lunch rows. The usable-value ceiling remains activity-based, not a search for a complete origin-aware itinerary. Coverage includes no_plan; relative coverage is conditional on a true usable ceiling (all requires all chosen values possible). Satisfaction follows the specified proxy, including impossible-value/no-plan cases.
Correction size counts old activity IDs absent after the correction; means include zero corrections and give-ups. Explanatory corrections test one assumed condition in the otherwise true context. Ties use specified condition order.

| Flow | Questions mean/median | Violation % | Violations mean | Value any/all | Relative any/all | Interest | Satisfied | Corrections | Replaced | Give up | Total turns | Wrong %/mean | Shown %/mean | Silent %/mean | Realistic turns | After-fix corrections | Fix replaced all/fixed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 7.33/7 | 91.7% | 1.26 | 95.0%/67.5% | 98.7%/70.9% | 31.2% | 8.3% | 1.01 | 0.70 | 4.2% | 8.34 | 20.8%/0.21 | 0.0%/0.00 | 20.8%/0.21 | 8.52 | 0.98 | 0.05/0.24 |
| B-any-1 | 7.27/7 | 2.1% | 0.03 | 92.9%/62.9% | 96.1%/66.1% | 30.2% | 94.2% | 0.10 | 0.03 | 3.8% | 7.36 | 60.8%/0.75 | 57.5%/0.69 | 6.2%/0.06 | 7.94 | 0.06 | 0.06/0.10 |
| B-any-2 | 7.21/7 | 2.1% | 0.03 | 92.9%/62.9% | 96.1%/66.1% | 30.3% | 94.2% | 0.10 | 0.03 | 3.8% | 7.31 | 61.7%/0.78 | 58.8%/0.71 | 6.2%/0.06 | 7.89 | 0.06 | 0.06/0.10 |
| B-any-3 | 7.21/7 | 2.1% | 0.03 | 92.9%/62.9% | 96.1%/66.1% | 30.3% | 94.2% | 0.10 | 0.03 | 3.8% | 7.31 | 61.7%/0.78 | 58.8%/0.71 | 6.2%/0.06 | 7.89 | 0.06 | 0.06/0.10 |
| B-feasibility-1 | 7.19/7 | 2.1% | 0.03 | 92.9%/62.9% | 96.1%/66.1% | 30.1% | 94.2% | 0.10 | 0.03 | 3.8% | 7.28 | 61.7%/0.79 | 58.8%/0.72 | 6.2%/0.06 | 7.87 | 0.06 | 0.07/0.11 |
| B-feasibility-2 | 7.19/7 | 2.1% | 0.03 | 92.9%/62.9% | 96.1%/66.1% | 30.1% | 94.2% | 0.10 | 0.03 | 3.8% | 7.28 | 61.7%/0.79 | 58.8%/0.72 | 6.2%/0.06 | 7.87 | 0.06 | 0.07/0.11 |
| B-feasibility-3 | 7.19/7 | 2.1% | 0.03 | 92.9%/62.9% | 96.1%/66.1% | 30.1% | 94.2% | 0.10 | 0.03 | 3.8% | 7.28 | 61.7%/0.79 | 58.8%/0.72 | 6.2%/0.06 | 7.87 | 0.06 | 0.07/0.11 |
| B35 | 5.77/6 | 91.7% | 1.25 | 95.4%/65.8% | 98.7%/69.2% | 31.9% | 8.3% | 1.01 | 0.69 | 3.8% | 6.78 | 56.7%/0.70 | 53.3%/0.64 | 5.8%/0.06 | 7.32 | 0.98 | 0.04/0.07 |
| C | 3.00/3 | 94.6% | 2.57 | 100.0%/74.6% | 99.6%/74.9% | 29.1% | 5.4% | 2.06 | 1.85 | 11.7% | 5.06 | 97.1%/2.64 | 0.0%/0.00 | 97.1%/2.64 | 4.97 | 1.00 | 0.93/0.95 |

Long true window (start ≤ 10:00, end sunset), FIRST B-any-1 plan spare at return (minutes): {"n": 135, "min": 0, "p25": 19.0, "median": 35, "p75": 60.0, "max": 220, "share_ge90": 0.08148148148148149, "offers": 11}


Per-question ask counts and custom picker rate: {"A": {"asked": {"visit_date": 240, "start_time": 240, "values": 240, "experience": 266, "party": 240, "has_car": 240, "effort": 228, "youngest": 65, "stay": 0, "origin": 0, "start_past": 0}, "custom_picker_rate": 0}, "B-any-1": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 60, "has_car": 6, "start_past": 0}, "custom_picker_rate": 0.5875}, "B-any-2": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 53, "start_past": 0}, "custom_picker_rate": 0.5875}, "B-any-3": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 53, "start_past": 0}, "custom_picker_rate": 0.5875}, "B-feasibility-1": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 47, "start_past": 0}, "custom_picker_rate": 0.5875}, "B-feasibility-2": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 47, "start_past": 0}, "custom_picker_rate": 0.5875}, "B-feasibility-3": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 47, "start_past": 0}, "custom_picker_rate": 0.5875}, "B35": {"asked": {"values": 240, "experience": 272, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 78, "has_car": 10, "stay": 0, "origin": 0, "start_past": 0}, "custom_picker_rate": 0}, "C": {"asked": {"visit_date": 240, "values": 240, "experience": 240, "stay": 0, "origin": 0, "start_past": 0}, "custom_picker_rate": 0}}

Chosen: **B-feasibility-1**. Among variants meeting the constraints, prefer lowest violation rate, then highest satisfaction, then fewest questions. Constraints: satisfied ≥ A−2 percentage points and violations ≤ A+1 point; remaining ties use flow order. Eligible: B-any-1, B-any-2, B-any-3, B-feasibility-1, B-feasibility-2, B-feasibility-3.

## Groups

| Group | Flow | n | Questions | Violations |
|---|---|---:|---:|---:|
| children | A | 65 | 7.92 | 84.6% |
| children | B-any-1 | 65 | 8.03 | 1.5% |
| children | B-any-2 | 65 | 8.00 | 1.5% |
| children | B-any-3 | 65 | 8.00 | 1.5% |
| children | B-feasibility-1 | 65 | 7.95 | 1.5% |
| children | B-feasibility-2 | 65 | 7.95 | 1.5% |
| children | B-feasibility-3 | 65 | 7.95 | 1.5% |
| children | B35 | 65 | 6.48 | 84.6% |
| children | C | 65 | 3.00 | 93.8% |
| older | A | 36 | 7.36 | 91.7% |
| older | B-any-1 | 36 | 7.14 | 5.6% |
| older | B-any-2 | 36 | 7.11 | 5.6% |
| older | B-any-3 | 36 | 7.11 | 5.6% |
| older | B-feasibility-1 | 36 | 7.11 | 5.6% |
| older | B-feasibility-2 | 36 | 7.11 | 5.6% |
| older | B-feasibility-3 | 36 | 7.11 | 5.6% |
| older | B35 | 36 | 5.61 | 91.7% |
| older | C | 36 | 3.00 | 94.4% |
| wheelchair | A | 7 | 7.29 | 100.0% |
| wheelchair | B-any-1 | 7 | 7.57 | 14.3% |
| wheelchair | B-any-2 | 7 | 7.43 | 14.3% |
| wheelchair | B-any-3 | 7 | 7.43 | 14.3% |
| wheelchair | B-feasibility-1 | 7 | 7.43 | 14.3% |
| wheelchair | B-feasibility-2 | 7 | 7.43 | 14.3% |
| wheelchair | B-feasibility-3 | 7 | 7.43 | 14.3% |
| wheelchair | B35 | 7 | 5.57 | 100.0% |
| wheelchair | C | 7 | 3.00 | 100.0% |
| no_car | A | 48 | 7.31 | 93.8% |
| no_car | B-any-1 | 48 | 7.29 | 2.1% |
| no_car | B-any-2 | 48 | 7.21 | 2.1% |
| no_car | B-any-3 | 48 | 7.21 | 2.1% |
| no_car | B-feasibility-1 | 48 | 7.12 | 2.1% |
| no_car | B-feasibility-2 | 48 | 7.12 | 2.1% |
| no_car | B-feasibility-3 | 48 | 7.12 | 2.1% |
| no_car | B35 | 48 | 5.88 | 93.8% |
| no_car | C | 48 | 3.00 | 93.8% |
| solo | A | 37 | 7.30 | 97.3% |
| solo | B-any-1 | 37 | 7.08 | 5.4% |
| solo | B-any-2 | 37 | 7.03 | 5.4% |
| solo | B-any-3 | 37 | 7.03 | 5.4% |
| solo | B-feasibility-1 | 37 | 7.03 | 5.4% |
| solo | B-feasibility-2 | 37 | 7.03 | 5.4% |
| solo | B-feasibility-3 | 37 | 7.03 | 5.4% |
| solo | B35 | 37 | 5.54 | 97.3% |
| solo | C | 37 | 3.00 | 100.0% |
| winter | A | 54 | 7.41 | 85.2% |
| winter | B-any-1 | 54 | 7.37 | 1.9% |
| winter | B-any-2 | 54 | 7.33 | 1.9% |
| winter | B-any-3 | 54 | 7.33 | 1.9% |
| winter | B-feasibility-1 | 54 | 7.28 | 1.9% |
| winter | B-feasibility-2 | 54 | 7.28 | 1.9% |
| winter | B-feasibility-3 | 54 | 7.28 | 1.9% |
| winter | B35 | 54 | 5.87 | 85.2% |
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
- B35: shown {"effort": 88, "has_car": 44, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1}
- C: shown {}; silent {"effort": 132, "start_time": 106, "youngest": 65, "has_car": 48, "party_size": 164, "has_75plus": 36, "end_time": 75, "wheelchair": 7}

## Asked and skipped

- A: asked {"visit_date": 240, "start_time": 240, "values": 240, "experience": 266, "party": 240, "has_car": 240, "effort": 228, "youngest": 65, "stay": 0, "origin": 0, "start_past": 0}; skipped/premises {}
- B-any-1: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 60, "has_car": 6, "start_past": 0}; skipped/premises {"premise:has_car": 234, "skip:has_car:same_plan": 234, "premise:effort": 180, "skip:effort:same_plan": 145, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-any-2: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 53, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 187, "skip:effort:same_plan": 152, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-any-3: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 53, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 187, "skip:effort:same_plan": 152, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-1: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 47, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 193, "skip:effort:same_plan": 158, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-2: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 47, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 193, "skip:effort:same_plan": 158, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-3: asked {"values": 240, "experience": 272, "visit_date": 240, "stay": 240, "origin": 240, "party": 240, "start_time": 141, "youngest": 65, "effort": 47, "start_past": 0}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 193, "skip:effort:same_plan": 158, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B35: asked {"values": 240, "experience": 272, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 78, "has_car": 10, "stay": 0, "origin": 0, "start_past": 0}; skipped/premises {"premise:has_car": 230, "skip:has_car:same_plan": 230, "premise:effort": 162, "skip:effort:same_plan": 127, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- C: asked {"visit_date": 240, "values": 240, "experience": 240, "stay": 0, "origin": 0, "start_past": 0}; skipped/premises {}

## Findings

Selected B saves 0.14 questions/person; first satisfaction changes by +85.83 points and violations by -89.58 points.
Feasibility thresholds are identical: that mode ignores the replacement threshold. Interest is never asked after the shared experience-card step, so these sessions do not measure the interest VOI probe.
The VOI probe varies one condition at a time under current assumptions. A question can look irrelevant before a different hidden condition is disclosed; group results and the misses below expose those interactions.

Selected-B first-plan violations (persona, truth, blocked activity titles):

- 3: {"has_car": false, "youngest": "none", "has_75plus": true, "wheelchair": false, "party_size": 1, "effort": "normal", "start_time": 600, "end_time": null}; blocked=丸池様・牛渡川 周辺散策; outside=[]; false no_plan=False
- 76: {"has_car": true, "youngest": "elementary_low", "has_75plus": false, "wheelchair": true, "party_size": 3, "effort": "normal", "start_time": 600, "end_time": null}; blocked=遊佐町の無料レンタサイクル; outside=[]; false no_plan=False
- 110: {"has_car": true, "youngest": "none", "has_75plus": false, "wheelchair": false, "party_size": 2, "effort": "easy", "start_time": 600, "end_time": 900}; blocked=竜ヶ原湿原 木道周回（祓川）; outside=[]; false no_plan=False
- 185: {"has_car": true, "youngest": "none", "has_75plus": false, "wheelchair": false, "party_size": 4, "effort": "easy", "start_time": 600, "end_time": 900}; blocked=森子大物忌神社・滝沢口登拝道のフットパス; outside=[]; false no_plan=False
- 222: {"has_car": true, "youngest": "none", "has_75plus": true, "wheelchair": false, "party_size": 1, "effort": "normal", "start_time": 600, "end_time": null}; blocked=元滝伏流水 散策, 象潟・九十九島 周遊; outside=[]; false no_plan=False

## Examples

### adults with car summer

{"adults": 3, "effort": "easy", "end_time": 960, "has_75plus": false, "has_car": true, "id": 5, "interests": ["snow"], "origin": "here:39.17,140.02", "party_size": 3, "start_time": 600, "values": ["move", "rest"], "visit_date": "2027-08-14", "wheelchair": false, "youngest": "none"}

- A: questions → [{"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-08-14"}, "key": "visit_date", "text": ["行く日を教えてください。"]}, {"action": {"items": [{"key": "start_time", "value": 600}, {"key": "end_time", "value": 960}], "kind": "set_conditions"}, "key": "start_time", "text": ["8月14日（土）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"]}, {"action": {"key": "values", "kind": "set_condition", "value": "move,rest"}, "key": "values", "text": "10時から、16時まで、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0601"}, "key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}, {"action": {"items": [{"key": "party_size", "value": 3}, {"key": "youngest", "value": "none"}], "kind": "set_conditions"}, "key": "party", "text": "遊佐町の無料レンタサイクルですね。何人で行きますか？"}, {"action": {"key": "has_car", "kind": "set_condition", "value": true}, "key": "has_car", "text": "大人3人、承知しました。車で行きますか？"}, {"action": {"key": "effort", "kind": "set_condition", "value": "easy"}, "key": "effort", "text": "車ありですね。歩くのはどのくらいがよいですか？"}]; first plan → 遊佐町の無料レンタサイクル / 丸池様・牛渡川 周辺散策; corrections → [{"action": {"key": "origin", "kind": "set_condition", "value": "here:39.17,140.02"}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": false, "coverage_any": true, "coverage_relative_all": false, "coverage_relative_any": true, "interest_match": 0.0, "missing_plan": false, "outside": [], "satisfied": true, "travel_outside": [], "violations": 0}, "ids": ["ACT-0106", "ACT-1002"], "key": "origin", "replaced": 2}]
- B-feasibility-1: questions → [{"action": {"key": "values", "kind": "set_condition", "value": "move,rest"}, "key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0601"}, "key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}, {"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-08-14"}, "key": "visit_date", "text": ["遊佐町の無料レンタサイクルですね。行く日を教えてください。"]}, {"action": {"chip_id": "stay:custom", "kind": "chip"}, "key": "stay", "text": "8月14日（土）、いいですね。どのくらい過ごしますか？"}, {"action": {"items": [{"key": "start_time", "value": 600}, {"key": "end_time", "value": 960}], "kind": "set_conditions"}, "key": "start_time", "text": ["何時ごろ出発して、何時ごろまで過ごしますか？"]}, {"action": {"key": "origin", "kind": "set_condition", "value": "here:39.17,140.02"}, "key": "origin", "text": "10時から、16時までですね。どこから出発しますか？"}, {"action": {"items": [{"key": "party_size", "value": 3}, {"key": "youngest", "value": "none"}], "kind": "set_conditions"}, "key": "party", "text": "現在地からですね。誰と行きますか？"}]; first plan → 元滝伏流水 散策 / 道の駅象潟「ねむの丘」展望温泉「眺海の湯」; corrections → []
- C: questions → [{"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-08-14"}, "key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"]}, {"action": {"key": "values", "kind": "set_condition", "value": "move,rest"}, "key": "values", "text": "8月14日（土）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0601"}, "key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}]; first plan → 遊佐町の無料レンタサイクル / 丸池様・牛渡川 周辺散策 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"action": {"key": "origin", "kind": "set_condition", "value": "here:39.17,140.02"}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": true, "coverage_any": true, "coverage_relative_all": true, "coverage_relative_any": true, "interest_match": 0.0, "missing_plan": false, "outside": ["ACT-0601"], "satisfied": false, "travel_outside": ["departure", "return"], "violations": 3}, "ids": ["ACT-0601", "ACT-1001"], "key": "origin", "replaced": 1}, {"action": {"key": "start_time", "kind": "set_condition", "value": 600}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": false, "coverage_any": true, "coverage_relative_all": false, "coverage_relative_any": true, "interest_match": 0.0, "missing_plan": false, "outside": [], "satisfied": false, "travel_outside": ["return"], "violations": 1}, "ids": ["ACT-0604", "ACT-0701"], "key": "start_time", "replaced": 2}, {"action": {"key": "party_size", "kind": "set_condition", "value": 3}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": true, "coverage_any": true, "coverage_relative_all": true, "coverage_relative_any": true, "interest_match": 0.0, "missing_plan": false, "outside": ["ACT-0603"], "satisfied": false, "travel_outside": ["return"], "violations": 2}, "ids": ["ACT-1002", "ACT-0603"], "key": "party_size", "replaced": 2}, {"action": {"key": "end_time", "kind": "set_condition", "value": 960}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": false, "coverage_any": true, "coverage_relative_all": false, "coverage_relative_any": true, "interest_match": 0.0, "missing_plan": false, "outside": [], "satisfied": true, "travel_outside": [], "violations": 0}, "ids": ["ACT-0106", "ACT-1002"], "key": "end_time", "replaced": 1}]
### children preschool

{"adults": 1, "effort": "hard", "end_time": null, "has_75plus": false, "has_car": true, "id": 1, "interests": ["food"], "origin": "ORG-0002", "party_size": 2, "start_time": 600, "values": ["learn", "local"], "visit_date": "2027-02-15", "wheelchair": false, "youngest": "preschool"}

- A: questions → [{"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-02-15"}, "key": "visit_date", "text": ["行く日を教えてください。"]}, {"action": {"items": [{"key": "start_time", "value": 600}], "kind": "set_conditions"}, "key": "start_time", "text": ["2月15日（月）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"]}, {"action": {"key": "values", "kind": "set_condition", "value": "learn,local"}, "key": "values", "text": "10時から、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0701"}, "key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}, {"action": {"items": [{"key": "party_size", "value": 3}], "kind": "set_conditions"}, "key": "party", "text": "土田牧場ですね。土田牧場は1時間〜3時間ほどです。何人で行きますか？"}, {"action": {"key": "youngest", "kind": "set_condition", "value": "preschool"}, "key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？"}, {"action": {"key": "has_car", "kind": "set_condition", "value": true}, "key": "has_car", "text": "いちばん下は未就学の子ども、いいですね。車で行きますか？"}]; first plan → 土田牧場 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"action": {"key": "origin", "kind": "set_condition", "value": "ORG-0002"}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": false, "coverage_any": true, "coverage_relative_all": false, "coverage_relative_any": true, "interest_match": 1.0, "missing_plan": false, "outside": [], "satisfied": true, "travel_outside": [], "violations": 0}, "ids": ["ACT-0701"], "key": "origin", "replaced": 1}]
- B-feasibility-1: questions → [{"action": {"key": "values", "kind": "set_condition", "value": "learn,local"}, "key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0701"}, "key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}, {"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-02-15"}, "key": "visit_date", "text": ["土田牧場ですね。行く日を教えてください。"]}, {"action": {"chip_id": "stay:custom", "kind": "chip"}, "key": "stay", "text": "2月15日（月）、いいですね。土田牧場は1時間〜3時間ほどです。どのくらい過ごしますか？"}, {"action": {"items": [{"key": "start_time", "value": 600}], "kind": "set_conditions"}, "key": "start_time", "text": ["何時ごろ出発して、何時ごろまで過ごしますか？"]}, {"action": {"chip_id": "origin:ORG-0002", "kind": "chip"}, "key": "origin", "text": "10時からですね。どこから出発しますか？"}, {"action": {"items": [{"key": "party_size", "value": 3}], "kind": "set_conditions"}, "key": "party", "text": "道の駅鳥海からですね。誰と行きますか？"}, {"action": {"key": "youngest", "kind": "set_condition", "value": "preschool"}, "key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？"}]; first plan → 土田牧場; corrections → []
- C: questions → [{"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-02-15"}, "key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"]}, {"action": {"key": "values", "kind": "set_condition", "value": "learn,local"}, "key": "values", "text": "2月15日（月）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0701"}, "key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}]; first plan → 土田牧場 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"action": {"key": "origin", "kind": "set_condition", "value": "ORG-0002"}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": false, "coverage_any": true, "coverage_relative_all": false, "coverage_relative_any": true, "interest_match": 0.5, "missing_plan": false, "outside": ["ACT-0701"], "satisfied": false, "travel_outside": ["departure"], "violations": 2}, "ids": ["ACT-0701", "ACT-1001"], "key": "origin", "replaced": 0}, {"action": {"key": "start_time", "kind": "set_condition", "value": 600}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": false, "coverage_any": true, "coverage_relative_all": false, "coverage_relative_any": true, "interest_match": 1.0, "missing_plan": false, "outside": [], "satisfied": true, "travel_outside": [], "violations": 0}, "ids": ["ACT-0701"], "key": "start_time", "replaced": 1}]
### no car winter

{"adults": 3, "effort": "normal", "end_time": null, "has_75plus": false, "has_car": false, "id": 2, "interests": ["water", "drive_cycle"], "origin": "here:39.22,139.90", "party_size": 4, "start_time": 540, "values": ["local", "rest"], "visit_date": "2027-01-15", "wheelchair": false, "youngest": "elementary_low"}

- A: questions → [{"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-01-15"}, "key": "visit_date", "text": ["行く日を教えてください。"]}, {"action": {"items": [{"key": "start_time", "value": 540}], "kind": "set_conditions"}, "key": "start_time", "text": ["1月15日（金）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"]}, {"action": {"key": "values", "kind": "set_condition", "value": "local,rest"}, "key": "values", "text": "9時から、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0701"}, "key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}, {"action": {"items": [{"key": "party_size", "value": 3}], "kind": "set_conditions"}, "key": "party", "text": "土田牧場ですね。土田牧場は1時間〜3時間ほどです。何人で行きますか？"}, {"action": {"key": "youngest", "kind": "set_condition", "value": "elementary_low"}, "key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？"}, {"action": {"key": "has_car", "kind": "set_condition", "value": false}, "key": "has_car", "text": "いちばん下は小学1〜3年生、いいですね。車で行きますか？"}, {"action": {"key": "effort", "kind": "set_condition", "value": "normal"}, "key": "effort", "text": "車なしですね。歩くのはどのくらいがよいですか？"}]; first plan → 土田牧場 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"action": {"key": "origin", "kind": "set_condition", "value": "here:39.22,139.90"}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": true, "coverage_any": true, "coverage_relative_all": true, "coverage_relative_any": true, "interest_match": 0.0, "missing_plan": false, "outside": [], "satisfied": true, "travel_outside": [], "violations": 0}, "ids": ["ACT-0701", "ACT-1002"], "key": "origin", "replaced": 1}]
- B-feasibility-1: questions → [{"action": {"key": "values", "kind": "set_condition", "value": "local,rest"}, "key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0701"}, "key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}, {"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-01-15"}, "key": "visit_date", "text": ["土田牧場ですね。行く日を教えてください。"]}, {"action": {"chip_id": "stay:full", "kind": "chip"}, "key": "stay", "text": "1月15日（金）、いいですね。土田牧場は1時間〜3時間ほどです。どのくらい過ごしますか？"}, {"action": {"key": "origin", "kind": "set_condition", "value": "here:39.22,139.90"}, "key": "origin", "text": "一日ですね。どこから出発しますか？"}, {"action": {"items": [{"key": "party_size", "value": 3}], "kind": "set_conditions"}, "key": "party", "text": "現在地からですね。誰と行きますか？"}, {"action": {"key": "youngest", "kind": "set_condition", "value": "elementary_low"}, "key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？"}]; first plan → 土田牧場 / 道の駅象潟「ねむの丘」展望温泉「眺海の湯」; corrections → []
- C: questions → [{"action": {"key": "visit_date", "kind": "set_condition", "value": "2027-01-15"}, "key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"]}, {"action": {"key": "values", "kind": "set_condition", "value": "local,rest"}, "key": "values", "text": "1月15日（金）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。"}, {"action": {"key": "focus", "kind": "set_condition", "value": "ACT-0701"}, "key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？"}]; first plan → 土田牧場 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"action": {"key": "origin", "kind": "set_condition", "value": "here:39.22,139.90"}, "fit": {"blocked": [], "ceiling_all": true, "ceiling_any": true, "coverage_all": true, "coverage_any": true, "coverage_relative_all": true, "coverage_relative_any": true, "interest_match": 0.0, "missing_plan": false, "outside": [], "satisfied": true, "travel_outside": [], "violations": 0}, "ids": ["ACT-0701", "ACT-1002"], "key": "origin", "replaced": 1}]
