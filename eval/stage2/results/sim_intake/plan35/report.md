# 計画35 rule-based simulated intake

seed=35; n=240; runtime=14.9s. No LLM or network. Weather=None; now=visit day−1 20:00 JST.
Start weights 8/9/10/13h=15/45/25/15; end default/15/16h=60/20/20. One child when present; party size=adults+child. Truth effort is never weakened.
C confirms its default start status because the date action resets prompted_time; the value remains None (09:00).
UI clamps 8h to 9h and end to sunset/17h. B overlapping party attributes: children, then wheelchair, then 75+; only one card. Additional unavailable-focus cards count as questions.
Violations sum unusable activities + activities outside true time + false no_plan. Coverage includes no_plan; relative coverage is conditional on a true usable ceiling (all requires all chosen values possible). Satisfaction follows the specified proxy, including impossible-value/no-plan cases.
Correction size counts old activity IDs absent after the correction; means include zero corrections and give-ups. Explanatory corrections test one assumed condition in the otherwise true context. Ties use specified condition order.

| Flow | Questions mean/median | Violation % | Violations mean | Value any/all | Relative any/all | Interest | Satisfied | Corrections | Replaced | Give up | Total turns | Wrong %/mean | Shown %/mean | Silent %/mean | Realistic turns | After-fix corrections | Fix replaced all/fixed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 7.33/7 | 2.5% | 0.03 | 95.0%/66.2% | 98.7%/69.6% | 32.5% | 96.2% | 0.05 | 0.04 | 1.7% | 7.38 | 20.8%/0.21 | 0.0%/0.00 | 20.8%/0.21 | 7.56 | 0.02 | 0.05/0.24 |
| B-any-1 | 5.81/6 | 2.5% | 0.03 | 95.4%/65.0% | 98.7%/68.3% | 34.0% | 96.2% | 0.04 | 0.05 | 1.2% | 5.85 | 56.7%/0.70 | 53.8%/0.64 | 5.8%/0.06 | 6.40 | 0.02 | 0.06/0.11 |
| B-any-2 | 5.75/6 | 2.9% | 0.03 | 95.4%/65.4% | 98.7%/68.7% | 33.8% | 95.8% | 0.05 | 0.05 | 1.2% | 5.80 | 57.5%/0.72 | 55.0%/0.66 | 5.8%/0.06 | 6.34 | 0.02 | 0.07/0.13 |
| B-any-3 | 5.72/6 | 2.9% | 0.03 | 95.4%/65.4% | 98.7%/68.7% | 34.0% | 95.8% | 0.05 | 0.05 | 1.2% | 5.76 | 58.3%/0.72 | 55.8%/0.67 | 5.8%/0.06 | 6.32 | 0.02 | 0.08/0.14 |
| B-feasibility-1 | 5.55/5 | 4.6% | 0.05 | 96.2%/66.7% | 99.6%/70.0% | 34.4% | 95.0% | 0.07 | 0.09 | 1.7% | 5.62 | 63.3%/0.80 | 60.8%/0.74 | 5.8%/0.06 | 6.20 | 0.02 | 0.11/0.18 |
| B-feasibility-2 | 5.55/5 | 4.6% | 0.05 | 96.2%/66.7% | 99.6%/70.0% | 34.4% | 95.0% | 0.07 | 0.09 | 1.7% | 5.62 | 63.3%/0.80 | 60.8%/0.74 | 5.8%/0.06 | 6.20 | 0.02 | 0.11/0.18 |
| B-feasibility-3 | 5.55/5 | 4.6% | 0.05 | 96.2%/66.7% | 99.6%/70.0% | 34.4% | 95.0% | 0.07 | 0.09 | 1.7% | 5.62 | 63.3%/0.80 | 60.8%/0.74 | 5.8%/0.06 | 6.20 | 0.02 | 0.11/0.18 |
| C | 3.00/3 | 61.7% | 1.01 | 100.0%/73.3% | 99.6%/73.6% | 32.3% | 38.3% | 0.81 | 0.75 | 2.1% | 3.81 | 97.1%/2.64 | 0.0%/0.00 | 97.1%/2.64 | 4.00 | 0.03 | 0.62/0.64 |

