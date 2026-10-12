"""C4 チャンク分割の移植検証（spike/chunker.py 相当）。"""
from __future__ import annotations

import re


def test_corpus_is_01_to_12_and_15(store):
    """検索対象は01〜12編と15編（2026-10-12 に15編を追加。64問で46→52・46問は退行なし）。"""
    docs = sorted({c.doc for c in store.chunks})
    assert len(docs) == 13
    assert all(re.match(r"^(0[1-9]|1[0-2]|15)_", d) for d in docs)
    assert not any(d.startswith(("13_", "14_", "README")) for d in docs)


def test_chunk_count_matches_spike(store):
    """チャンク数がコーパスの変更なしに変わっていないこと（チャンカーの退行検知）。

    02R §1 の spike 実測は 1,419チャンク・平均629字。2026-09-23 のナレッジ整備
    （HANDOVER T3: 節の分割・meta 注記・行内出典ID）で 1,460 になった。
    2026-10-12 に04・08編へ獅子ヶ鼻湿原の設備を足して 1,462（01〜12編）、15編を検索対象に
    加えて 1,534。同日の随時情報の更新（0eaabf9）で 1,538、編どうしの食い違いの解消
    （eval/stage2/data_audit.md の B1〜B12 ほか）で 1,559、時点に依存する記述の見直しと
    電話番号の照合（eval/stage2/stale_audit.md・contact_book_report.md）で 1,569、
        2026-27年冬の日程の更新（09編 8.3 を冬のプログラムの節に分割、08・09編の矢島スキー場の
        2026-27シーズン）で 1,572、答えの事実の検証（2回目）のナレッジ修正（eval/stage2/fact_audit_r2.md
        の12：15編の連絡先 ID を名前と電話番号に、07編の鳥獣保護区「7か所」の注記、15編6章の日没）で 1,574。
        ナレッジを編集したらここを実測値に更新する。
    """
    assert len(store.chunks) == 1574
    mean = sum(len(c.text) for c in store.chunks) / len(store.chunks)
    assert 600 < mean < 660


def test_breadcrumb_prefixed_in_embed_text(store):
    for c in store.chunks[:50]:
        assert c.embed_text == f"{c.breadcrumb}\n{c.text}"
        assert c.embed_text.startswith("【")


def test_all_eval_anchors_fit_in_a_single_chunk(store, eval_questions):
    """行境界保護: 評価セットの全アンカーが、どれかのチャンクに完全包含されること。

    アンカーは改行を含まない一意な部分文字列であり、行を跨いで切らない限り
    チャンク間で分断されない（分割が行境界で行われていることの検証）。
    """
    golds = [g for q in eval_questions for g in q["gold"]]
    assert len(golds) == 63
    by_doc: dict[str, list[str]] = {}
    for c in store.chunks:
        by_doc.setdefault(c.doc, []).append(c.text)
    missing = [
        f'{q["id"]}:{g["doc"]}:{g["anchor"][:30]}'
        for q in eval_questions
        for g in q["gold"]
        if not any(g["anchor"] in t for t in by_doc.get(g["doc"], []))
    ]
    assert missing == []


def test_anchor_fits_in_section_context(store, eval_questions):
    """親セクション文脈にもアンカーが残ること（切出し前の全文で確認）。"""
    sections_by_doc: dict[str, list[str]] = {}
    for s in store.sections:
        sections_by_doc.setdefault(s.doc, []).append(s.text)
    for q in eval_questions:
        for g in q["gold"]:
            assert any(g["anchor"] in t for t in sections_by_doc.get(g["doc"], [])), q["id"]


def test_section_backlink_is_consistent(store):
    """各チャンクの親セクションが実在し、行範囲が整合していること。"""
    for c in store.chunks:
        sec = store.sections[c.section_idx]
        assert sec.doc == c.doc and sec.h2 == c.h2 and sec.h3 == c.h3
        assert 0 <= c.first_line <= c.last_line < len(sec.lines)
        assert sec.lines[c.first_line].strip() in c.text
        assert sec.lines[c.last_line].strip() in c.text
