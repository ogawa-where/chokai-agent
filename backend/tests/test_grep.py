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
    """別称は正式表記へ展開して検索する（R12: 0件か否かに関わらず常時）。正式表記が先頭。"""
    res = store.grep(alias)
    assert res.expanded_from == {"入力": alias, "展開": canon}
    assert res.total_matches > 0
    assert canon in res.matches[0].line


def test_grep_takinokoya_is_expanded_even_though_alias_exists(store):
    """R12: 別称がコーパスに実在しても展開する（旧仕様は0件時のみで発火しなかった）。

    「滝ノ小屋」は路線名「湯ノ台滝ノ小屋線」として実在するが、施設の本文は正式表記
    「滝の小屋」で書かれている。正式表記のヒットを先に、原表記のヒットを後に返す。
    """
    assert any("滝ノ小屋" in e.text for e in store._lines), "前提: 別称が実在する"
    res = store.grep("滝ノ小屋", max_matches=20)
    assert res.expanded_from == {"入力": "滝ノ小屋", "展開": "滝の小屋"}
    assert "滝の小屋" in res.matches[0].line  # 正式表記が先頭
    canon = sum(1 for e in store._lines if "滝の小屋" in e.text)
    alias = sum(1 for e in store._lines if "滝ノ小屋" in e.text)
    both = sum(1 for e in store._lines if "滝の小屋" in e.text and "滝ノ小屋" in e.text)
    assert res.total_matches == canon + alias - both  # 重複は1回だけ数える


def test_grep_does_not_break_canonical_name_containing_alias(store):
    """正式名称の内部にある別称は置き換えない。

    「湯の台温泉 鳥海山荘」は別称「湯の台」（→湯ノ台）を含むが、これを
    「湯ノ台温泉 鳥海山荘」に壊すと本来の施設名で検索できなくなる。
    """
    res = store.grep("湯の台温泉 鳥海山荘")
    assert res.expanded_from is None
    assert res.total_matches > 0
    assert all("湯の台温泉 鳥海山荘" in m.line for m in res.matches)


def test_expand_aliases_unit(store):
    assert store._expand_aliases("祓川ヒュッテ") is None  # 正式表記はそのまま
    assert store._expand_aliases("滝ノ小屋の定員") == "滝の小屋の定員"
    assert store._expand_aliases("湯の台温泉鳥海山荘") == "湯の台温泉 鳥海山荘"  # 長い別称が勝つ
    assert store._expand_aliases("湯の台温泉 鳥海山荘") is None  # 正式名称は保護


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
