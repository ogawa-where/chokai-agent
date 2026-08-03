"""grep_knowledge（03編 §2.2）。モデルロード不要。"""
from __future__ import annotations

import pytest


def test_grep_hits_harai_hutte(store):
    res = store.grep("祓川ヒュッテ")
    assert res.total_matches > 0
    assert res.matches
    assert res.expanded_from is None
    for m in res.matches:
        assert "祓川ヒュッテ" in m.line
        assert m.line in m.context or m.line[:40] in m.context
        assert m.heading_path  # 見出しパスが付く
        assert m.match_count_in_doc >= 1


@pytest.mark.parametrize(
    ("alias", "canon"),
    [("獅子が鼻湿原", "獅子ヶ鼻湿原"), ("丸池さま", "丸池様"), ("湯の台温泉鳥海山荘", "湯の台温泉 鳥海山荘")],
)
def test_grep_alias_expansion(store, alias, canon):
    """別称が0件 → エイリアス辞書で正式表記に展開して自動再検索（03編 §2.2 設計判断1）。"""
    assert not any(alias in e.text for e in store._lines), "前提: 別称は0件"
    res = store.grep(alias)
    assert res.expanded_from == {"入力": alias, "展開": canon}
    assert res.total_matches > 0
    assert all(canon in m.line for m in res.matches)


def test_grep_takinokoya_is_not_expanded(store):
    """03編 §2.2 の例示「滝ノ小屋→滝の小屋」は、本コーパスでは発火しない（回帰記録）。

    「滝ノ小屋」は県道の区間名「湯ノ台滝ノ小屋線」や表記統一の注記として
    01〜12編に実在するため 0件にならず、展開条件（0件）を満たさない。
    仕様どおり素のマッチをそのまま返す。
    """
    res = store.grep("滝ノ小屋")
    assert res.total_matches > 0
    assert res.expanded_from is None
    assert all("滝ノ小屋" in m.line for m in res.matches)


def test_grep_alias_expansion_longest_match_first(store):
    """複合語は長い別称から適用する（「湯の台温泉鳥海山荘」→「湯の台温泉 鳥海山荘」を壊さない）。"""
    pairs = store._alias_pairs()
    lengths = [len(a) for a, _ in pairs]
    assert lengths == sorted(lengths, reverse=True)


def test_grep_no_match_returns_empty(store):
    res = store.grep("銀山温泉")
    assert res.matches == []
    assert res.total_matches == 0
    assert res.expanded_from is None


def test_grep_max_matches(store):
    res = store.grep("鳥海山", max_matches=3)
    assert len(res.matches) == 3
    assert res.total_matches > 3  # 切った手がかりが残る


def test_grep_max_matches_is_capped(store, settings):
    res = store.grep("鳥海山", max_matches=999)
    assert len(res.matches) <= settings.grep_max_matches_limit


def test_grep_context_within_limit(store, settings):
    res = store.grep("鳥海ブルーライン", max_matches=20)
    assert res.matches
    for m in res.matches:
        assert len(m.context) <= settings.grep_context_max_chars


@pytest.mark.parametrize("pattern", ["", "   "])
def test_grep_empty_pattern(store, pattern):
    res = store.grep(pattern)
    assert res.total_matches == 0 and res.matches == []
