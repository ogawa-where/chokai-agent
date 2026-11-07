"""使い捨て backend（up.sh）に想定質問を投げ、答えを JSONL に残す。1 問 1 会話（続きの質問は turns に並べる）。
使い方: python3 eval/live_qa/run.py eval/live_qa/questions.jsonl out.jsonl
"""
import json, sys, time, uuid
import httpx

import os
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
    for _ in range(8):
        if not plan or not (plan.get('status') or '').startswith('need_'):
            break
        question = plan.get('question') or {}
        options = question.get('options') or []
        if not options:
            break
        option = options[0]
        body = {'conversation_id': conv, 'action': option['action'], 'answer': option['label']}
        response = client.post(f'{BASE}/plan', json=body, timeout=300)
        response.raise_for_status()
        result = response.json()
        plan = result.get('plan')
        turns.append({'user': option['label'], 'auto_choice': True, 'action': option['action'],
                      'text': result.get('reply_message') or result.get('question_message') or '', 'plan': plan})
    return plan


def main(src, dst):
    cases = [json.loads(l) for l in open(src, encoding="utf-8") if l.strip()]
    with httpx.Client() as client, open(dst, "w", encoding="utf-8") as f:
        name = "eval-" + uuid.uuid4().hex[:8]
        client.post(f"{BASE}/auth/register", json={"display_name": name}).raise_for_status()
        for case in cases:
            conv, turns = None, []
            for text in case["turns"]:
                try:
                    conv, out = chat(client, conv, text)
                except Exception as e:
                    out = {"error": repr(e)}
                turns.append({"user": text, **out})
                try:
                    advance_plan(client, conv, out.get('plan'), turns)
                except Exception as e:
                    turns.append({'auto_choice': True, 'error': repr(e)})
            f.write(json.dumps({"id": case["id"], "category": case.get("category"), "turns": turns}, ensure_ascii=False) + "\n")
            f.flush()
            print(case["id"], "ok", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
