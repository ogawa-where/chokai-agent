"""プランの直しの発話を実データで検証する。"""

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.read.edit_parse import (
    NATURE_TAGS,
    EditContext,
    is_edit_request,
    mentioned_activities,
    parse_edit,
    resolve_reference,
)


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


@pytest.fixture
def ctx():
    return EditContext(
        shown_ids=["ACT-1001"],
        shown_titles={"ACT-1001": "あぽん西浜の入浴"},
        prev_assistant="あぽん西浜がおすすめです。",
    )


@pytest.mark.parametrize(
    "text,expected",
    [
        ("体験をもう一つ増やしてください。", dict(op="add_one")),
        ("もう1つ入れたい", dict(op="add_one")),
        ("もう一か所", dict(op="add_one")),
        ("もうひとつ入れたい", dict(op="add_one")),
        ("もっと入れて", dict(op="add_one")),
        ("午後にもう１つ", dict(op="add_one", when="afternoon")),
        ("そこをプランに組み込んでください。", dict(op="add", target="ACT-1001")),
        ("入浴の他に自然体験を組み込めないですか？", dict(op="add_one", tags=list(NATURE_TAGS), keep=["ACT-1001"])),
        ("温泉に加えて自然体験を入れて", dict(op="add_one", tags=list(NATURE_TAGS), keep=["ACT-1001"])),
        ("温泉はそのままで自然を入れて", dict(op="add_one", tags=list(NATURE_TAGS), keep=["ACT-1001"])),
        ("丸池様も入れて", dict(op="add", target="ACT-0214")),
        ("あぽん西浜を夕方に移して", dict(op="move", target="ACT-1001", when="evening")),
        ("温泉は夜にして", dict(op="move", target="ACT-1001", when="evening")),
        ("温泉を朝に移して", dict(op="move", target="ACT-1001", when="morning")),
        ("温泉を昼からに移して", dict(op="move", target="ACT-1001", when="afternoon")),
        ("あぽん西浜を外して", dict(op="remove", target="ACT-1001")),
        ("温泉はなしで", dict(op="remove", target="ACT-1001")),
        ("入浴はやめて", dict(op="remove", target="ACT-1001")),
        ("あぽん西浜を丸池様に替えて", dict(op="replace", target="ACT-1001", with_id="ACT-0214")),
        ("温泉の代わりに滝", dict(op="replace", target="ACT-1001", tags=["water"])),
        ("１９時まで延ばして", dict(op="extend", until=1140)),
        ("もっと遅くまでいたい", dict(op="extend")),
        ("15時に帰りたい", dict(op="shorten", until=900)),
        ("早めに終わりたい", dict(op="shorten")),
        ("温泉は残して、ほかを変えて", dict(op="keep", keep=["ACT-1001"])),
        ("Can you add one more stop?", dict(op="add_one")),
        ("Add Apon Nishihama in the evening", dict(op="add", target="ACT-1001", when="evening")),
        ("Put that place in the plan", dict(op="add", target="ACT-1001")),
        (
            "Could we fit in some nature as well as the bath?",
            dict(op="add_one", tags=list(NATURE_TAGS), keep=["ACT-1001"]),
        ),
        ("Remove the onsen", dict(op="remove", target="ACT-1001")),
        ("Swap the onsen for Maruike-sama", dict(op="replace", target="ACT-1001", with_id="ACT-0214")),
        ("Stay until 7 pm", dict(op="extend", until=1140)),
        ("Keep the onsen but change the rest", dict(op="keep", keep=["ACT-1001"])),
        ("Move the onsen to the evening", dict(op="move", target="ACT-1001", when="evening")),
        ("Drop the onsen", dict(op="remove", target="ACT-1001")),
        ("Take out the onsen", dict(op="remove", target="ACT-1001")),
        ("Replace the onsen with Maruike-sama", dict(op="replace", target="ACT-1001", with_id="ACT-0214")),
    ],
)
def test_examples(text, expected, ctx, data):
    assert is_edit_request(text)
    assert parse_edit(text, ctx, data) == EditSpec(**expected)


@pytest.mark.parametrize(
    "text",
    [
        "夜どこか寄れる場所はありませんか？",
        "あぽん西浜の営業時間は？",
        "温泉が好き",
        "明日にして",
        "丸池様はどうですか？",
        "温泉はありませんか？",
        "追加しないで",
        "Don't add Apon Nishihama",
        "Where can we go at night?",
    ],
)
def test_not_edits(text, ctx, data):
    assert not is_edit_request(text)
    assert parse_edit(text, ctx, data) is None


@pytest.mark.parametrize("text", ["あぽん西浜を外して", "温泉はなしで", "温泉を夜にして", "温泉の代わりに滝"])
def test_absent_target(text, data):
    assert parse_edit(text, EditContext(shown_ids=[], shown_titles={}), data) is None