Chosen: **B-any-1**. Among variants meeting the constraints, prefer lowest violation rate, then highest satisfaction, then fewest questions. Constraints: satisfied ≥ A−2 percentage points and violations ≤ A+1 point; remaining ties use flow order. Eligible: B-any-1, B-any-2, B-any-3.

## Groups

| Group | Flow | n | Questions | Violations |
|---|---|---:|---:|---:|
| children | A | 65 | 7.92 | 1.5% |
| children | B-any-1 | 65 | 6.54 | 3.1% |
| children | B-any-2 | 65 | 6.46 | 4.6% |
| children | B-any-3 | 65 | 6.40 | 4.6% |
| children | B-feasibility-1 | 65 | 6.26 | 6.2% |
| children | B-feasibility-2 | 65 | 6.26 | 6.2% |
| children | B-feasibility-3 | 65 | 6.26 | 6.2% |
| children | C | 65 | 3.00 | 56.9% |
| older | A | 36 | 7.36 | 0.0% |
| older | B-any-1 | 36 | 5.69 | 5.6% |
| older | B-any-2 | 36 | 5.61 | 5.6% |
| older | B-any-3 | 36 | 5.58 | 5.6% |
| older | B-feasibility-1 | 36 | 5.53 | 5.6% |
| older | B-feasibility-2 | 36 | 5.53 | 5.6% |
| older | B-feasibility-3 | 36 | 5.53 | 5.6% |
| older | C | 36 | 3.00 | 69.4% |
| wheelchair | A | 7 | 7.29 | 85.7% |
| wheelchair | B-any-1 | 7 | 5.57 | 14.3% |
| wheelchair | B-any-2 | 7 | 5.57 | 14.3% |
| wheelchair | B-any-3 | 7 | 5.57 | 14.3% |
| wheelchair | B-feasibility-1 | 7 | 5.57 | 14.3% |
| wheelchair | B-feasibility-2 | 7 | 5.57 | 14.3% |
| wheelchair | B-feasibility-3 | 7 | 5.57 | 14.3% |
| wheelchair | C | 7 | 3.00 | 100.0% |
| no_car | A | 48 | 7.31 | 2.1% |
| no_car | B-any-1 | 48 | 5.96 | 0.0% |
| no_car | B-any-2 | 48 | 5.85 | 0.0% |
| no_car | B-any-3 | 48 | 5.81 | 0.0% |
| no_car | B-feasibility-1 | 48 | 5.54 | 0.0% |
| no_car | B-feasibility-2 | 48 | 5.54 | 0.0% |
| no_car | B-feasibility-3 | 48 | 5.54 | 0.0% |
| no_car | C | 48 | 3.00 | 60.4% |
| solo | A | 37 | 7.30 | 0.0% |
| solo | B-any-1 | 37 | 5.49 | 5.4% |
| solo | B-any-2 | 37 | 5.49 | 5.4% |
| solo | B-any-3 | 37 | 5.49 | 5.4% |
| solo | B-feasibility-1 | 37 | 5.43 | 5.4% |
| solo | B-feasibility-2 | 37 | 5.43 | 5.4% |
| solo | B-feasibility-3 | 37 | 5.43 | 5.4% |
| solo | C | 37 | 3.00 | 78.4% |
| winter | A | 54 | 7.41 | 3.7% |
| winter | B-any-1 | 54 | 5.91 | 0.0% |
| winter | B-any-2 | 54 | 5.78 | 0.0% |
| winter | B-any-3 | 54 | 5.76 | 0.0% |
| winter | B-feasibility-1 | 54 | 5.67 | 0.0% |
| winter | B-feasibility-2 | 54 | 5.67 | 0.0% |
| winter | B-feasibility-3 | 54 | 5.67 | 0.0% |
| winter | C | 54 | 3.00 | 53.7% |

Premise mismatch counts unasked conditions differing from truth, even when the plan is usable. Times compare effective UI-clamped windows. Shown means explicitly stated by B’s premise sentence (count, selected party qualifier, car, effort); all other assumptions are silent in prose, though editable in condition pills. Realistic turns = questions + one batch set_conditions turn if any mismatch + remaining usability/value corrections. Fix replaced reports old activity IDs removed, averaged over all personas / only personas needing a fix. Shown and silent rates overlap when both occur. Each session starts with a generic request (empty plan call). B asks values first, as production does; the baseline A/C engine flows ask date first. No date or values are supplied before the first question.

