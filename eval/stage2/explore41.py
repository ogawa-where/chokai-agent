"""今の実際の予報で、どの相談のときにどの状況の問いが出るかを sim の利用者で探す（LLM なし）。"""

import asyncio
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_intake as si

from app.clients.jma_client import fetch_weather_context
from app.core.settings import get_settings
from app.schemas.plan import PlanState
from app.usecases.planning.core.dates import JST
from app.usecases.planning.run.engine import plan

w = asyncio.run(fetch_weather_context(settings=get_settings()))
now = datetime.now(JST)
out = Counter()
ex = {}
for person in si.personas(240):
    for offset in (1, 3, 9):
        day = now.date() + timedelta(days=offset)
        person = dict(person, visit_date=day.isoformat())
        st = PlanState(
            intake=True, asked=["voi", "agentq"], previous_activities=person.get("previous_activities") or []
        )
        p = plan(st, now, w, data=si.D, lang="ja")
        keys = []
        for _ in range(30):
            if not p.status.startswith("need_"):
                break
            if p.question and p.question.candidate_id:
                keys.append(p.question.candidate_id.split(":")[0])
            act = si.answer(p, person, "B41")
            p = plan(p.plan_state, now, w, act, data=si.D, lang="ja")
        k = (offset, tuple(keys))
        out[k] += 1
        ex.setdefault(
            k,
            dict(
                values=person["values"],
                youngest=person["youngest"],
                older=person["has_75plus"],
                focus=p.plan_state.focus or list(p.plan_state.pinned.values()),
            ),
        )
for k, n in sorted(out.items()):
    print(k, n, json.dumps(ex[k], ensure_ascii=False))