def test_mentions(data):
    assert mentioned_activities("丸池様、あぼん西浜、Maruike-sama", data) == ["ACT-0214", "ACT-1001"]
    assert mentioned_activities("鳥海山と遊佐と湯、Chokaisan、Mount Chokai", data) == []
    assert mentioned_activities("APON NISHIHAMA", data) == ["ACT-1001"]


def test_references(ctx, data):
    ctx.prev_assistant = "丸池様がおすすめ。あぽん西浜はもうプランに入っています。"
    assert resolve_reference("そこ", ctx, data) == "ACT-1001"
    ctx.prev_assistant = "丸池様がおすすめ。あぽん西浜を夜に移しましょうか？"
    assert resolve_reference("そちら", ctx, data) == "ACT-1001"
    ctx.prev_assistant = "丸池様とあぽん西浜はいかがですか。"
    assert resolve_reference("そこ", ctx, data) == "ACT-0214"
    for text in ["さっきの温泉", "その温泉", "that onsen"]:
        assert resolve_reference(text, ctx, data) == "ACT-1001"
    for text in ["そこ", "そちら", "あの場所", "there", "that place", "it"]:
        assert resolve_reference(text, ctx, data) == "ACT-0214"
    assert resolve_reference("その湿原", ctx, data, ["snow"]) is None
    ctx.prev_assistant = "確認します。"
    ctx.prev_user = "あぽん西浜に興味があります"
    assert resolve_reference("そこ", ctx, data) == "ACT-1001"
    ctx.prev_user = ""
    assert resolve_reference("そこ", ctx, data) is None


@pytest.mark.parametrize(
    "spec",
    [
        EditSpec(op="add", target="ACT-1001", when="evening"),
        EditSpec(op="add_one", tags=list(NATURE_TAGS), keep=["ACT-1001"]),
        EditSpec(op="replace", target="ACT-1001", with_id="ACT-0214"),
        EditSpec(op="extend", until=1140),
        EditSpec(op="keep", keep=["ACT-1001"]),
    ],
)
def test_serialization(spec):
    encoded = spec.dumps()
    assert len(encoded) <= 200
    assert "null" not in encoded and "[]" not in encoded
    assert EditSpec.loads(encoded) == spec


def test_llm(ctx, data):
    text = "丸池様を入れて"
    assert parse_edit(text, ctx, data, llm={"op": "add", "target": "丸池様"}).source == "both"
    assert parse_edit(text, ctx, data, llm={"op": "remove", "target": "丸池様"}).source == "text"
    assert parse_edit(text, ctx, data, llm={"op": "add", "target": "あぽん西浜"}).source == "text"
    assert parse_edit(text, ctx, data, llm={"op": "bogus", "target": "丸池様"}).source == "text"
    assert parse_edit("丸池様が好き", ctx, data, llm={"op": "add", "target": "丸池様"}) is None
    # 未知の動詞の組合せは根拠のある依頼だけ補助を認める。
    result = parse_edit("丸池様をプランに反映してください", ctx, data, llm={"op": "add", "target": "丸池様"})
    assert result.source == "llm"


def test_shared_site_priority(data):
    empty = EditContext(shown_ids=[], shown_titles={})
    # 同じ飛島でも、表示中を種類より優先。表示が無ければ種類、指定も無ければ先頭。
    assert parse_edit("飛島を入れて", empty, data).target == "ACT-0308"
    assert parse_edit("飛島のサイクリングを入れて", empty, data).target == "ACT-0602"
    shown = EditContext(shown_ids=["ACT-0902"], shown_titles={})
    assert parse_edit("飛島のサイクリングを入れて", shown, data).target == "ACT-0902"
    shown.prev_assistant = "元滝伏流水をおすすめします"
    # 元滝の副タグの森でも参照できる。
    assert resolve_reference("その森", shown, data) == "ACT-0106"


@pytest.mark.parametrize(
    "text,until",
    [
        ("夜まで延ばして", None),
        ("もう1時間夜まで延ばして", None),
        ("十九時まで延ばして", 1140),
        ("19時半まで延ばして", 1170),
        ("Stay until 7:30 pm", 1170),
        ("25時まで延ばして", None),
    ],
)
def test_clock_only(text, until, ctx, data):
    result = parse_edit(text, ctx, data)
    assert result is not None and result.op == "extend" and result.until == until


def test_llm_conflicts(ctx, data):
    text = "あぽん西浜を夕方に入れて"
    assert (
        parse_edit(
            text,
            ctx,
            data,
            llm={
                "op": "add",
                "target": "あぽん西浜",
                "when": "morning",
            },
        ).source
        == "text"
    )
    assert (
        parse_edit(
            text,
            ctx,
            data,
            llm={
                "op": "add",
                "target": "あぽん西浜",
                "when": "evening",
            },
        ).source
        == "both"
    )
