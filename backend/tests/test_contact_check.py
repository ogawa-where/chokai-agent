"""連絡先・固有名の照合（usecases/contact_check.py・catalog/contact_book.py）。

事実監査 eval/stage2/fact_audit.md §2・§4 の実例（D03・E06・S012・B03・S033・S054）と、
ナレッジにある正しい組み合わせで確かめる。台帳は実ナレッジ（chokai_knowledge/）から作る。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.catalog.contact_book import (
    get_contact_book,
    normalize_number,
    phone_mentions,
    same_org,
)
from app.usecases.contact_check import contact_violations

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def book():
    return get_contact_book()


def _phone(vs):
    return [v for v in vs if v.kind == "phone_owner"]


def _form(vs):
    return [v for v in vs if v.kind == "name_form"]


# ---------------------------------------------------------------------------
# 台帳
# ---------------------------------------------------------------------------


def test_normalize_number_variants():
    assert normalize_number("０２３４－７２－５８８６") == "0234-72-5886"
    assert normalize_number("0234ー72ー5886") == "0234-72-5886"
    assert normalize_number("0234‐72‐5886") == "0234-72-5886"


def test_phone_mentions_skip_fax_and_postcode():
    pms = phone_mentions("秋田県自然保護課（TEL 018-860-1614、FAX 018-860-3835）〒018-0121")
    assert [p.number for p in pms] == ["018-860-1614"]


def test_book_owners_from_knowledge(book):
    assert len(book.entries) >= 150
    yusa = book.owners_of("0234-72-5886")
    assert "遊佐町役場企画課観光物産係" in yusa.owners
    assert not any("観光協会" in o for o in yusa.owners)
    assert "遊佐鳥海観光協会" in book.owners_of("0234-72-5666").owners
    nikaho_2030 = book.owners_of("0184-43-2030")
    assert any("二次アクセス協議会事務局" in o for o in nikaho_2030.owners)
    # 「にかほ市観光協会掲載は 0184-43-2030」（09編）は掲載元であって持ち主ではない
    assert "にかほ市観光協会" not in nikaho_2030.owners
    assert ("data/operators.json", "CNT-0008") in nikaho_2030.sources
    assert "にかほ市観光協会" in book.owners_of("0184-43-6608").owners


def test_book_suggested_owner(book):
    assert book.owners_of("0234-72-5886").primary == "遊佐町役場企画課観光物産係"
    assert "二次アクセス協議会事務局" in book.owners_of("0184-43-2030").primary


def test_alias_matching():
    assert same_org("遊佐町観光物産係", "遊佐町役場企画課観光物産係")
    assert same_org("企画課観光物産係", "遊佐町役場企画課観光物産係")
    assert same_org("象潟合同交通", "にかほ市観光二次アクセス協議会事務局（象潟合同交通内）")
    assert same_org("象潟合同交通", "株式会社象潟合同交通")
    assert same_org("NPO法人遊佐鳥海観光協会", "遊佐鳥海観光協会")
    assert same_org("遊佐町役場", "遊佐町役場企画課観光物産係")  # 回答の方が大まかなのは可
    assert not same_org("にかほ市観光協会", "にかほ市観光二次アクセス協議会事務局（象潟合同交通内）")
    assert not same_org("遊佐鳥海観光協会", "遊佐町役場企画課観光物産係")
    assert not same_org("にかほ市観光協会", "にかほ市")  # 市町村名だけの持ち主より詳しい名前は別物
    assert not same_org("遊佐鳥海観光協会", "鳥海観光")  # 途中に含まれるだけ


def test_contact_book_is_catalog_only():
    """台帳は crud 層（LLM・上位層を知らない）。test_layering と同じ規則を個別にも確かめる。"""
    src = (REPO / "backend/app/catalog/contact_book.py").read_text(encoding="utf-8")
    for bad in ("langchain", "openai", "app.usecases", "fastapi"):
        assert bad not in src


# ---------------------------------------------------------------------------
# 電話番号→持ち主（fact_audit の実例）
# ---------------------------------------------------------------------------

D03 = (
    "ただし、正式名称が「太平山荘」なのか「大平山荘」なのかは表記ゆれのため、"
    "念のため遊佐鳥海観光協会(0234-72-5886)に確認されることをおすすめします。"
)
E06 = (
    "※運行期間・ダイヤ・運賃は年度により変わるため、最新情報はにかほ市観光協会(0184-43-2030)"
    "または象潟合同交通(0184-74-3071)にご確認ください。"
)
S012 = (
    "なお、運行期間・便・運賃は年度ごとに変わるため、最新の運行状況は象潟合同交通(0184-74-3071)"
    "やにかほ市観光協会(0184-43-2030)にご確認ください。"
)
B03 = (
    "なお、電話で相談したい場合は、提携先として案内されている**遊佐鳥海観光協会(0234-72-5666)**や"
    "**遊佐町役場企画課観光物産係(0234-72-5886)**への照会も検討できます。"
)


def test_d03_wrong_owner(book):
    vs = _phone(contact_violations(D03, book))
    assert len(vs) == 1
    v = vs[0]
    assert v.number == "0234-72-5886"
    assert v.found == "遊佐鳥海観光協会"
    assert v.suggestion == "遊佐町役場企画課観光物産係"
    assert v.span == "遊佐鳥海観光協会(0234-72-5886)"
    assert D03[v.start:v.end] == v.span
    assert "0234-72-5666" in v.found_numbers  # 協会の番号の案内
    assert v.fixed_span == "遊佐町役場企画課観光物産係(0234-72-5886)"


@pytest.mark.parametrize("text", [E06, S012], ids=["E06", "S012"])
def test_e06_s012_wrong_owner(book, text):
    vs = _phone(contact_violations(text, book))
    assert len(vs) == 1  # 象潟合同交通(0184-74-3071) は正しい
    v = vs[0]
    assert v.number == "0184-43-2030"
    assert v.found == "にかほ市観光協会"
    assert "二次アクセス協議会事務局" in v.suggestion and "象潟合同交通" in v.suggestion
    assert "0184-43-6608" in v.found_numbers


def test_full_width_answer(book):
    text = "最新情報はにかほ市観光協会（０１８４－４３－２０３０）へ。"
    vs = _phone(contact_violations(text, book))
    assert len(vs) == 1 and vs[0].number == "0184-43-2030"
    assert text[vs[0].start:vs[0].end] == "にかほ市観光協会（０１８４－４３－２０３０）"


def test_b03_numbers_are_correctly_paired(book):
    # B03 の誤りは「提携先」という関係の方で、番号と名前の組は正しい
    assert _phone(contact_violations(B03, book)) == []


@pytest.mark.parametrize(
    "text",
    [
        "にかほ市観光協会（0184-43-6608）",
        "象潟合同交通（0184-74-3071）",
        "象潟合同交通（0184-43-2030）",
        "にかほ市観光二次アクセス協議会事務局（象潟合同交通内）0184-43-2030",
        "中島台管理棟 090-8202-2787",
        "由利森林管理署（0184-22-1076）",
        "鳥海山大物忌神社 TEL 0234-77-2301",
        "にかほ市観光課：0184-43-3230",
        "予約は遊佐町役場企画課観光物産係 0234-72-5886（平日9:00〜17:00）",
        "遊佐町企画課観光物産係（０２３４－７２－５８８６）",
        "| 御浜 | 6月中旬〜10月上旬 | 遊佐鳥海観光協会 0234-72-5666 |",
        "| 鉾立山荘 | 090-3124-2288 |",
        "登山道の倒木・崩落等は 0234-72-5886 または 0234-72-5666（遊佐町役場 企画課 観光物産係／遊佐鳥海観光協会）",
        "**鳥海山案内人の会 事務局直通: 0184-24-6346**（由利本荘市観光振興課内）",
        "**三崎公園管理棟**（三崎公園キャンプ場、にかほ市）：**0184-46-2826**",
        "鳥海山・飛島ジオパーク推進協議会（0184-62-9777）",
        "矢島総合支所矢島産業建設課 0184-55-4953",
        "架空の店（0120-000-000）",  # ナレッジに無い番号は対象外
    ],
)
def test_correct_pairs_pass(book, text):
    assert contact_violations(text, book) == []


# ---------------------------------------------------------------------------
# 市町村名・部署名の表記
# ---------------------------------------------------------------------------

S033 = "なお、同じブナ林について、秋田県側のかほ市・中島台には「あがりこ」と呼ばれる奇形ブナ林があり"
S054 = "正確な台数は各管理者（にかほ市観光課、由利本荘市矢島産業課など）や一次情報でご確認ください。"


def test_s033_truncated_city(book):
    vs = _form(contact_violations(S033, book))
    assert len(vs) == 1
    assert (vs[0].found, vs[0].suggestion) == ("かほ市", "にかほ市")
    assert S033[vs[0].start:vs[0].end] == "かほ市"


def test_s054_wrong_department(book):
    vs = contact_violations(S054, book)
    assert len(vs) == 1  # 「にかほ市観光課」は正しい
    v = vs[0]
    assert v.kind == "name_form"
    assert (v.found, v.suggestion) == ("矢島産業課", "矢島産業建設課")
    # 07編 L278 の「由利本荘市矢島産業課」は1回だけの表記で、誤記の候補として語彙から外している
    # （ナレッジ側が直されて表記が無くなれば、ただの未知の部署名として同じ指摘になる）
    if "矢島産業課" in book.department_counts:
        assert book.suspect_departments.get("矢島産業課") == "矢島産業建設課"
    assert "矢島産業課" not in book.departments


@pytest.mark.parametrize(
    ("text", "found", "good"),
    [
        ("由利本庄市の矢島口", "由利本庄", "由利本荘"),
        ("遊佐市の丸池様", "遊佐市", "遊佐町"),
        ("秋田県遊佐町吹浦", "秋田県", "山形県"),
        ("山形県にかほ市象潟町", "山形県", "秋田県"),
        ("仁賀保市", "仁賀保市", "にかほ市"),
        ("遊佐町役場企画課観光物係", "観光物係", "観光物産係"),
    ],
)
def test_name_form_variants(book, text, found, good):
    vs = _form(contact_violations(text, book))
    assert [(v.found, v.suggestion) for v in vs] == [(found, good)]


@pytest.mark.parametrize(
    "text",
    [
        "秋田県にかほ市象潟町",
        "由利本荘市矢島町",
        "山形県飽海郡遊佐町",
        "酒田市八幡総合支所",
        "にかほ市役所象潟市民サービスセンター",
        "秋田県生活環境部自然保護課",
        "遊佐町教育委員会社会教育課文化係",
        "炭焼きの歴史とは無関係です",
        "林業関係の資料",
        "由利本荘市観光振興課",
    ],
)
def test_name_form_negatives(book, text):
    assert _form(contact_violations(text, book)) == []


# ---------------------------------------------------------------------------
# 評価の回答全体（46問・64問）：監査で見つけた誤りだけを拾い、他を拾わない
# ---------------------------------------------------------------------------

SETS = [
    REPO / "eval/e2e_results/items-8-12-46/transcripts.jsonl",
    REPO / "eval/e2e_results/shishigahana-items-8-12-64/transcripts.jsonl",
]


@pytest.mark.skipif(not all(p.exists() for p in SETS), reason="評価結果が無い")
def test_audited_answers(book):
    hits = set()
    for p in SETS:
        for line in p.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            for v in contact_violations(r.get("answer") or "", book):
                hits.add((r["id"], v.kind, v.found))
    assert hits == {
        ("D03", "phone_owner", "遊佐鳥海観光協会"),
        ("E06", "phone_owner", "にかほ市観光協会"),
        ("S012", "phone_owner", "にかほ市観光協会"),
        ("S033", "name_form", "かほ市"),
        ("S054", "name_form", "矢島産業課"),
    }


def test_place_prefixed_owner_name_is_not_flagged():
    """「獅子ヶ鼻湿原の中島台管理棟」は台帳の「にかほ市 中島台管理棟」と同じ（場所を前に付けた呼び方）。S019。"""
    from app.catalog.contact_book import get_contact_book
    from app.usecases.contact_check import contact_violations

    t = "獅子ヶ鼻湿原の中島台管理棟（090-8202-2787）に問い合わせてください。"
    assert [v for v in contact_violations(t, get_contact_book()) if v.kind == "phone_owner"] == []
