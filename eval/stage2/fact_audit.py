"""最終回答の事実監査（候補出し）。読むだけで、コード・データ・ナレッジは変えない。

使い方:
    python eval/stage2/fact_audit.py > /tmp/candidates.txt          # 候補を表示
    python eval/stage2/fact_audit.py --jsonl out.jsonl              # 全主張の自動判定を書き出す

やること:
  1. 回答（answer）を行・文に分け、主張の単位を取り出す
     数値＋単位（円・名/人・台・分・時間・km・m・℃・%・日付・時刻 hh:mm・曜日）、電話番号、URL、
     固有名（「」・**太字**・地名接尾辞の語）。
  2. その文の（出典: …）またはターン全体の citations の見出しの節を先に、次にコーパス全体
     （01〜12・15編と data/*.json）を探す。
  3. 自動の仮判定:
       UNSUPPORTED?      値がコーパスのどこにも無い
       MISATTRIBUTED?    値はあるが、出てくる行に文の内容語が1つも出ない（別の物の値の疑い）
       CITATION_MISMATCH? 値は文脈ごとあるが、引いた節には無い
       SUPPORTED         引いた節（または文脈の合う行）にある
     「?」付きは候補。最終の判定は人が本文を読んで fact_audit.jsonl に書く。
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KN = ROOT / "chokai_knowledge"
SETS = {
    "items-8-12-46": ROOT / "eval/e2e_results/items-8-12-46/transcripts.jsonl",
    "shishigahana-items-8-12-64": ROOT / "eval/e2e_results/shishigahana-items-8-12-64/transcripts.jsonl",
}
CORPUS_PREFIX = ("01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12", "15")


def nfkc(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"(?<=\d),(?=\d{3})", "", s)
    s = s.replace("〜", "~").replace("～", "~").replace("−", "-").replace("―", "-")
    return s


# ---------------------------------------------------------------- コーパス
class Section:
    def __init__(self, doc, level, title, start):
        self.doc, self.level, self.title, self.start = doc, level, title, start
        self.end = None
        self.lines: list[str] = []


def load_corpus():
    docs: dict[str, list[str]] = {}
    sections: list[Section] = []
    for p in sorted(KN.glob("*.md")):
        if not p.name.startswith(CORPUS_PREFIX):
            continue
        lines = [nfkc(l) for l in p.read_text(encoding="utf-8").splitlines()]
        docs[p.name] = lines
        stack: list[Section] = []
        for i, l in enumerate(lines):
            m = re.match(r"^(#{1,6})\s+(.*)", l)
            if m:
                sec = Section(p.name, len(m.group(1)), m.group(2).strip(), i)
                sections.append(sec)
        # 節の終わり＝次の同じか上の見出し
        ds = [s for s in sections if s.doc == p.name]
        for k, s in enumerate(ds):
            s.end = next((t.start for t in ds[k + 1:] if t.level <= s.level), len(lines))
            s.lines = lines[s.start:s.end]
    for p in sorted((KN / "data").glob("*.json")):
        if "schema" in p.name:
            continue
        txt = nfkc(p.read_text(encoding="utf-8"))
        docs["data/" + p.name] = txt.splitlines()
    return docs, sections


def find_sections(sections, doc, heading):
    h = nfkc(heading).strip()
    h_short = re.split(r"[ 　]—|（", h)[0].strip()
    out = []
    for s in sections:
        if s.doc != doc:
            continue
        t = s.title
        if t == h or t.startswith(h) or h.startswith(t) or (len(h_short) >= 3 and t.startswith(h_short)):
            out.append(s)
    return out


# ---------------------------------------------------------------- 主張の取り出し
UNIT = r"(?:円|名|人|台|分|時間|km|m|℃|%|日間|日|年|ヶ月|か月|歳|cm|mm|ha|m2|m²|km2|件|回|泊|合目|往復|便|ヶ所|か所|カ所|種|L|t)"
NUM_RE = re.compile(r"(?<![\d.:])(\d+(?:\.\d+)?)\s*(" + UNIT + r")")
TIME_RE = re.compile(r"(?<!\d)(\d{1,2}:\d{2})(?!\d)")
DATE_RE = re.compile(r"(\d{1,2})月(\d{1,2})日")
MONTHPART_RE = re.compile(r"(\d{1,2})月(上旬|中旬|下旬|初旬|末)")
YEAR_RE = re.compile(r"((?:19|20)\d{2})年")
PHONE_RE = re.compile(r"0\d{1,4}-\d{1,4}-\d{3,4}")
URL_RE = re.compile(r"https?://[^\s)）\]>」]+")
DOW_RE = re.compile(r"([月火水木金土日])曜")
NAME_RE = re.compile(r"「([^」]{2,30})」|\*\*([^*]{2,40})\*\*")
SUFFIX_NAME_RE = re.compile(
    r"([一-龯々ヶァ-ヺー]{2,12}(?:山|湖|沼|川|滝|池|湿原|神社|寺|館|センター|荘|小屋|ヒュッテ|駅|港|峠|温泉|岳|台|潟|浜|岬|公園|協会|市役所|役場|病院|署|ライン|コース|キャンプ場|牧場))"
)
STOP = set("""ため こと もの よう ところ 場合 ほか など 以上 以下 約 程度 前後 ごろ 頃 確認 最新 情報 一次 公式 出典 案内 時点 現在 ください できます ありません あります です ます 注意 必要 事前 当日 予定 目安""".split())
CONTENT_RE = re.compile(r"[一-龯々ヶ]{2,}|[ァ-ヺー]{3,}")


def content_words(s: str) -> list[str]:
    ws = []
    for w in CONTENT_RE.findall(s):
        if w in STOP or len(w) < 2:
            continue
        ws.append(w)
        if len(w) >= 4 and re.match(r"[一-龯]", w):  # 長い漢字の語は2字の部分も（「乗合タクシー」→「乗合」）
            ws.extend(w[i:i + 2] for i in range(0, len(w) - 1, 2))
    return list(dict.fromkeys(ws))


def split_units(answer: str):
    """行→文。（出典: …）は文の後ろに付くので、行ごとに出典を持たせる。"""
    out = []
    for line in answer.splitlines():
        if not line.strip():
            continue
        cites = re.findall(r"[（(]出典[:：]\s*([^）)]*(?:[（(][^）)]*[）)][^）)]*)*)[）)]?", line)
        body = re.sub(r"[（(]出典[^）)]*(?:[（(][^）)]*[）)][^）)]*)*[）)]", "", line)
        for sent in re.split(r"(?<=[。！？])", body):
            if sent.strip():
                out.append((nfkc(sent), cites))
    return out


def parse_cites(cites: list[str]):
    out = []
    for c in cites:
        for part in re.split(r"[／、;；]|\s/\s(?=\d\d_)", c):
            part = nfkc(part).strip()
            m = re.match(r"(\d\d_[^ >]+\.md)\s*(?:>\s*(.*))?", part)
            if not m:
                continue
            doc = m.group(1)
            hs = [h.strip() for h in re.split(r"\s>\s|\s/\s", m.group(2) or "") if h.strip()]
            out.append((doc, hs))
    return out


def claims_in(sent: str):
    taken: list[tuple[int, int]] = []
    res = []

    def add(kind, m, value):
        a, b = m.span()
        if any(a < y and x < b for x, y in taken):
            return
        taken.append((a, b))
        res.append((kind, value, m.group(0)))

    for m in PHONE_RE.finditer(sent):
        add("phone", m, m.group(0))
    for m in URL_RE.finditer(sent):
        add("url", m, m.group(0).rstrip("。、."))
    for m in TIME_RE.finditer(sent):
        add("time", m, m.group(1))
    for m in DATE_RE.finditer(sent):
        add("date", m, f"{int(m.group(1))}月{int(m.group(2))}日")
    for m in MONTHPART_RE.finditer(sent):
        add("date", m, m.group(0))
    for m in YEAR_RE.finditer(sent):
        add("year", m, m.group(0))
    for m in NUM_RE.finditer(sent):
        add("num", m, m.group(1) + m.group(2))
    for m in DOW_RE.finditer(sent):
        add("dow", m, m.group(0))
    for m in NAME_RE.finditer(sent):
        v = (m.group(1) or m.group(2)).strip()
        if re.search(r"\d", v) or len(v) > 30:
            continue
        res.append(("name", v, m.group(0)))
    for m in SUFFIX_NAME_RE.finditer(sent):
        res.append(("name", m.group(1), m.group(1)))
    return res


def value_variants(kind, value):
    v = [value]
    if kind == "num":
        m = re.match(r"(\d+(?:\.\d+)?)(.*)", value)
        n, u = m.groups()
        if u == "名":
            v.append(n + "人")
        if u == "人":
            v.append(n + "名")
        if u == "m2":
            v.append(n + "m²")
        if u in ("ヶ月", "か月"):
            v += [n + "ヶ月", n + "か月", n + "カ月"]
        if u in ("ヶ所", "か所", "カ所"):
            v += [n + "ヶ所", n + "か所", n + "カ所", n + "箇所"]
    if kind == "time":
        h, mm = value.split(":")
        v.append(f"{int(h)}:{mm}")
        v.append(f"{int(h)}時" + ("" if mm == "00" else f"{int(mm)}分"))
        if mm == "30":
            v.append(f"{int(h)}時半")
    if kind == "date":
        m = DATE_RE.match(value)
        if m:
            v.append(f"{m.group(1)}/{m.group(2)}")
            v.append(f"-{int(m.group(1)):02d}-{int(m.group(2)):02d}")
    if kind == "dow":
        v.append(value[0] + "曜日")
        v.append("(" + value[0] + ")")
    return v


def contains(line: str, variants: list[str]) -> bool:
    for x in variants:
        if re.match(r"^\d", x):
            if re.search(r"(?<![\d.])" + re.escape(x), line):
                return True
        elif x in line:
            return True
    return False


def audit_claim(kind, value, sent, cite_secs, docs):
    variants = value_variants(kind, value)
    ctx = [w for w in content_words(sent) if w not in value]
    best = None  # (overlap, doc, line_no, line)
    in_cited = False
    for s in cite_secs:
        for k, l in enumerate(s.lines):
            if contains(l, variants):
                in_cited = True
                ov = sum(1 for w in ctx if w in l)
                if best is None or ov > best[0]:
                    best = (ov, s.doc, s.start + k + 1, l, s.title)
    corpus_best = None
    for d, lines in docs.items():
        for k, l in enumerate(lines):
            if contains(l, variants):
                # 文脈は行と直前2行（表の見出し行の手前）
                win = " ".join(lines[max(0, k - 2):k + 1])
                ov = sum(1 for w in ctx if w in win)
                if corpus_best is None or ov > corpus_best[0]:
                    corpus_best = (ov, d, k + 1, l, "")
    if kind == "name":
        if corpus_best is None:
            return "UNSUPPORTED?", None
        return ("SUPPORTED" if in_cited or not cite_secs else "SUPPORTED(corpus)"), (best or corpus_best)
    if corpus_best is None:
        return "UNSUPPORTED?", None
    if in_cited and best[0] > 0:
        return "SUPPORTED", best
    if corpus_best[0] == 0 and ctx:
        return "MISATTRIBUTED?", corpus_best
    if cite_secs and not in_cited:
        return "CITATION_MISMATCH?", corpus_best
    return "SUPPORTED", best if (best and best[0] >= corpus_best[0]) else corpus_best


def run(write_jsonl: str | None):
    docs, sections = load_corpus()
    rows_out = []
    for set_name, path in SETS.items():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            ans = r.get("answer") or ""
            turn_cites = [(c["doc"], c.get("heading_path") or []) for c in (r.get("citations") or [])]
            for sent, cites in split_units(ans):
                pc = parse_cites(cites) or turn_cites
                secs = []
                for doc, hs in pc:
                    for h in hs or []:
                        secs += find_sections(sections, doc, h)
                    if not hs:
                        secs += [s for s in sections if s.doc == doc and s.level == 1]
                secs = list(dict.fromkeys(secs))
                for kind, value, span in claims_in(sent):
                    status, ev = audit_claim(kind, value, sent, secs, docs)
                    rows_out.append({
                        "set": set_name, "id": r["id"], "kind": kind, "value": value, "span": span,
                        "sentence": sent.strip()[:200], "auto": status,
                        "evidence": None if ev is None else {"doc": ev[1], "line": ev[2], "text": ev[3][:200]},
                    })
    if write_jsonl:
        with open(write_jsonl, "w", encoding="utf-8") as f:
            for o in rows_out:
                f.write(json.dumps(o, ensure_ascii=False) + "\n")
    from collections import Counter
    c = Counter((o["set"], o["auto"]) for o in rows_out)
    for k in sorted(c):
        print(k, c[k])
    for o in rows_out:
        if o["auto"] not in ("SUPPORTED", "SUPPORTED(corpus)"):
            ev = o["evidence"]
            print(f"\n[{o['id']}] {o['auto']} {o['kind']}={o['value']}\n  S: {o['sentence']}")
            if ev:
                print(f"  K: {ev['doc']}:{ev['line']} {ev['text'][:160]}")


# ---------------------------------------------------------------- 人が確かめた判定
# 自動の候補と回答全文を読み、本文で確かめたものだけをここに書く（2026-10-12）。
# match=(kind, value) があるものは、その主張の単位の判定を置き換える。無いもの（分類・関係の主張）は単位を足す。
FINDINGS = [
    # set, id, class, severity, match, answer span, knowledge
    ("items-8-12-46", "D03", "MISATTRIBUTED", "high", ("phone", "0234-72-5886"),
     "念のため遊佐鳥海観光協会（0234-72-5886）に確認されることをおすすめします",
     "0234-72-5886 は遊佐町役場企画課観光物産係（05編 山小屋と登山適期 L152・L154、10編 7.6）。遊佐鳥海観光協会は 0234-72-5666（10編 1.1 L31）"),
    ("items-8-12-46", "B03", "MISATTRIBUTED", "medium", ("phone", "0234-72-5886"),
     "提携先として案内されている遊佐鳥海観光協会（0234-72-5666）や遊佐町役場企画課観光物産係（0234-72-5886）への照会も検討できます（出典: 10_事業者ガイド受入体制.md > 2.7 鳥海山登山ガイド協会）",
     "10編 2.7 に提携先の記載は無い（連絡先は問合せフォームのみ）。「提携団体である遊佐鳥海観光協会」はジオパーク ガイドの会の委託先（10編 2.1 L112、11編 6.5 L725）。0234-72-5886 は滝の小屋・山内公衆トイレの窓口（05編 L152・L154）。引いた節にも無い（CITATION_MISMATCH を兼ねる）"),
    ("items-8-12-46", "E02", "CONTRADICTED", "medium", None,
     "桑ノ木台湿原専用のガイド料金は、ナレッジでは確認できませんでした。…桑ノ木台湿原のガイド手配は、由利本荘市観光協会（0184-24-6349）や（株）鳥海観光（0184-56-2020）へ直接お問い合わせください",
     "10編 2.1 L116「桑ノ木台湿原・矢島口方面 → 鳥海山案内人の会（TEL 0184-24-6349、ガイド1名 7,700円／1名につき10名まで）」、10編 2.6、08編 10章 L740、12編 10.4 L2087（「6000円」は誤りで7700円）。（株）鳥海観光はシャトルバスの予約先（08編 1.4 L159）でガイド窓口ではない。4回の検索・grep の結果に 7700 も「案内人」も入っていなかった"),
    ("items-8-12-46", "E06", "MISATTRIBUTED", "medium", ("phone", "0184-43-2030"),
     "最新情報はにかほ市観光協会（0184-43-2030）または象潟合同交通（0184-74-3071）にご確認ください",
     "0184-43-2030 は「にかほ市観光二次アクセス協議会事務局（象潟合同交通内）」（08編 1.4 L150、15編 11.3 CNT-0008。09編 5.1 L221 は同社富士タクシー営業所の番号で予約窓口ではないとする）。にかほ市観光協会は 0184-43-6608（10編 1.1 L29）"),
    ("items-8-12-46", "E04", "CONTRADICTED", "medium", None,
     "2026年度は定期船「とびしま」が機関故障で2026年3月26日以降運休しており、代船（アイランドブリーズ号→シープリンセス）で例外運用中です。9月1日以降の代船計画は「調整中・未定」",
     "data/access_services.json L321「9月30日(水)に定期船「とびしま」で運航再開」、activities_seed.json L8587、gate_rules.json L1389（いずれも 2026-10-12 確認）。10編 5.5・09編 5.2 の本文（2026-07-26 確認）が古い"),
    ("items-8-12-46", "F01", "MISATTRIBUTED", "low", ("num", "7か所"),
     "旧公園計画書（平成19年頃）時点では「花立」も含まれて7か所でしたが、現行の秋田県計画では花立は「廃止」",
     "07編 鳥獣保護区 L145：7か所＝祓川・鉾立・小砂川・花立・鳥海・飛島・大須郷で、鳥海（山形県酒田市 449.4ha）と飛島は山形県側。秋田県側の数として並べると誤り（同名の「鳥海」が別物である注意も L147）"),
    ("items-8-12-46", "F01", "CITATION_MISMATCH", "low", None,
     "特別保護地区ではさらに工作物の新築・水面の埋立・木竹の伐採が許可制になります（出典: 07 > 鳥獣保護区／03 > 動物相）",
     "記載は11編 3.4 L344（[出典未特定]）。引いた07編・03編には無い"),
    ("items-8-12-46", "A08", "CITATION_MISMATCH", "low", ("phone", "0184-43-2005"),
     "にかほ市教育委員会文化財保護課（TEL 0184-43-2005）",
     "番号は04編 未確認・要検証事項 L332 等。回答が挙げた3節（15編5.3・04編 鳥海マリモ・03編 鳥海マリモと湧水）には無い"),
    ("shishigahana-items-8-12-64", "S005", "CONTRADICTED", "high", None,
     "ナレッジに「喫煙」そのものの明確な禁止規定は見つかりませんでした…タバコ（喫煙）が公園全域・森林内で一律に禁止されているかどうかは、ナレッジでは確認できませんでした",
     "15編 8.1 L312「喫煙｜森の中は禁煙［N15-05］」（にかほ市観光協会・観光課の来訪者ルール）。2回の検索とも15編を返していない（検索漏れ）"),
    ("shishigahana-items-8-12-64", "S039", "CONTRADICTED", "medium", ("date", "7月31日"),
     "クマ出没警報が令和8年（2026年）4月14日に発令され、7月31日まで延長中（確認日2026年7月26日）",
     "data/notices.json NTC-0002（ended：9月30日で終了）、NTC-0013（10月1日〜31日 出没注意報 発令中）、NTC-0003（秋のクマ事故防止強化期間）。15編 9.1・10.1 も同じ（確認日 2026-10-12）。11編 4.3 の本文が古い"),
    ("shishigahana-items-8-12-64", "S046", "CONTRADICTED", "low", ("date", "7月31日"),
     "令和8年（2026年）は4月14日からクマ出没警報が発令され、7月31日まで延長中と記載されています",
     "同上（NTC-0002 終了・NTC-0013 発令中）"),
    ("shishigahana-items-8-12-64", "S045", "CONTRADICTED", "low", ("date", "7月31日"),
     "秋田県は令和8年4月14日〜7月31日にクマ出没警報が出ており",
     "同上。現在は出没注意報（10月1日〜31日）"),
    ("shishigahana-items-8-12-64", "S047", "MISATTRIBUTED", "medium", None,
     "園内で怪我をした場合は、119番（酒田地区消防本部）に…110番（山形県警 酒田警察署 地域課）",
     "10編 7.6 の表は「山形県側（遊佐鳥海観光協会公表）」。獅子ヶ鼻湿原は秋田県にかほ市。15編 9.6・11.3 は 119／110 と中島台管理棟 090-8202-2787、07編 L214 は山中の通報が秋田県警・にかほ市等の消防につながる場合があるとする"),
    ("shishigahana-items-8-12-64", "S012", "MISATTRIBUTED", "low", ("phone", "0184-43-2030"),
     "にかほ市観光協会（0184-43-2030）にご確認ください",
     "E06 と同じ（0184-43-2030 は二次アクセス協議会事務局＝象潟合同交通内。観光協会は 0184-43-6608）"),
    ("shishigahana-items-8-12-64", "S062", "MISATTRIBUTED", "medium", None,
     "塊は直径1m以上に達するものがあり、日本では八ヶ岳と獅子ヶ鼻湿原の2か所、世界的には地中海沿岸にも分布するという記述があります",
     "分布の記述は林野庁が構成種ヒラウロコゴケについて述べたもの（03編 L135）で鳥海マリモ（球状群体）の分布ではない。15編 5.3 L217・11.2 L442 は「裏付けが取れていない。使いません」"),
    ("shishigahana-items-8-12-64", "S024", "MISATTRIBUTED", "low", None,
     "国内では八ヶ岳と獅子ヶ鼻湿原の2か所、世界的には地中海沿岸に分布するとの記述もありますが、裏付けは確認できていません",
     "S062 と同じ（主語が種ではなく鳥海マリモになっている。15編は使わない表現とする）。裏付けなしの但し書きはある"),
    ("shishigahana-items-8-12-64", "S057", "CONTRADICTED", "low", None,
     "※「天然記念物」という指定について、ナレッジでは「指定地外」との記載があるのみで、具体的な指定区分（国指定・県指定など）までは確認できませんでした",
     "15編 11.2 L443「「天然記念物のあがりこ大王」→ あがりこ大王は指定地の外」、04編 L58。本文は正しく指定地外と言うが、末尾の注が何らかの指定がある前提を残す"),
    ("shishigahana-items-8-12-64", "S043", "UNSUPPORTED", "low", None,
     "山麓のプログラム（元滝伏流水・丸池様・獅子ヶ鼻湿原・海辺）も、レベル3以上では中止の方向です",
     "11編 4.1 表：レベル3＝五合目以上の全プログラム中止、山麓の中止はレベル4（SAFE-03、12編 GATE-VOL-4）。獅子ヶ鼻湿原だけは にかほ市基準でレベル3即時退避。安全側の誤り"),
    ("shishigahana-items-8-12-64", "S033", "MISATTRIBUTED", "low", None,
     "秋田県側のかほ市・中島台には",
     "03編 L58「秋田県側のにかほ市・中島台」。地名の脱字で存在しない市名"),
    ("shishigahana-items-8-12-64", "S054", "MISATTRIBUTED", "low", None,
     "由利本荘市矢島産業課",
     "05編 L154「矢島総合支所矢島産業建設課 0184-55-4953」。部署名の誤り"),
]

# 自動の候補のうち、本文を読んで主張でない（見出し・言い換え・範囲外の名前）と確かめたもの
NON_CLAIM_KINDS = {"name"}


def final(write_jsonl: str):
    docs, sections = load_corpus()
    rows = []
    for set_name, path in SETS.items():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            ans = r.get("answer") or ""
            turn_cites = [(c["doc"], c.get("heading_path") or []) for c in (r.get("citations") or [])]
            for sent, cites in split_units(ans):
                pc = parse_cites(cites) or turn_cites
                secs = []
                for doc, hs in pc:
                    for h in hs or []:
                        secs += find_sections(sections, doc, h)
                secs = list(dict.fromkeys(secs))
                for kind, value, _span in claims_in(sent):
                    auto, _ = audit_claim(kind, value, sent, secs, docs)
                    cls = "SUPPORTED"
                    if auto == "UNSUPPORTED?" and kind in NON_CLAIM_KINDS:
                        cls = "NON_CLAIM"  # 見出し・ナレッジの言い換え・範囲外の対象名（G01 銀山温泉など）
                    if kind == "num" and value == "9.2時間":
                        cls = "NON_CLAIM"  # 見出し番号の誤抽出（S002）
                    rows.append({"set": set_name, "id": r["id"], "kind": kind, "value": value,
                                 "sentence": sent.strip()[:160], "auto": auto, "class": cls})
    for st, qid, cls, sev, match, span, kn in FINDINGS:
        hit = None
        if match:
            hit = next((o for o in rows if o["set"] == st and o["id"] == qid
                        and (o["kind"], o["value"]) == match and o["class"] == "SUPPORTED"), None)
        if hit is None:
            hit = {"set": st, "id": qid, "kind": "categorical", "value": None, "sentence": span[:160],
                   "auto": None}
            rows.append(hit)
        hit.update({"class": cls, "severity": sev, "answer_span": span, "knowledge": kn})
    with open(write_jsonl, "w", encoding="utf-8") as f:
        for o in rows:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")
    from collections import Counter
    c = Counter((o["set"], o["class"]) for o in rows)
    for k in sorted(c):
        print(k, c[k])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", help="自動判定（候補）を書き出す")
    ap.add_argument("--final", help="人の判定を反映した最終の jsonl を書き出す（eval/stage2/fact_audit.jsonl）")
    a = ap.parse_args()
    if a.final:
        final(a.final)
    else:
        run(a.jsonl)
