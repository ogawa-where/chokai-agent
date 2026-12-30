"""使い捨て backend（up.sh）に想定質問を投げ、答えを JSONL に残す。1 問 1 会話（続きの質問は turns に並べる）。
使い方: python3 eval/live_qa/run.py eval/live_qa/questions.jsonl out.jsonl
"""

import json
import os
import sys
import time
import uuid

import httpx

BASE = os.environ.get("EVAL_BASE", "http://127.0.0.1:8190")


def chat(client, conv, text):
    t0 = time.time()
    body = {"message": text, **({"conversation_id": conv} if conv else {})}
    out = {"text": "", "plan": None, "events": []}
    with client.stream("POST", f"{BASE}/chat", json=body, timeout=300) as r:
        conv = conv or int(r.headers.get("x-conversation-id") or 0) or None
        event = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: ") and event:
                data = json.loads(line[6:])
                out["events"].append(event)
                if event == "token":
                    out["text"] += data.get("text", "")
                elif event == "plan":
                    out["plan"] = data
                elif event == "done":
                    out["cards"] = [c.get("kind") for c in data.get("cards", [])]
    out["seconds"] = round(time.time() - t0, 1)
    out.pop("events")
    return conv, out


def advance_plan(client, conv, plan, turns):
    """先頭の選択肢を最大8回押し、次の利用者発話より先に聞き取りを進める。"""
    previous_question = None
    for _ in range(8):
        if not plan or not (plan.get("status") or "").startswith("need_"):
            break
        question = plan.get("question") or {}
        options = question.get("options") or []
        signature = (
            plan.get("status"),
            question.get("key"),
            question.get("text"),
            json.dumps(options, sort_keys=True, ensure_ascii=False),
            json.dumps(plan.get("date_chips") or [], sort_keys=True),
        )
        if signature == previous_question:
            if turns:
                turns[-1]["stuck"] = True
            break
        previous_question = signature
        options = [o for o in options if o.get("action", {}).get("chip_id") != "origin:here"]
        if not options and plan.get("status") == "need_date" and plan.get("date_chips"):
            chip = plan["date_chips"][0]
            options = [
                {
                    "label": chip["label"],
                    "action": {"kind": "set_condition", "key": "visit_date", "value": chip["date"]},
                }
            ]
        if not options:
            break
        option = options[0]
        body = {"conversation_id": conv, "action": option["action"], "answer": option["label"]}
        response = client.post(f"{BASE}/plan", json=body, timeout=300)
        response.raise_for_status()
        result = response.json()
        plan = result.get("plan")
        turns.append(
            {
                "user": option["label"],
                "auto_choice": True,
                "action": option["action"],
                "text": result.get("reply_message") or result.get("question_message") or "",
                "plan": plan,
            }
        )
    return plan


def main(src, dst):
    cases = [json.loads(l) for l in open(src, encoding="utf-8") if l.strip()]
    with httpx.Client() as client, open(dst, "w", encoding="utf-8") as f:
        for case in cases:
            # 聞き取りの言語は登録時の Accept-Language（backend の仕様）。
            lang = case.get("lang") or (
                "ja" if any("\u3040" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff" for c in case["turns"][0]) else "en"
            )
            name = "eval-" + uuid.uuid4().hex[:8]
            client.post(
                f"{BASE}/auth/register", json={"display_name": name}, headers={"Accept-Language": lang}
            ).raise_for_status()
            conv, turns = None, []
            for text in case["turns"]:
                try:
                    conv, out = chat(client, conv, text)
                except Exception as e:  # noqa: BLE001 - 失敗はそのターンの記録に残して続ける
                    out = {"error": repr(e)}
                turns.append({"user": text, **out})
                try:
                    advance_plan(client, conv, out.get("plan"), turns)
                except Exception as e:  # noqa: BLE001 - 失敗はそのターンの記録に残して続ける
                    turns.append({"auto_choice": True, "error": repr(e)})
                if any(t.get("stuck") for t in turns):
                    break
            f.write(
                json.dumps(
                    {
                        "id": case["id"],
                        "category": case.get("category"),
                        "turns": turns,
                        **({"stuck": True} if any(t.get("stuck") for t in turns) else {}),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            f.flush()
            print(case["id"], "ok", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
