"""体験価値データの検査。python3 scripts/check_experience_tags.py [--root PATH]

check(root) -> list[str]。逐語引用はNFKCと空白圧縮後に照合。
数は活動レコード全体または明示された12編ノード・08編節だけと照合する。
意味の妥当性、英訳の忠実性、固有名詞の対応は人のレビューでも確認する。
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

DIMENSIONS = ("view", "learn", "move", "rest", "local", "unique")
JAPANESE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003134f]")


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def numbers(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)
    return set(re.findall(r"\d+", text))


def sentence_count(text, language):
    pattern = r"[。！？!?]+" if language == "ja" else r"(?:[!?]+|(?<!\d)\.+|\.(?!\d))"
    return len([part for part in re.split(pattern, text) if part.strip(' \n\t」”"')])


def resolve_source(source, activity, markdown):
    """Resolve a field, precise narrative node, or 08 section (never whole KB)."""
    if source in activity:
        return "\n".join(strings(activity[source]))
    match = re.fullmatch(r"NAR-000([1-5])#([1-9]\d*)", source)
    if match:
        section = f"6.{int(match[1]) + 1}"
        text = markdown["12"]
        start = re.search(rf"^### {re.escape(section)}\s", text, re.M)
        if not start:
            return None
        tail = text[start.end() :]
        tail = re.split(r"^### ", tail, maxsplit=1, flags=re.M)[0]
        node = re.search(rf"^\| {match[2]} \|.*$", tail, re.M)
        return node[0] if node else None
    match = re.fullmatch(r"08[:編 ]\s*(\d+(?:\.\d+)?)", source)
    if match:
        sections = re.split(r"(?=^#{2,4} )", markdown["08"], flags=re.M)
        found = [s for s in sections if re.match(rf"^#{{2,4}} {re.escape(match[1])}(?:\s|\.)", s)]
        return "\n".join(found) if found else None
    return None


def check(root):
    root = Path(root)
    problems = []
    try:
        data = root / "chokai_knowledge/data"
        seed = json.loads((data / "activities_seed.json").read_text(encoding="utf-8"))["activities"]
        tags = json.loads((data / "experience_tags.json").read_text(encoding="utf-8"))
        narratives = json.loads((data / "narratives.json").read_text(encoding="utf-8"))["narratives"]
        md_files = list((root / "chokai_knowledge").glob("*.md"))
        markdown = {p.name[:2]: p.read_text(encoding="utf-8") for p in md_files}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"Cannot load data: {exc}"]
    activities = {a["id"]: a for a in seed}
    if len(activities) != 76 or len(seed) != 76:
        problems.append("seed must contain 76 distinct activities")
    if tags.get("schema_version") != "1.0.0" or tags.get("status") != "draft":
        problems.append("schema_version/status must be 1.0.0/draft")
    dims = tags.get("dimensions", {})
    if not isinstance(dims, dict) or set(dims) != set(DIMENSIONS):
        problems.append("dimensions must contain exactly the six dimensions")
    else:
        for dim, labels in dims.items():
            if (
                not isinstance(labels, dict)
                or set(labels) != {"ja", "en", "short_ja", "short_en"}
                or not all(isinstance(v, str) and v for v in labels.values())
            ):
                problems.append(f"{dim}: invalid dimension labels")
    entries = tags.get("activities", {})
    if not isinstance(entries, dict):
        return problems + ["activities must be an object"]
    if set(entries) != set(activities):
        problems.append(
            f"activity ids mismatch: missing={sorted(set(activities) - set(entries))}, extra={sorted(set(entries) - set(activities))}"
        )
    corpus = [normalize(t) for t in markdown.values()]
    for aid, entry in entries.items():
        if aid not in activities:
            continue
        if not isinstance(entry, dict):
            problems.append(f"{aid}: entry must be an object")
            continue
        a = activities[aid]
        values = entry.get("values", {})
        why = entry.get("why", {})
        sources = entry.get("source", {})
        if not isinstance(values, dict) or set(values) != set(DIMENSIONS):
            problems.append(f"{aid}: values must contain all six dimensions")
            continue
        if not isinstance(why, dict) or not isinstance(sources, dict):
            problems.append(f"{aid}: why/source must be objects")
            continue
        if sum(type(v) is int and v == 2 for v in values.values()) > 2:
            problems.append(f"{aid}: more than two central values")
        local_strings = [normalize(s) for s in strings(a)]
        for dim, value in values.items():
            if type(value) is not int or value not in {0, 1, 2}:
                problems.append(f"{aid}/{dim}: invalid value {value!r}")
            if value:
                quote = why.get(dim)
                if not isinstance(quote, str) or not normalize(quote):
                    problems.append(f"{aid}/{dim}: missing why")
                elif not any(normalize(quote) in s for s in local_strings + corpus):
                    problems.append(f"{aid}/{dim}: why is not verbatim: {quote!r}")
                if sources.get(dim) not in {"rule", "llm", "rule+llm"}:
                    problems.append(f"{aid}/{dim}: invalid source")
        if not isinstance(entry.get("reviewed_by"), list):
            problems.append(f"{aid}: reviewed_by must be a list")
        citations = entry.get("line_sources")
        resolved = []
        if not isinstance(citations, list) or not citations:
            problems.append(f"{aid}: missing line_sources")
        else:
            for citation in citations:
                passage = resolve_source(citation, a, markdown) if isinstance(citation, str) else None
                if passage is None:
                    problems.append(f"{aid}: unknown line source {citation!r}")
                else:
                    resolved.append(passage)
        allowed_numbers = numbers(json.dumps(a, ensure_ascii=False) + "\n" + "\n".join(resolved))
        lines = entry.get("lines", {})
        if not isinstance(lines, dict):
            problems.append(f"{aid}: lines must be an object")
            continue
        for lang, limit in [("ja", 120), ("en", 260)]:
            line = lines.get(lang)
            if not isinstance(line, str) or not line.strip():
                problems.append(f"{aid}: missing lines.{lang}")
                continue
            if len(line) > limit or sentence_count(line, lang) > 2:
                problems.append(f"{aid}: lines.{lang} too long ({len(line)} characters)")
            if lang == "en" and JAPANESE.search(line):
                problems.append(f"{aid}: Japanese in lines.en")
            if numbers(line) - allowed_numbers:
                problems.append(f"{aid}: unsupported numbers in lines.{lang}: {numbers(line) - allowed_numbers}")
    expected_narratives = {f"NAR-{i:04}" for i in range(1, 6)}
    if not isinstance(narratives, dict):
        return problems + ["narratives must be an object"]
    if set(narratives) != expected_narratives:
        problems.append("narrative ids must be NAR-0001..0005")
    for nid, narrative in narratives.items():
        if not isinstance(narrative, dict):
            problems.append(f"{nid}: narrative must be an object")
            continue
        expected = sorted(aid for aid, a in activities.items() if nid in a.get("narrative_ids", []))
        members = narrative.get("members")
        if not isinstance(members, list) or sorted(members) != expected:
            problems.append(f"{nid}: members do not match seed")
        for field in ("phrases", "phrase_sources"):
            if not isinstance(narrative.get(field), dict) or set(narrative[field]) != set(expected):
                problems.append(f"{nid}: {field} must cover exactly all members")
        title = narrative.get("title", {})
        if not isinstance(title, dict) or not all(
            isinstance(title.get(lang), str) and title[lang] for lang in ("ja", "en")
        ):
            problems.append(f"{nid}: missing title")
        elif JAPANESE.search(title["en"]):
            problems.append(f"{nid}: Japanese in English title")
        if narrative.get("source") != f"12編 6.{int(nid[-1]) + 1}" or not narrative.get("certainty_note"):
            problems.append(f"{nid}: invalid source/certainty_note")
        for aid in expected:
            phrase = narrative.get("phrases", {}).get(aid, {}) if isinstance(narrative.get("phrases"), dict) else {}
            if not isinstance(phrase, dict) or not all(
                isinstance(phrase.get(lang), str) and phrase[lang] for lang in ("ja", "en")
            ):
                problems.append(f"{nid}/{aid}: missing ja/en phrase")
            elif JAPANESE.search(phrase["en"]):
                problems.append(f"{nid}/{aid}: Japanese in English phrase")
            refs = (
                narrative.get("phrase_sources", {}).get(aid, [])
                if isinstance(narrative.get("phrase_sources"), dict)
                else []
            )
            if (
                not isinstance(refs, list)
                or not refs
                or any(
                    not isinstance(ref, str) or resolve_source(ref, activities[aid], markdown) is None for ref in refs
                )
            ):
                problems.append(f"{nid}/{aid}: invalid phrase_sources")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    problems = check(parser.parse_args().root)
    if problems:
        print("\n".join(problems))
        raise SystemExit(1)
    print("OK: 76 activities, 6 dimensions, 5 narratives")


if __name__ == "__main__":
    main()
