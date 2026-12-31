"""test_sheet_actions_and_english_seams.py と、それを読む試験が共有する部品。"""

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import fair
from tests.support.shown_plan_support import NOW, base_plan


async def _world(monkeypatch, actions, lang="ja", seed=None, empty=None):
    """12/26 の遊佐のプランを最初の案として保存してから、操作を順に /plan で適用する（LLM なし）"""
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import plan_action
    from app.usecases.records.snapshot_store import save_snapshot

    shown0, weather = base_plan(lang)
    if seed is not None:
        shown0, weather = seed, fair(seed.date, now=NOW)

    async def build(st, action=None, **kw):
        return plan(st, NOW, weather, action, data=get_planning_data(), lang=kw.get("lang", "ja"))

    async def fetch(settings=None):
        return weather

    monkeypatch.setattr(plan_action, "build_plan", empty or build)
    monkeypatch.setattr("app.clients.jma_client.fetch_weather_context", fetch)
    repos = MemoryRepos()
    user = await repos.create_user("f12", "Owner", lang)
    conv = await repos.create_conversation(user.id, "Trip")
    s = Settings(intake_questions=False)
    await save_snapshot(repos, user.id, conv.id, shown0.model_copy(deep=True), "plan", None, None)
    shown = []
    for action in actions:
        shown.append(await plan_action.apply_plan_action(repos, user, conv.id, action, now=NOW, settings=s, lang=lang))
    return repos, user, conv, s, shown