## Wrong premise keys (personas)

- A: shown {}; silent {"effort": 8, "has_75plus": 36, "wheelchair": 7}
- B-any-1: shown {"effort": 91, "has_car": 40, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1}
- B-any-2: shown {"effort": 93, "has_car": 43, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1}
- B-any-3: shown {"effort": 93, "has_car": 45, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1}
- B-feasibility-1: shown {"effort": 107, "has_car": 48, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1}
- B-feasibility-2: shown {"effort": 107, "has_car": 48, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1}
- B-feasibility-3: shown {"effort": 107, "has_car": 48, "party_size": 22}; silent {"has_75plus": 13, "wheelchair": 1}
- C: shown {}; silent {"effort": 132, "start_time": 106, "youngest": 65, "has_car": 48, "party_size": 164, "has_75plus": 36, "end_time": 75, "wheelchair": 7}

## Asked and skipped

- A: asked {"visit_date": 240, "start_time": 240, "values": 240, "experience": 266, "party": 240, "has_car": 240, "effort": 228, "youngest": 65}; skipped/premises {}
- B-any-1: asked {"values": 240, "experience": 268, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 77, "has_car": 25}; skipped/premises {"premise:has_car": 215, "skip:has_car:same_plan": 215, "premise:effort": 163, "skip:effort:same_plan": 128, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-any-2: asked {"values": 240, "experience": 267, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 74, "has_car": 14}; skipped/premises {"premise:has_car": 226, "skip:has_car:same_plan": 226, "premise:effort": 166, "skip:effort:same_plan": 131, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-any-3: asked {"values": 240, "experience": 267, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 74, "has_car": 6}; skipped/premises {"premise:has_car": 234, "skip:has_car:same_plan": 234, "premise:effort": 166, "skip:effort:same_plan": 131, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-1: asked {"values": 240, "experience": 263, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 44}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 196, "skip:effort:same_plan": 161, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-2: asked {"values": 240, "experience": 263, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 44}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 196, "skip:effort:same_plan": 161, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- B-feasibility-3: asked {"values": 240, "experience": 263, "visit_date": 240, "start_time": 240, "party": 240, "youngest": 65, "effort": 44}; skipped/premises {"premise:has_car": 240, "skip:has_car:same_plan": 240, "premise:effort": 196, "skip:effort:same_plan": 161, "skip:effort:weakest_member": 35, "premise:party_count": 29}
- C: asked {"visit_date": 240, "values": 240, "experience": 240}; skipped/premises {}

## Findings

Selected B saves 1.52 questions/person; first satisfaction changes by +0.00 points and violations by +0.00 points.
Feasibility thresholds are identical: that mode ignores the replacement threshold. Interest is never asked after the shared experience-card step, so these sessions do not measure the interest VOI probe.
The VOI probe varies one condition at a time under current assumptions. A question can look irrelevant before a different hidden condition is disclosed; group results and the misses below expose those interactions.

Selected-B first-plan violations (persona, truth, blocked activity titles):

- 9: {"has_car": true, "youngest": "junior_high_plus", "has_75plus": true, "wheelchair": false, "party_size": 3, "effort": "easy", "start_time": 540, "end_time": null}; blocked=森子大物忌神社・滝沢口登拝道のフットパス; outside=[]; false no_plan=False
- 76: {"has_car": true, "youngest": "elementary_low", "has_75plus": false, "wheelchair": true, "party_size": 3, "effort": "normal", "start_time": 600, "end_time": null}; blocked=丸池様・牛渡川 周辺散策; outside=[]; false no_plan=False
- 145: {"has_car": true, "youngest": "none", "has_75plus": false, "wheelchair": false, "party_size": 4, "effort": "easy", "start_time": 540, "end_time": null}; blocked=森子大物忌神社・滝沢口登拝道のフットパス; outside=[]; false no_plan=False
- 199: {"has_car": true, "youngest": "none", "has_75plus": false, "wheelchair": false, "party_size": 1, "effort": "easy", "start_time": 600, "end_time": null}; blocked=森子大物忌神社・滝沢口登拝道のフットパス; outside=[]; false no_plan=False
- 222: {"has_car": true, "youngest": "none", "has_75plus": true, "wheelchair": false, "party_size": 1, "effort": "normal", "start_time": 600, "end_time": null}; blocked=元滝伏流水 散策, 象潟・九十九島 周遊; outside=[]; false no_plan=False
- 223: {"has_car": true, "youngest": "none", "has_75plus": false, "wheelchair": false, "party_size": 4, "effort": "easy", "start_time": 540, "end_time": null}; blocked=森子大物忌神社・滝沢口登拝道のフットパス; outside=[]; false no_plan=False

## Examples

### adults with car summer

{"id": 5, "visit_date": "2027-08-14", "start_time": 600, "end_time": 960, "adults": 3, "party_size": 3, "youngest": "none", "has_75plus": false, "wheelchair": false, "has_car": true, "effort": "easy", "interests": ["snow"], "values": ["move", "rest"]}

- A: questions → [{"key": "visit_date", "text": ["行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-08-14"}}, {"key": "start_time", "text": ["8月14日（土）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 600}, {"key": "end_time", "value": 960}]}}, {"key": "values", "text": "10時から、16時まで、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "move,rest"}}, {"key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0601"}}, {"key": "party", "text": "遊佐町の無料レンタサイクルですね。何人で行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}, {"key": "youngest", "value": "none"}]}}, {"key": "has_car", "text": "大人3人、承知しました。車で行きますか？", "action": {"kind": "set_condition", "key": "has_car", "value": true}}, {"key": "effort", "text": "車ありですね。歩くのはどのくらいがよいですか？", "action": {"kind": "set_condition", "key": "effort", "value": "easy"}}]; first plan → 遊佐町の無料レンタサイクル / 丸池様・牛渡川 周辺散策; corrections → []
- B-any-1: questions → [{"key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "move,rest"}}, {"key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0601"}}, {"key": "visit_date", "text": ["遊佐町の無料レンタサイクルですね。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-08-14"}}, {"key": "start_time", "text": ["8月14日（土）、いいですね。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 600}, {"key": "end_time", "value": 960}]}}, {"key": "party", "text": "10時から、16時までですね。誰と行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}, {"key": "youngest", "value": "none"}]}}]; first plan → 遊佐町の無料レンタサイクル / 丸池様・牛渡川 周辺散策; corrections → []
- C: questions → [{"key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-08-14"}}, {"key": "values", "text": "8月14日（土）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "move,rest"}}, {"key": "experience", "text": "体を動かすことと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0601"}}]; first plan → 遊佐町の無料レンタサイクル / 丸池様・牛渡川 周辺散策 / 鳥海温泉保養センター あぽん西浜 日帰り入浴; corrections → [{"key": "start_time", "action": {"kind": "set_condition", "key": "start_time", "value": 600}, "replaced": 1, "ids": ["ACT-0601", "ACT-1001"], "fit": {"violations": 1, "blocked": [], "outside": ["ACT-1001"], "missing_plan": false, "coverage_any": true, "coverage_all": true, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": true, "interest_match": 0.0, "satisfied": false}}, {"key": "end_time", "action": {"kind": "set_condition", "key": "end_time", "value": 960}, "replaced": 1, "ids": ["ACT-0601", "ACT-0214"], "fit": {"violations": 0, "blocked": [], "outside": [], "missing_plan": false, "coverage_any": true, "coverage_all": false, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": false, "interest_match": 0.0, "satisfied": true}}]
### children preschool

{"id": 1, "visit_date": "2027-02-15", "start_time": 600, "end_time": null, "adults": 1, "party_size": 2, "youngest": "preschool", "has_75plus": false, "wheelchair": false, "has_car": true, "effort": "hard", "interests": ["food"], "values": ["learn", "local"]}

- A: questions → [{"key": "visit_date", "text": ["行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-02-15"}}, {"key": "start_time", "text": ["2月15日（月）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 600}]}}, {"key": "values", "text": "10時から、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "learn,local"}}, {"key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}, {"key": "party", "text": "土田牧場ですね。土田牧場は1時間〜3時間ほどです。何人で行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}]}}, {"key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？", "action": {"kind": "set_condition", "key": "youngest", "value": "preschool"}}, {"key": "has_car", "text": "いちばん下は未就学の子ども、いいですね。車で行きますか？", "action": {"kind": "set_condition", "key": "has_car", "value": true}}]; first plan → 土田牧場; corrections → []
- B-any-1: questions → [{"key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "learn,local"}}, {"key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}, {"key": "visit_date", "text": ["土田牧場ですね。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-02-15"}}, {"key": "start_time", "text": ["2月15日（月）、いいですね。土田牧場は1時間〜3時間ほどです。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 600}]}}, {"key": "party", "text": "10時からですね。誰と行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}]}}, {"key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？", "action": {"kind": "set_condition", "key": "youngest", "value": "preschool"}}]; first plan → 土田牧場; corrections → []
- C: questions → [{"key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-02-15"}}, {"key": "values", "text": "2月15日（月）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "learn,local"}}, {"key": "experience", "text": "知ることと、土地の暮らしを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}]; first plan → 土田牧場; corrections → [{"key": "start_time", "action": {"kind": "set_condition", "key": "start_time", "value": 600}, "replaced": 0, "ids": ["ACT-0701"], "fit": {"violations": 0, "blocked": [], "outside": [], "missing_plan": false, "coverage_any": true, "coverage_all": false, "ceiling_any": true, "ceiling_all": true, "coverage_relative_any": true, "coverage_relative_all": false, "interest_match": 1.0, "satisfied": true}}]
### no car winter

