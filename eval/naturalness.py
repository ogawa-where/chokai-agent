"""Long-dialogue repetition metrics, using only the Python standard library.

Counts describe repetition, not correctness: useful safety reminders may repeat too.
The runner's answer includes replies appended while answering intake automatically.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import string
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCES = [
    ROOT / "backend/app/usecases" / p
    for p in (
        "i18n.py",
        "planning/core/gates.py",
        "dialogue/question_writer.py",
        "planning/write/situational.py",
        "answer_check/__init__.py",
        "answer_check/absence.py",
        "answer_check/assertions.py",
        "answer_check/citations.py",
        "answer_check/common.py",
        "answer_check/english_places.py",
        "answer_check/facts.py",
        "answer_check/internal_ids.py",
        "answer_check/plan_check.py",
        "answer_check/repair.py",
        "answer_check/scope.py",
        "answer_check/turn_check.py",
        "answer_check/turn_types.py",
        "answers/caveats.py",
        "planning/write/render.py",
        "planning/write/render_notices.py",
        "planning/write/render_reason.py",
        "planning/write/render_assumptions.py",
        "planning/write/render_notes.py",
        "planning/write/render_decisions.py",
        "chat_turn/rule_answers.py",
        "chat_turn/dialogue_replies.py",
        "chat_turn/plan_narration.py",
        "chat_turn/finalize.py",
        "chat_turn/answer_repair.py",
        "chat_turn/caveat_notes.py",
        "chat_turn/agent_run.py",
        "planning/write/answer_text.py",
        "planning/write/intake_cards.py",
        "planning/write/condition_text.py",
        "planning/run/pending_answers.py",
    )
]


def body_text(text):
    """Remove citation parentheses and citation-only lines before measuring repetition."""
    marker = r"(?:出典\s*[:：]|sources?\s*[:：]|[^\n]*?\.md\s*>)"
    # Work from inner parentheses out, preserving unrelated parenthetical prose.
    pattern = re.compile(r"\([^()]*\)|（[^（）]*）")
    while True:
        cleaned = pattern.sub(lambda m: "" if re.search(marker, m.group(), re.I) else m.group(), text)
        if cleaned == text:
            break
        text = cleaned
    lines = []
    for line in text.splitlines():
        if re.match(r"^\s*(?:[-*+•]\s*)?(?:出典\s*[:：]|sources?\s*[:：])", line, re.I):
            continue
        if re.search(r"\.md\s*>", line, re.I):
            continue
        if line.strip():
            lines.append(line.strip())
    return "\n".join(lines)


def split_sentences(text, lang="ja"):
    """Keep question punctuation; treat each bullet line as one sentence."""
    result = []
    for line in body_text(text).splitlines():
        line = line.strip()
        if not line:
            continue
        bullet = re.match(r"^(?:[-*+•]|\d+[.)])\s+", line)
        if bullet:
            result.append(line[bullet.end() :])
        else:
            pattern = r"(?<=[。！？!?])" if lang == "ja" else r"(?<=[!?])|(?<=\.)(?!\w)"
            result.extend(s.strip() for s in re.split(pattern, line) if s.strip())
    return result


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in text if not c.isspace() and not unicodedata.category(c).startswith(("P", "S")))


def ngrams(text, n=4):
    text = normalize(text)
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def jaccard(left, right):
    a, b = ngrams(left), ngrams(right)
    # Empty replies / fewer than four characters carry no 4-gram evidence.
    return len(a & b) / len(a | b) if a or b else 0.0


def reply_text(turn, include_plan=False):
    parts = [turn.get("answer") or ""]
    if include_plan:
        plan = turn.get("plan") or {}
        parts += [(plan.get("question") or {}).get("text") or "", plan.get("change_note") or ""]
    return "\n".join(p for p in parts if p)


def conversation_lang(row):
    if row.get("lang") in ("ja", "en"):
        return row["lang"]
    for turn in row.get("turns", []):
        lang = turn.get("input", {}).get("expect", {}).get("answer.lang")
        if lang in ("ja", "en"):
            return lang
    return "en" if "-EN-" in row.get("id", "") else "ja"


def is_short_user(text, lang):
    if not text.strip():
        return False
    return len(text.strip()) <= 6 if lang == "ja" else len(text.split()) <= 3


def literal_fragments(source):
    """Extract literals/f-string templates without executing application code.

    Docstrings are excluded. Other strings (including prompts) are candidates;
    exact matching is evidence of a code fragment, not proof of its origin.
    """
    tree = ast.parse(source)
    docstrings = {
        id(n.value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
    }
    values = []

    def visit(node):
        if isinstance(node, ast.JoinedStr):
            values.append(
                "".join(
                    v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{value}"
                    for v in node.values
                )
            )
            return
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            values.append(node.value)
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    fragments = set()
    for value in values:
        # Both languages can occur in one literal. Keep placeholders intact.
        for part in re.split(r"(?<=[。！？!?])|(?<=\.)\s+|\n", value):
            part = part.strip()
            if fixed_candidate(part):
                fragments.add(part)
    return sorted(fragments)


def fixed_candidate(text):
    visible = re.sub(r"\{[^{}]*\}", "", text)
    if re.search(r"[ぁ-ヿ一-龯]", visible):
        # A name alone is not a sentence: require sentence punctuation or a predicate.
        return len(re.findall(r"[^\W\d_]", visible)) >= 10 and bool(
            re.search(r"[。！？!?]|です|ます|ください|ません", visible)
        )
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", visible)
    # Title-cased facility/place labels are not fixed response sentences.
    if words and all(word[0].isupper() or word.lower() in ("the", "of", "and", "no") for word in words):
        return False
    return len(words) >= 4 and bool(
        re.search(r"[.!?]|\b(?:is|are|will|can|please|tell|bring|keep|planned|noted)\b", visible, re.I)
    )


def template_pattern(template):
    """Formatter fields become non-greedy wildcards; other text stays literal."""
    try:
        pieces = []
        for literal, field, _, _ in string.Formatter().parse(template):
            pieces.append(re.escape(literal))
            if field is not None:
                pieces.append(r"[^\n]*?")
        return re.compile("".join(pieces), re.IGNORECASE)
    except ValueError:
        return re.compile(re.escape(template), re.IGNORECASE)


def extract_fixed_lines(paths):
    found = {}
    for path in paths:
        path = Path(path)
        for text in literal_fragments(path.read_text(encoding="utf-8")):
            found.setdefault(text, []).append(str(path))
    return [{"text": text, "sources": sources} for text, sources in sorted(found.items())]


def mean(values):
    return sum(values) / len(values) if values else 0.0


def analyze_conversation(row, fixed_lines=(), include_plan=False):
    lang = conversation_lang(row)
    replies = [reply_text(t, include_plan) for t in row.get("turns", [])]
    sentences = [split_sentences(t, lang) for t in replies]
    normalized = [[normalize(s) for s in ss if normalize(s)] for ss in sentences]
    counts = Counter(s for ss in normalized for s in ss)
    examples = {}
    for ss in sentences:
        for sentence in ss:
            examples.setdefault(normalize(sentence), sentence)
    previous, exact, exact_turns, question_turns, seen_questions = set(), 0, 0, 0, []
    for ss, originals in zip(normalized, sentences):
        hits = sum(s in previous for s in ss)
        exact += hits
        exact_turns += bool(hits)
        questions = [s for s in originals if s.rstrip().endswith(("?", "？"))]
        repeated = any(
            normalize(q) == normalize(old) or jaccard(q, old) >= 0.7 for q in questions for old in seen_questions
        )
        question_turns += repeated
        seen_questions.extend(questions)
        previous = set(ss)
    bodies = [body_text(t) for t in replies]
    sims = [jaccard(a, b) for a, b in zip(bodies, bodies[1:])]
    candidates = []
    for item in fixed_lines:
        if fixed_candidate(item["text"]):
            try:
                literals = [
                    literal.casefold() for literal, _, _, _ in string.Formatter().parse(item["text"]) if literal
                ]
            except ValueError:
                literals = [item["text"].casefold()]
            candidates.append((item, template_pattern(item["text"]), literals))
    matches = {}
    for ss in sentences:
        for sentence in ss:
            hits = [
                (len(match.group()), len(re.sub(r"\{[^{}]*\}", "", item["text"])), item)
                for item, pattern, literals in candidates
                if all(literal in sentence.casefold() for literal in literals)
                if (match := pattern.search(sentence))
            ]
            if hits:
                item = max(hits, key=lambda hit: (hit[0], hit[1]))[2]
                key = item["text"]
                if key not in matches:
                    matches[key] = {**item, "template": key, "text": sentence, "count": 0}
                matches[key]["count"] += 1
    fixed_counts = sorted(matches.values(), key=lambda x: (-x["count"], x["template"]))
    lengths = [len(t) for t in replies]
    midpoint = len(lengths) // 2
    short_lengths = [
        len(reply)
        for turn, reply in zip(row.get("turns", []), replies)
        if is_short_user(turn.get("input", {}).get("say", ""), lang)
    ]
    repeated = [{"text": examples[s], "normalized": s, "count": n} for s, n in counts.items() if n >= 2]
    repeated.sort(key=lambda x: (-x["count"], x["normalized"]))
    elapsed = [t["elapsed_ms"] for t in row.get("turns", []) if isinstance(t.get("elapsed_ms"), (int, float))]
    short_elapsed = [
        t["elapsed_ms"]
        for t in row.get("turns", [])
        if is_short_user(t.get("input", {}).get("say", ""), lang) and isinstance(t.get("elapsed_ms"), (int, float))
    ]
    return dict(
        sentence_examples=examples,
        id=row.get("id"),
        run=row.get("run", 1),
        source=row.get("_source"),
        lang=lang,
        tags=row.get("tags", []),
        elapsed={
            "values": elapsed,
            "median_ms": median(elapsed) if elapsed else 0,
            "short_user_values": short_elapsed,
            "short_user_mean_ms": mean(short_elapsed),
        },
        turns=len(replies),
        consec_exact=exact,
        consec_exact_turns=exact_turns,
        global_repeat=[x for x in repeated if x["count"] >= 3],
        global_repeat_total=sum(x["count"] for x in repeated),
        repeated_sentences=repeated,
        ngram_sim={
            "mean": mean(sims),
            "max": max(sims, default=0),
            "over_0_6_turns": sum(x > 0.6 for x in sims),
            "values": sims,
        },
        repeat_question=question_turns,
        fixed_lines=fixed_counts,
        fixed_repeat=sum(x["count"] for x in fixed_counts if x["count"] >= 2),
        length={
            "values": lengths,
            "first_half_mean": mean(lengths[:midpoint]),
            "second_half_mean": mean(lengths[midpoint:]),
            "short_user_mean": mean(short_lengths),
            "short_user_count": len(short_lengths),
            "short_user_total_chars": sum(short_lengths),
        },
    )


def aggregate(conversations):
    """Weight reply/pair averages by their counts; repetition stays within a conversation."""
    sims = [v for c in conversations for v in c["ngram_sim"]["values"]]
    first = [v for c in conversations for v in c["length"]["values"][: c["turns"] // 2]]
    second = [v for c in conversations for v in c["length"]["values"][c["turns"] // 2 :]]
    short_count = sum(c["length"]["short_user_count"] for c in conversations)
    repeated, frequent, fixed = Counter(), Counter(), Counter()
    examples, fixed_examples = {}, {}
    elapsed = [v for c in conversations for v in c["elapsed"]["values"]]
    short_elapsed = [v for c in conversations for v in c["elapsed"]["short_user_values"]]
    for c in conversations:
        repeated.update({s["normalized"]: s["count"] for s in c["repeated_sentences"]})
        frequent.update({s["normalized"]: s["count"] for s in c["global_repeat"]})
        fixed.update({s["template"]: s["count"] for s in c["fixed_lines"]})
        for key, text in c["sentence_examples"].items():
            examples.setdefault(key, text)
        for item in c["fixed_lines"]:
            fixed_examples.setdefault(item["template"], item["text"])
    result = {
        key: sum(c[key] for c in conversations)
        for key in (
            "turns",
            "consec_exact",
            "consec_exact_turns",
            "global_repeat_total",
            "repeat_question",
            "fixed_repeat",
        )
    }
    result.update(
        conversations=len(conversations),
        elapsed={
            "median_ms": median(elapsed) if elapsed else 0,
            "short_user_mean_ms": mean(short_elapsed),
            "count": len(elapsed),
            "short_user_count": len(short_elapsed),
        },
        ngram_sim={"mean": mean(sims), "max": max(sims, default=0), "over_0_6_turns": sum(v > 0.6 for v in sims)},
        length={
            "first_half_mean": mean(first),
            "second_half_mean": mean(second),
            "short_user_mean": sum(c["length"]["short_user_total_chars"] for c in conversations) / short_count
            if short_count
            else 0,
            "short_user_count": short_count,
        },
        global_repeat=[{"text": examples[s], "count": n} for s, n in frequent.most_common()],
        repeated_sentences=[{"text": examples[s], "count": n} for s, n in repeated.most_common()],
        fixed_lines=[{"text": fixed_examples[s], "template": s, "count": n} for s, n in fixed.most_common()],
    )
    return result


def load_transcripts(paths):
    rows = []
    for path in paths:
        path = Path(path)
        if path.is_dir():
            path = path / "transcripts.jsonl"
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append({**json.loads(line), "_source": path.parent.name})
    return rows


def analyze(rows, fixed_lines=(), include_plan=False):
    conversations = [analyze_conversation(row, fixed_lines, include_plan) for row in rows]
    return {
        "version": 2,
        "by_tag": {
            tag: aggregate([c for c in conversations if tag in c["tags"]])
            for tag in ("trip", "chat", "mixed", "acks", "safety")
        },
        "by_lang": {lang: aggregate([c for c in conversations if c["lang"] == lang]) for lang in ("ja", "en")},
        "include_plan": include_plan,
        "answer_note": "runner answer includes auto_answers appended replies; plan fields may duplicate answer text",
        "conversations": conversations,
        "overall": aggregate(conversations),
    }


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def metric_row(label, c):
    return (
        f"| {cell(label)} | {c['turns']} | {c['consec_exact']} / {c['consec_exact_turns']} | "
        f"{c['global_repeat_total']} | {c['ngram_sim']['mean']:.3f} / {c['ngram_sim']['max']:.3f} / {c['ngram_sim']['over_0_6_turns']} | "
        f"{c['repeat_question']} | {c['fixed_repeat']} | {c['length']['first_half_mean']:.1f} / "
        f"{c['length']['second_half_mean']:.1f} / {c['length']['short_user_mean']:.1f} | "
        f"{c['elapsed']['short_user_mean_ms']:.1f} / {c['elapsed']['median_ms']:.1f} |"
    )


def markdown(report, name):
    lines = [
        f"# Naturalness: {name}",
        "",
        "反復は不自然さの候補。安全上必要な繰り返しも含むため、LLM判定・原文と併読する。",
        "answer は問診の自動回答後の追加文を含む。include_plan="
        + str(report["include_plan"])
        + "（有効時は重複表示も数える）。",
        "",
        "連続一致は文数 / ターン数、4-gram は平均 / 最大 / >0.6 のペア数。長さは前半 / 後半 / 短いユーザー発話への平均文字数。",
        "global_repeat_total / fixed_repeat は、それぞれ会話内で2回以上出た文の全出現回数（初出を含む）。全体は会話内反復の和。",
        "",
        "出典を除いた本文で反復・固定文を測る。長さは出典を含む返事全体。elapsed_ms は短い発話への平均 / 全ターン中央値（記録のあるターンのみ）。",
        "",
        "| 会話 / run / source | turns | consec_exact | global_repeat_total | 4-gram | repeat_question | fixed_repeat | length | elapsed_ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    lines += [metric_row(f"{c['id']} / {c['run']} / {c['source']}", c) for c in report["conversations"]]
    lines += [metric_row("全体", report["overall"])]
    lines += [metric_row("種類: " + tag, subtotal) for tag, subtotal in report["by_tag"].items()]
    lines += [metric_row("言語: " + lang, subtotal) for lang, subtotal in report["by_lang"].items()]
    lines += ["", "## 重複文トップ20（会話内で2回以上の文を合算）", "", "| 文 | 回数 |", "|---|---:|"]
    lines += [f"| {cell(s['text'])} | {s['count']} |" for s in report["overall"]["repeated_sentences"][:20]]
    lines += ["", "## 固定文トップ20", "", "| 文 | 回数 |", "|---|---:|"]
    lines += [f"| {cell(s['text'])} | {s['count']} |" for s in report["overall"]["fixed_lines"][:20]]
    for c in report["conversations"]:
        lines += [
            "",
            f"## {cell(c['id'])} / run {c['run']}",
            "",
            "返事の文字数: " + ", ".join(map(str, c["length"]["values"])),
            "",
            "3回以上の同文（上位20）:",
            "",
        ]
        lines += [f"- {cell(s['text'])} ×{s['count']}" for s in c["global_repeat"][:20]]
    return "\n".join(lines) + "\n"


def numeric_metrics(data, prefix=""):
    result = {}
    for key, value in data.items():
        key = prefix + key
        if isinstance(value, dict):
            result.update(numeric_metrics(value, key + "."))
        elif isinstance(value, (int, float)):
            result[key] = value
    return result


def compare_reports(base, after):
    b, a = numeric_metrics(base["overall"]), numeric_metrics(after["overall"])
    return [{"metric": k, "base": b[k], "after": a[k], "delta": a[k] - b[k]} for k in b.keys() & a.keys()]


def write_outputs(report, name, output_dir, rendered):
    if not name or Path(name).name != name:
        raise ValueError("name must be a filename")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / name
    Path(str(path) + ".json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path(str(path) + ".md").write_text(rendered, encoding="utf-8")
    print(Path(str(path) + ".md"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="*", help="result directories or transcripts.jsonl files")
    parser.add_argument("--name", "--run-name", default="report")
    parser.add_argument("--include-plan", action="store_true", help="include question.text and change_note")
    parser.add_argument("--fixed-sources", nargs="+", help="source files; comma-separated paths also accepted")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "eval/results")
    parser.add_argument("--compare", nargs=2, metavar=("BASE_JSON", "AFTER_JSON"))
    args = parser.parse_args(argv)
    if args.compare:
        base, after = [json.loads(Path(p).read_text(encoding="utf-8")) for p in args.compare]
        differences = sorted(compare_reports(base, after), key=lambda x: x["metric"])
        report = {"base": args.compare[0], "after": args.compare[1], "differences": differences}
        rendered = "# Naturalness comparison\n\nCounts depend on conversation/turn coverage; compare matched inputs.\n\n| metric | base | after | delta |\n|---|---:|---:|---:|\n"
        rendered += (
            "\n".join(
                f"| {d['metric']} | {d['base']:.3f} | {d['after']:.3f} | {d['delta']:+.3f} |" for d in differences
            )
            + "\n"
        )
    else:
        if not args.inputs:
            parser.error("at least one input is required")
        sources = (
            [Path(p) for group in args.fixed_sources for p in group.split(",")]
            if args.fixed_sources
            else DEFAULT_SOURCES
        )
        fixed = extract_fixed_lines(sources)
        report = analyze(load_transcripts(args.inputs), fixed, args.include_plan)
        report["fixed_sources"] = list(map(str, sources))
        report["fixed_candidates"] = len(fixed)
        rendered = markdown(report, args.name)
    write_outputs(report, "naturalness-" + args.name, args.output_dir, rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
