"""test_proposal_compare.py と、それを読む試験が共有する部品。"""


def plans():
    a = {
        "slots": [
            {
                "no": 1,
                "slot": "afternoon",
                "kind": "activity",
                "activity_id": "a",
                "title": "元滝伏流水",
                "start": "13:00",
            }
        ],
        "departure": {"time": "09:00"},
    }
    b = {
        "slots": [
            {"no": 1, "slot": "afternoon", "kind": "activity", "activity_id": "b", "title": "丸池様", "start": "14:00"}
        ],
        "departure": {"time": "13:00"},
    }
    return [{"proposal_no": i + 1, "payload": p} for i, p in enumerate([a, b])]
