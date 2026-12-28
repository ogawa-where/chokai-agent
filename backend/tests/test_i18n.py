"""コードが作る文の辞書（計画6 Task 3。設計書 docs/design/field-experiment-design.md §7）。

- 全 key に ja・en の両方があり、空でなく、{placeholder} が両方で同じ
- t() は kw で埋める。知らない key はテストでは KeyError、知らない言語は日本語に落とす
- データの表示名（関心・地域）と同じ日本語を持つ（辞書とデータが食い違わない）
"""
from __future__ import annotations

import string

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases import i18n
from app.usecases.i18n import LANGS, T, t

D = get_planning_data()


def _fields(s: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(s) if f}


def test_langs():
    assert LANGS == ("ja", "en")


@pytest.mark.parametrize("key", sorted(T))
def test_every_key_has_both_languages_and_same_placeholders(key):
    v = T[key]
    assert set(v) == set(LANGS), key
    assert all(isinstance(v[l], str) and v[l].strip() for l in LANGS), key
    assert _fields(v["ja"]) == _fields(v["en"]), key


def test_english_has_no_japanese_except_quoted_names():
    import re

    ja = re.compile(r"[ぁ-ゖァ-ヺ一-龯]")
    # 地域名・関心・規則の英訳にはローマ字表記だけ。日本語を残すのは無し
    bad = [k for k, v in T.items() if ja.search(v["en"])]
    assert bad == []


def test_t_formats_and_selects_language():
    assert t("change.start", "ja", t="14:00") == "出発を14:00にしました"
    assert t("change.start", "en", t="14:00") == "Start set to 14:00"
    assert t("chip.easier") == "もっと楽に"
    assert t("chip.easier", "en") == "Make it easier"


def test_unknown_key_raises_in_tests():
    with pytest.raises(KeyError):
        t("no.such.key")


def test_unknown_language_falls_back_to_japanese(caplog):
    assert t("chip.easier", "fr") == "もっと楽に"


def test_unknown_key_at_runtime_falls_back(monkeypatch):
    monkeypatch.setattr(i18n, "STRICT", False)
    assert t("no.such.key", "en") == "no.such.key"


def test_tag_and_area_japanese_match_the_data():
    for tag, label in D.tag_labels.items():
        assert T[f"tag.{tag}"]["ja"] == label
    for aid, name in D.areas.items():
        assert T[f"area.{aid}"]["ja"] == name


def test_template_rules_take_text_from_the_dictionary():
    from app.usecases.planning.core.templates import T as RULES

    for rid, r in RULES.items():
        assert r.what == T[f"rule.{rid}.what"]["ja"] and r.do == T[f"rule.{rid}.do"]["ja"]
        assert r.text_en and r.text_en["what"] == T[f"rule.{rid}.what"]["en"]
        assert r.text_en["do"] == T[f"rule.{rid}.do"]["en"]
        if r.why:
            assert r.text_en["why"] == T[f"rule.{rid}.why"]["en"]


@pytest.mark.parametrize("key", ["why.unparsed", "what.closed", "do.reception", "text.plain", "why.fare"])
def test_untranslated_published_text_is_not_quoted_in_english(key):
    source = "7・8月は第3月曜も営業"
    assert "Japanese" in t(key, "en", text=source)
    assert source not in t(key, "en", text=source)
    assert source in t(key, "ja", text=source)
    assert "Open daily" in t(key, "en", text="Open daily")


def test_untranslated_data_arguments_are_not_quoted():
    assert "Japanese" in i18n.arg_text(("q", "公式情報を確認"), "en")
    assert i18n.arg_text(("q", "公式情報を確認"), "ja") == "公式情報を確認"