{"id": 2, "visit_date": "2027-01-15", "start_time": 540, "end_time": null, "adults": 3, "party_size": 4, "youngest": "elementary_low", "has_75plus": false, "wheelchair": false, "has_car": false, "effort": "normal", "interests": ["water", "drive_cycle"], "values": ["local", "rest"]}

- A: questions → [{"key": "visit_date", "text": ["行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-01-15"}}, {"key": "start_time", "text": ["1月15日（金）、承知しました。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 540}]}}, {"key": "values", "text": "9時から、いいですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "local,rest"}}, {"key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}, {"key": "party", "text": "土田牧場ですね。土田牧場は1時間〜3時間ほどです。何人で行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}]}}, {"key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？", "action": {"kind": "set_condition", "key": "youngest", "value": "elementary_low"}}, {"key": "has_car", "text": "いちばん下は小学1〜3年生、いいですね。車で行きますか？", "action": {"kind": "set_condition", "key": "has_car", "value": false}}, {"key": "effort", "text": "車なしですね。歩くのはどのくらいがよいですか？", "action": {"kind": "set_condition", "key": "effort", "value": "normal"}}]; first plan → 土田牧場; corrections → []
- B-any-1: questions → [{"key": "values", "text": "その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "local,rest"}}, {"key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}, {"key": "visit_date", "text": ["土田牧場ですね。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-01-15"}}, {"key": "start_time", "text": ["1月15日（金）、いいですね。土田牧場は1時間〜3時間ほどです。何時ごろ出発して、何時ごろまで過ごしますか？"], "action": {"kind": "set_conditions", "items": [{"key": "start_time", "value": 540}]}}, {"key": "party", "text": "9時からですね。誰と行きますか？", "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 3}]}}, {"key": "youngest", "text": "大人3人、承知しました。お子さんはおいくつですか？", "action": {"kind": "set_condition", "key": "youngest", "value": "elementary_low"}}]; first plan → 土田牧場; corrections → []
- C: questions → [{"key": "visit_date", "text": ["では、そのまま進めます。行く日を教えてください。"], "action": {"kind": "set_condition", "key": "visit_date", "value": "2027-01-15"}}, {"key": "values", "text": "1月15日（金）ですね。その日を、どんな時間にしたいですか？近いものを2つまで選んでください。", "action": {"kind": "set_condition", "key": "values", "value": "local,rest"}}, {"key": "experience", "text": "土地の暮らしと、のんびりを大事にしますね。合いそうな過ごし方を選びました。どれが気になりますか？", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0701"}}]; first plan → 土田牧場; corrections → []
