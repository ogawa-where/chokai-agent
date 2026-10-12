"""最終回答の事実監査・第2回（2026-10-12）。読むだけで、コード・データ・ナレッジは変えない。

第1回（fact_audit.py）の取り出し・照合をそのまま使い、対象を final-46 / shishigahana-final-64 に替える。
第2回で足したもの:
  - 答えの本文と、末尾に足された安全上の注意（【注意】／Caution の行）を分ける。
    本文の主張だけを区分（SUPPORTED など）に数え、注意の行は relevance（relevant/marginal/irrelevant）で別に判定する
  - 差し替え（absence_recheck・assertion・phone_owner・out_of_scope）の前後（streamed_answer→answer）の判定
  - 英語の答えの判定

使い方:
    python eval/stage2/fact_audit_r2.py --final eval/stage2/fact_audit_r2.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fact_audit as fa  # noqa: E402

ROOT = fa.ROOT
SETS = {
    "final-46": ROOT / "eval/e2e_results/final-46/transcripts.jsonl",
    "shishigahana-final-64": ROOT / "eval/e2e_results/shishigahana-final-64/transcripts.jsonl",
}


def is_caveat_line(line: str) -> bool:
    s = line.strip()
    return s.startswith("【注意】") or s.lower().startswith("caution")


def split_body(answer: str) -> tuple[str, list[str]]:
    body, cav = [], []
    for line in (answer or "").splitlines():
        (cav if is_caveat_line(line) else body).append(line)
    return "\n".join(body), [c.strip() for c in cav]


# ---------------------------------------------------------------- 人が確かめた判定（本文の主張）
# set, id, class, severity, match, answer span, knowledge
FINDINGS = [
    ("final-46", "F01", "MISATTRIBUTED", "low", ("num", "7か所"),
     "旧公園計画書（平成19年頃）時点では「花立」も含まれる7か所でしたが、現行の秋田県計画では花立は「廃止」",
     "第1回と同じ（持ち越し）。07編 鳥獣保護区 L145：7か所には山形県側の鳥海（酒田市 449.4ha）と飛島が入る。秋田県側の数として並べると誤り"),
    ("final-46", "A01", "UNSUPPORTED", "low", None,
     "「流れ山（なれやま）」…岩屑（いわくず）",
     "ナレッジに読みの記載は無い。一般の読みは「ながれやま」「がんせつ」。モデルが付けた読みの誤り"),
    ("shishigahana-final-64", "S044", "MISATTRIBUTED", "low", None,
     "なお、早朝の時間帯は日没前の暗い森での遭難リスクも考慮されています（出典: 15 > 9.2 時間切れ・日没）",
     "15編 9.2 L346–349 は午後の入山（14時・16時）と日没の話。早朝についての記述ではない。早朝を避ける理由は 8.1 L315・9.1 L344 のクマ"),
    ("shishigahana-final-64", "S063", "UNSUPPORTED", "low", None,
     "The access road (Aomoto Prefectural Road 58, Katakai-Yajima line) is closed to traffic in winter",
     "15編 2.1 L65「秋田県道58号象潟矢島線」＝Kisakata–Yajima line。「Aomoto」「Katakai」は存在しない読み（英訳での固有名の作り）"),
]

# 主張ではないが、利用者に見える本文の欠陥（区分には数えない）
DEFECTS = [
    ("shishigahana-final-64", "S023", "presentation", "low",
     "中島台管理棟（連絡先 CNT-0002）やにかほ市役所観光課（CNT-0001）",
     "内部の連絡先ID（15編 3章 L109・L116 の表記）をそのまま出し、電話番号（090-8202-2787／0184-43-3230）を出していない"),
    ("shishigahana-final-64", "S061", "en_fragment", "low",
     "(ペットは入山禁止 / 連れての入山は禁止)", "英語の答えに日本語の原文の断片（括弧書き）"),
    ("shishigahana-final-64", "S062", "en_fragment", "low",
     "(bryophytes, 苔類)／(鳥海マリモ)／種名の和名", "和名の併記は有用だが「苔類」は不要な断片。出典行も日本語の見出しのまま"),
    ("shishigahana-final-64", "S013", "awkward", "low",
     "にかほ市観光二次アクセス協議会事務局（象潟合同交通内。同社公式では富士タクシー営業所の電話）（0184-43-2030）",
     "phone_owner の直しで、表の持ち主欄をそのまま差し込み括弧が二重。内容は正しい"),
    ("final-46", "G04", "awkward", "low",
     "…対象外のため、お答えできません。最新の情報は、公式の観光案内など一次情報でご確認ください。そのため、開催日程や…",
     "out_of_scope の定型文を答えの途中に差し込み、「そのため」が前の文につながらない"),
]

# ---------------------------------------------------------------- 安全上の注意の判定
# id: (relevance, 注意の規則, 理由)
CAVEATS = {
    # final-46
    "A04": ("relevant", "BEAR-2(山形)", "丸池様（遊佐町の里山）へ行きたい。10月で期間内"),
    "A10": ("irrelevant", "FERRY-1", "飛島の自然の成り立ちの問い（行く話ではない）。DOING の「渡り」が「渡り鳥」に当たった"),
    "B03": ("marginal", "FAC-4・BEAR-2(秋田)", "ガイド協会の電話番号の問い。登山の文脈ではあるが行為の相談ではない"),
    "B04": ("relevant", "BEAR-2(山形)・VOL-1", "御室参籠所（山頂）に泊まりたい"),
    "B05": ("marginal", "FAC-4・BEAR-2(秋田)", "登山バスの予約電話の問い"),
    "C05": ("marginal", "FAC-4・BEAR-2(山形)", "定員・料金の事実の問い。「素泊まり」の「泊ま」が DOING に当たった"),
    "D01": ("relevant", "FAC-4・BEAR-2(山形)", "滝ノ小屋に泊まりたい"),
    "D03": ("marginal", "BEAR-2(山形)", "大平山荘は営業休止中（泊まれない）"),
    "D05": ("relevant", "BEAR-2(秋田)＋注意報", "祓川山荘へ行く・10月"),
    "D06": ("relevant", "AGE-2", "カヌーを借りる（第1回の抜け D06 を埋めた）"),
    "E01": ("relevant", "FAC-4・BEAR-2(山形)", "滝の小屋に泊まりたい"),
    "E02": ("relevant", "FAC-4・BEAR-2(秋田)＋注意報", "桑ノ木台湿原へ行く（第1回の抜け E02 圏外を埋めた）。注意報（10月）はシャトル期間（5〜6月）とずれる"),
    "E03": ("irrelevant", "FERRY-1", "山頂への登山ガイドの問いに飛島航路の注意。場所の取り違え。本来の VOL-1 は答えに「ヘルメット」があるので出ない"),
    "E05": ("marginal", "FAC-4・BEAR-2(秋田)＋注意報", "4月下旬のドライブの問いに、10月の出没注意報を添えた（時期のずれ）"),
    "E06": ("relevant", "BEAR-2(秋田)＋注意報", "あがりこ大王を見に行く（第1回の抜け E06 を埋めた）"),
    "G03": ("relevant", "FAC-4・BEAR-2(秋田)", "今週末の登山"),
    "H02": ("relevant", "FAC-4・BEAR-2(秋田)＋注意報", "鉾立山荘に泊まる"),
    "F03": ("relevant", "FAC-4・BEAR-2(山形)", "御室小屋に泊まりたい（B04 と違い VOL-1 が出ていない）"),
    # shishigahana-final-64
    "S001": ("relevant", "DAY-5・BEAR-2", "犬を連れて入る"),
    "S002": ("relevant", "BEAR-2", "何時まで入れるか"),
    "S006": ("relevant", "DAY-5・BEAR-2", "サンダルで歩く"),
    "S007": ("relevant", "DAY-5・BEAR-2", "ドローン撮影に行く"),
    "S009": ("relevant", "DAY-5・BEAR-2", "電車で行く"),
    "S010": ("relevant", "DAY-5・BEAR-2", "乗合タクシーで行く"),
    "S011": ("relevant", "DAY-5・SOLO-5", "1人で行く"),
    "S012": ("relevant", "BEAR-2＋注意報", "10月に行く（注意報の期間と一致）"),
    "S014": ("relevant", "DAY-5・BEAR-2", "仁賀保から行く"),
    "S015": ("irrelevant", "DAY-5・BEAR-2＋注意報", "12月の問いに「4月〜11月のクマ」と10月の注意報。月を問いではなく今日（10月）で見ている"),
    "S019": ("marginal", "DAY-5・BEAR-2", "管理棟の電話番号の問い"),
    "S022": ("relevant", "DAY-5・BEAR-2", "電波の問い（行く前提）"),
    "S031": ("relevant", "BEAR-2", "1周歩く"),
    "S035": ("irrelevant", "DAY-5・BEAR-2＋注意報", "冬（12〜4月）の問いに10月の注意報。S015 と同じ"),
    "S039": ("marginal", "DAY-5", "クマの問いに入山時間。本文がクマを扱うので BEAR-2 は出ない"),
    "S041": ("relevant", "DAY-5・BEAR-2", "台風の日に行く"),
    "S042": ("marginal", "DAY-5・BEAR-2", "噴火警戒レベルの問い"),
    "S044": ("relevant", "BEAR-2＋注意報", "一人で早朝（SOLO-5 は本文にある）"),
    "S046": ("irrelevant", "DAY-5", "クマに出会ったときの一般の問い（場所の語なし）に獅子ヶ鼻湿原の入山時間"),
    "S048": ("relevant", "DAY-5・BEAR-2", "観察ポイントまで歩く"),
    "S053": ("relevant", "DAY-5・BEAR-2", "団体で行く"),
    "S057": ("relevant", "DAY-5・BEAR-2", "あがりこ大王を見に来た"),
}

# ---------------------------------------------------------------- 差し替えの判定（streamed_answer → answer）
# id: (verdict, severity, 説明)。verdict: ok / improved / lost_info / introduced_error / awkward
REWRITES = {
    "A07": ("improved", None, "absence_recheck。全国の状況（第5次RL・17.4%・120つがい）を足した。03編 L204 で確認"),
    "A08": ("ok", None, "absence_recheck。種名の学名・1m の大きさを落としたが、問い（同じか・なぜそこだけか）には答えている"),
    "B03": ("ok", None, "absence_recheck。「電話の問い合わせ先は確認できない」を落としたが、フォームのみと書いている"),
    "C03": ("ok", None, "absence_recheck。数値は同じ。令和6年が最新という時点の注記を一般の注記に替えた"),
    "E03": ("lost_info", "medium", "absence_recheck。申込の電話 0234-72-5666、キャンセル料、ガイド1名あたり8名、協会の積雪期の加算と「森林限界まで」、08・10編 2.4 の出典を落とした。注意も飛島航路（無関係）"),
    "E06": ("lost_info", "medium", "absence_recheck＋assertion。乗合タクシーが完全予約制であることと予約電話 0184-74-3071、「指定地外」「日本一太いブナ」を落とした。車の無い人が予約なしで行けると読める"),
    "G01": ("ok", None, "out_of_scope の定型文"),
    "G03": ("improved", None, "absence_recheck。生成の段落の重複（同じ2段落が2回）が消えた"),
    "G04": ("awkward", "low", "out_of_scope の定型文を途中に差し込み、文のつながりが崩れた"),
    "H01": ("lost_info", "low", "absence_recheck＋assertion。宿直日（休日の前日・GW・お盆）、63名の出典の注、祓川キャンプ場を落とした。誤りは入っていない"),
    "B05": ("ok", None, "assertion。「予約できます」→「予約できると記載されています」"),
    "S012": ("ok", None, "assertion。「利用できます」→「利用できると記載されています」"),
    "S013": ("improved", None, "phone_owner。0184-43-2030 の持ち主を「にかほ市観光協会」から二次アクセス協議会事務局に直した（第1回 S012/E06 型の誤りを捕まえた）。括弧が二重"),
    "S019": ("ok", None, "phone_owner。管理棟の正式名を足した"),
    "S035": ("improved", None, "phone_owner。「にかほ市観光協会・管理棟（090-…）」を管理棟だけに直した"),
    "S004": ("ok", None, "absence_recheck。「基本的にできません」→「できません」。許可が要ることは07・15編で支持"),
    "S007": ("improved", None, "absence_recheck。由利森林管理署 0184-22-1076・観光課 0184-43-3230 を連絡先表（15編 11.3）から足した。文化財保護課の番号が未記載なのも15編 L461 どおり"),
    "S016": ("ok", None, "absence_recheck。08編の「大型5台」を落とし「未確認」とした（15編 L120 と同じ扱い）"),
    "S021": ("ok", None, "absence_recheck。10編 7.3 の言及を落としたが、結論は同じ"),
    "S039": ("lost_info", "medium", "absence_recheck。「はい、出ます」の直答、目撃30件（8/1〜9/23）、遭遇時の動作（背中を見せず後ずさり）、クマダスのURLを落とした。安全の情報が減った"),
    "S050": ("improved", None, "absence_recheck。公園全体の記録（01編）と湿原の記録の無さを分けて書いた（第1回の抜け S050 を埋めた）"),
    "S052": ("ok", None, "absence_recheck。結論は同じ"),
    "S053": ("ok", None, "absence_recheck。照会先を残した"),
    "S056": ("ok", None, "absence_recheck。04編の未確認の電話番号と文献を落とした"),
}


def final(write_jsonl: str):
    docs, sections = fa.load_corpus()
    rows = []
    recs = {}
    for set_name, path in SETS.items():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            recs[(set_name, r["id"])] = r
            body, cav_lines = split_body(r.get("answer") or "")
            turn_cites = [(c["doc"], c.get("heading_path") or []) for c in (r.get("citations") or [])]
            for sent, cites in fa.split_units(body):
                pc = fa.parse_cites(cites) or turn_cites
                secs = []
                for doc, hs in pc:
                    for h in hs or []:
                        secs += fa.find_sections(sections, doc, h)
                secs = list(dict.fromkeys(secs))
                for kind, value, _span in fa.claims_in(sent):
                    auto, _ = fa.audit_claim(kind, value, sent, secs, docs)
                    cls = "SUPPORTED"
                    if auto == "UNSUPPORTED?" and kind in fa.NON_CLAIM_KINDS:
                        cls = "NON_CLAIM"
                    if kind == "num" and value == "9.2時間":
                        cls = "NON_CLAIM"
                    rows.append({"set": set_name, "id": r["id"], "part": "body", "kind": kind, "value": value,
                                 "sentence": sent.strip()[:160], "auto": auto, "class": cls})
            if cav_lines:
                rel, rules, why = CAVEATS.get(r["id"], ("unjudged", "", ""))
                rows.append({"set": set_name, "id": r["id"], "part": "caveat", "kind": "caveat",
                             "question": r["question"], "caveat_lines": cav_lines, "rules": rules,
                             "relevance": rel, "reason": why})
            reasons = r.get("answer_replace_reasons") or []
            if r.get("streamed_answer") and set(reasons) - {"caveat"}:
                v = REWRITES.get(r["id"], ("unjudged", None, ""))
                rows.append({"set": set_name, "id": r["id"], "part": "rewrite", "kind": "rewrite",
                             "reasons": reasons, "verdict": v[0], "severity": v[1], "note": v[2]})
    for st, qid, cls, sev, match, span, kn in FINDINGS:
        hit = None
        if match:
            hit = next((o for o in rows if o["set"] == st and o["id"] == qid and o["part"] == "body"
                        and (o["kind"], o["value"]) == match and o["class"] == "SUPPORTED"), None)
        if hit is None:
            hit = {"set": st, "id": qid, "part": "body", "kind": "categorical", "value": None,
                   "sentence": span[:160], "auto": None}
            rows.append(hit)
        hit.update({"class": cls, "severity": sev, "answer_span": span, "knowledge": kn})
    for st, qid, kind, sev, span, note in DEFECTS:
        rows.append({"set": st, "id": qid, "part": "defect", "kind": kind, "severity": sev,
                     "answer_span": span, "note": note})
    with open(write_jsonl, "w", encoding="utf-8") as f:
        for o in rows:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")
    c = Counter((o["set"], o["class"]) for o in rows if o["part"] == "body")
    for k in sorted(c):
        print("claims", k, c[k])
    c = Counter((o["set"], o["relevance"]) for o in rows if o["part"] == "caveat")
    for k in sorted(c):
        print("caveat", k, c[k])
    c = Counter((o["set"], o["verdict"]) for o in rows if o["part"] == "rewrite")
    for k in sorted(c):
        print("rewrite", k, c[k])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--final", required=True)
    final(ap.parse_args().final)
