"""決定的な提案の比較。畳み方・同一性は画面の proposals.ts と揃える。"""

import re
import unicodedata


def diff_proposals(a: dict, b: dict) -> list[dict]:
    def groups(p):
        result = {}
        for s in sorted(
            p.get("slots", []), key=lambda s: (s.get("start", ""), s.get("order_in_slot") or 1, s.get("no", 0))
        ):
            if s.get("kind") == "free":
                continue
            key = "lunch" if s.get("kind", "").startswith("lunch") else s["slot"]
            result.setdefault(key, []).append(s)
        return result

    left, right = groups(a), groups(b)
    rows = []
    for key in dict.fromkeys([*left, *right]):
        x, y = left.get(key, []), right.get(key, [])

        def identity(items):
            return [s.get("activity_id") or (s.get("lunch") or {}).get("spot_id") or s.get("title", "") for s in items]

        if identity(x) != identity(y):
            rows.append(
                {
                    "key": key,
                    "a": " / ".join(s.get("title", "") for s in x),
                    "b": " / ".join(s.get("title", "") for s in y),
                }
            )
    for key, field in [("departure", "departure"), ("return", "return_leg")]:
        x, y = (a.get(field) or {}).get("time"), (b.get(field) or {}).get("time")
        if x != y:
            rows.append({"key": key, "a": x or "", "b": y or ""})
    return rows


def comparison_answer(text: str, proposals: list[dict], current: int, lang="ja") -> str | None:
    text = unicodedata.normalize("NFKC", text).lower()
    # 提案の復元・編集の依頼は、通常のプラン作成の経路を通す
    if re.search(r"戻して|にして|登録して|入れ替|変更して|restore|switch to", text):
        return None
    # 「案」への言及が無い比較（丸池様と元滝の違いは？ など）は場所の質問なので触らない
    if not re.search(r"案|proposal", text):
        return None
    if not re.search(
        r"案\s*\d|\d\s*案目|前の案|最初の案|違い|比べ|どっち|どちら|proposal|compar|differ|which.*better", text
    ):
        return None
    if not re.search(r"[?？]|違い|比べ|どっち|どちら|ほうがいい|方がいい|compar|differ|better", text):
        return None
    en = lang == "en"
    if len(proposals) < 2:
        return (
            "There is only one proposal."
            if en
            else "比べられる案はまだ 1 つです。「別の案」と言うと、もう 1 つ作れます。"
        )
    by_no = {p["proposal_no"]: p["payload"] for p in proposals}
    numbers = [int(n) for match in re.findall(r"(?:案\s*|proposal\s*)(\d+)|(\d+)\s*案目", text) for n in match if n]
    if len(numbers) < 2:
        numbers += [int(n) for n in re.findall(r"(?:と|and)\s*(\d+)", text)]
    ordered = sorted(by_no)
    if "最初の案" in text:
        numbers.insert(0, ordered[0])
    if not numbers:
        numbers = [current]
    if len(numbers) == 1:
        other = (
            current
            if numbers[0] != current
            else next((n for n in reversed(ordered) if n < current), next(n for n in ordered if n != current))
        )
        numbers.append(other)
    x, y = sorted(numbers[:2])
    if x not in by_no or y not in by_no:
        return "There is only one proposal." if en else "案は1つだけです。"
    labels = {
        "morning": ("午前", "Morning"),
        "lunch": ("昼", "Lunch"),
        "afternoon": ("午後", "Afternoon"),
        "departure": ("出発", "Departure"),
        "return": ("帰着", "Return"),
    }
    none = "None" if en else "なし"
    changes = [
        f"{labels[r['key']][en]}: {r['a'] or none} → {r['b'] or none}" for r in diff_proposals(by_no[x], by_no[y])
    ]
    detail = ("; " if en else "、").join(changes) or (
        "The itineraries are the same" if en else "行程に違いはありません"
    )
    answer = f"Proposal {x} vs {y}: {detail}." if en else f"案{x}と案{y}の違い：{detail}。"
    if re.search(r"いい|良い|どっち|どちら|better", text):
        answer += (
            "\nChoose whichever you prefer. You can save either proposal."
            if en
            else "\nお好みで。登録はどの案でもできます。"
        )
    return answer
