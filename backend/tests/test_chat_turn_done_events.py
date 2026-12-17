"""stream_chat_turn が各経路で流すイベント列と done の全項目を固定する特性化テスト。

done を作る箇所ごとに 1 件ずつ、経路を通す入力を用意し、流れるイベントの種類の列・token の本文・
plan の status・done の全項目を、変更前の実装で観測した値と突き合わせる（done の組み立てを
まとめても各経路の出力が変わらないことの確認）。LLM とネットワークは使わない。
"""
from __future__ import annotations

import json
import os
from datetime import datetime

import pytest
from langchain_core.messages import HumanMessage
from planning_fakes import fair
from test_plan52_edit_ops import turn
from test_plan71_r2b import _offered
from test_planning_edit_engine import run, setup

from app.core.settings import Settings
from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.core.dates import JST
from app.usecases.tools import PlanTurn
from tests.chat_fakes import ScriptedChatModel

QUIET = Settings(osrm_enabled=False)
CATALOG_NOW = datetime(2026, 12, 7, 10, tzinfo=JST)


def summary(events: list[dict]) -> list:
    """種類の列と、token の本文・plan の status・done の全項目（それ以外の種類は種類だけ）。"""
    out = []
    for e in events:
        name, data = e["event"], e["data"]
        if name == "token":
            out.append([name, data["text"]])
        elif name == "plan":
            out.append([name, data["status"]])
        elif name == "done":
            out.append([name, data])
        else:
            out.append([name])
    return out


async def _run(text, plan_turn, settings=QUIET, **kwargs):
    return [e async for e in stream_chat_turn([{"role": "user", "content": text}],
                                              plan_turn=plan_turn, settings=settings, **kwargs)]


def _card(key):
    return PlanPayload(
        status={"visit_date": "need_date", "start_time": "need_time"}.get(key, "need_question"),
        plan_state=PlanState(intake=True),
        question=Question(key=key, text="元の問い？", options=[
            QuestionOption(label="選択", action=PlanAction(kind="set_condition", key="values", value="view")),
            QuestionOption(label="おまかせ", skip=True, action=PlanAction(kind="skip_question", key="values"))]))


async def feedback_preference():  # preference_keys（好みの採用）
    t = turn(text="I'd rather not walk much. I want to take my time enjoying the views.", lang="en")
    return await _run(t.user_text, t, Settings(intent_llm_enabled=False))


async def travel_estimate_shown():  # 表示中のプランへの移動時間の問い
    t = turn(text="移動はどれくらい？")
    return await _run(t.user_text, t)


async def area_already_selected():
    st = setup(540)
    st.conditions.areas.value = ["yuza"]
    t = turn(run(st), "遊佐エリアだけにして")
    return await _run(t.user_text, t)


async def area_help():
    t = turn(text="エリアってどう選ぶの？")
    return await _run(t.user_text, t)


async def ai_names():
    t = PlanTurn()
    return await _run("ChatGPTとどう違うの？", t)


async def rain_change():
    t = turn(text="全部屋内にできる？")
    return await _run(t.user_text, t)


async def light_meal():
    t = turn(text="お昼は軽めでいい")
    return await _run(t.user_text, t)


async def direct_sources():
    t = PlanTurn()
    return await _run("どんな情報を元に答えるの？", t)


async def catalog():
    # 候補は実行日の営業・休業で変わるので、日付を固定する（固定しないと日によって並びが変わる）
    t = PlanTurn(user_text="雨の日に行けるところは？", now=CATALOG_NOW)
    return await _run(t.user_text, t)


async def recall_without_previous():
    t = PlanTurn()
    return await _run("前回のプラン", t)


async def reuse_without_previous():
    from test_plan90_previous import DAY, NOW
    t = PlanTurn(now=NOW, weather=fair(DAY))
    return await _run("前回と同じで", t, Settings(osrm_enabled=False, intake_questions=True))


async def travel_answer_no_plan():
    t = PlanTurn()
    return await _run("移動時間ってどうやって出してるの？", t)


async def why_plan():
    t = turn(text="なぜこのプランなの？")
    return await _run(t.user_text, t)


async def comparison():
    from test_plan81_compare import plans
    shown = PlanPayload(status="ok", plan_state={}, comparison_proposals=plans(), proposal_no=2)
    return await _run("案1と2の違いは？", PlanTurn(plan_payload=shown))


async def proposal_alternative():
    t = turn(text="代わりになにがいい？")
    return await _run(t.user_text, t)


async def sunset():
    t = turn(text="夕日が見たい")
    return await _run(t.user_text, t)


async def contextual_lunch():
    t = turn(text="お昼はちゃんと座って食べたい")
    return await _run(t.user_text, t)


async def information_bench():
    t = turn(text="ベンチで休めるとこ入れて")
    return await _run(t.user_text, t)


async def accepted_offer():  # 案への「それで」（highlights が付く）
    offered = _offered("ja")
    t = turn(shown=offered, text="それで", lang="ja", previous=offered.change_note)
    return await _run("それで", t, Settings())


async def pure_acceptance():
    t = turn(lang="ja")
    return await _run("それでいい", t, Settings())


async def clarification():
    from test_plan61_intake import DAY, NOW
    t = PlanTurn(plan_payload=_card("values"), user_text="はい", now=NOW, weather=fair(DAY), lang="ja")
    return [e async for e in stream_chat_turn([], plan_turn=t, llm=object(), settings=Settings(question_writer=False))]


async def small_talk():
    model = ScriptedChatModel(script=[{"content": "そうですね。"}])
    return [e async for e in stream_chat_turn([HumanMessage(content="なるほど")], llm=model,
                                              settings=Settings(answer_check_enabled=False))]


async def more_experiences_payload():  # payload が出る経路（highlights を計算して返す）
    from test_experience_step import DAY, NOW, decision, liked

    from app.usecases.planning.apply.preferences import push_history
    st = liked("water")
    st.intake = True
    st.asked = ["values", "experience"]
    d = decision(st)
    push_history(st, "experience", "options", None, ",".join(d.option_ids))
    shown = PlanPayload(status="need_experience", plan_state=st, question=d.question)
    t = PlanTurn(now=NOW, weather=fair(DAY), offer_options=True)
    return [e async for e in stream_chat_turn(
        messages=[{"role": "user", "content": "他にないですか？"}], llm=ScriptedChatModel(script=[]),
        plan_turn=t, plan_payload=shown, plan_state=shown.plan_state, settings=Settings())]


async def delegated_edit_unchanged():  # ツールの途中で返る経路（tool_calls が 1）
    shown = PlanPayload(status="ok", plan_state=PlanState())
    t = PlanTurn(plan_payload=shown, lang="en", user_text="Back to our plan, can you give us longer for lunch?")

    class Graph:
        async def astream_events(self, *a, **kw):
            yield {"event": "on_tool_start", "name": "edit_plan", "run_id": "edit", "data": {"input": {}}}
            t.question = True
            yield {"event": "on_tool_end", "name": "edit_plan", "run_id": "edit", "data": {"output": "Current plan"}}
            raise AssertionError("not reached")

    async def block(*a):
        return "Current plan"

    async def no_hint(*a):
        return None

    import app.usecases.plan_edit_tool as plan_edit_tool
    from app.usecases.chat_turn import sources
    saved = plan_edit_tool.shown_plan_block, sources.placeless_hint_for_turn
    plan_edit_tool.shown_plan_block, sources.placeless_hint_for_turn = block, no_hint
    try:
        return await _run(t.user_text, t, Settings(), graph=Graph())
    finally:
        plan_edit_tool.shown_plan_block, sources.placeless_hint_for_turn = saved


CASES = {f.__name__: f for f in [
    feedback_preference, travel_estimate_shown, area_already_selected, area_help, ai_names, rain_change,
    light_meal, direct_sources, catalog, recall_without_previous, reuse_without_previous,
    travel_answer_no_plan, why_plan, comparison, proposal_alternative, sunset, contextual_lunch,
    information_bench, accepted_offer, pure_acceptance, clarification, small_talk,
    more_experiences_payload, delegated_edit_unchanged,
]}

# 変更前の実装で観測した値（DONE_EVENTS_DUMP=<json のパス> で pytest すると書き出せる）
GOLDEN: dict = {'feedback_preference': [['preference_adopted'],
                         ['plan', 'ok'],
                         ['token',
                          'Got it — you prefer less walking, time to enjoy the views. The current itinerary '
                          'already reflects less walking, time to enjoy the views, so I kept it; I will '
                          'remember your preferences.'],
                         ['done',
                          {'highlights': [{'start': 59,
                                           'end': 110,
                                           'kind': 'plan',
                                           'text': 'The current itinerary already reflects less walking'}],
                           'finish_reason': 'stop',
                           'citations': [],
                           'tool_calls': 0,
                           'context_chars_used': 0}]],
 'travel_estimate_shown': [['token',
                            '出発から帰着までの車の移動は合計約105分です。道の駅おおうち「ぽぽろっこ」→丸池様・牛渡川 周辺散策：約50分、サケの遡上・採捕見学（月光川水系）→鳥海温泉 '
                            '遊楽里（日帰りプラン）：約5分、鳥海温泉保養センター あぽん西浜 日帰り入浴→道の駅おおうち「ぽぽろっこ」：約50分。'],
                           ['done',
                            {'highlights': [],
                             'finish_reason': 'stop',
                             'citations': [],
                             'tool_calls': 0,
                             'context_chars_used': 0}]],
 'area_already_selected': [['plan', 'ok'],
                           ['token', '今の行程はもともと遊佐の中です。'],
                           ['done',
                            {'highlights': [],
                             'finish_reason': 'stop',
                             'citations': [],
                             'tool_calls': 0,
                             'context_chars_used': 0}]],
 'area_help': [['token', 'プランの条件の「エリア」から地図で選べます。「にかほと遊佐で」のように話しかけても絞れます。'],
               ['done',
                {'highlights': [],
                 'finish_reason': 'stop',
                 'citations': [],
                 'tool_calls': 0,
                 'context_chars_used': 0}]],
 'ai_names': [['token', '鳥海国定公園の資料や気象庁の予報、道路の所要時間、施設の営業期間をもとに、日帰りの案を組みます。会話から好みを覚えて、次の案に生かします。'],
              ['done',
               {'highlights': [],
                'finish_reason': 'stop',
                'citations': [],
                'tool_calls': 0,
                'context_chars_used': 0}]],
 'rain_change': [['plan', 'ok'],
                 ['token', '雨でも楽しめる案を組みました。サケの遡上・採捕見学（月光川水系）を旧青山本邸に替えました。帰着は16:05です。'],
                 ['done',
                  {'highlights': [],
                   'finish_reason': 'stop',
                   'citations': [],
                   'tool_calls': 0,
                   'context_chars_used': 0}]],
 'light_meal': [['plan', 'ok'],
                ['token', '昼食だけの時間短縮はできません。昼食は鳥海温泉 遊楽里（日帰りプラン）のままです。軽食の候補は資料にありませんでした。'],
                ['done',
                 {'highlights': [],
                  'finish_reason': 'stop',
                  'citations': [],
                  'tool_calls': 0,
                  'context_chars_used': 0}]],
 'direct_sources': [['token',
                     '鳥海国定公園の自治体・観光協会などの公開情報をもとにまとめた資料を使っています。天気は気象庁の予報、移動時間は道路地図（OpenStreetMap）の経路の距離から出した目安です。'],
                    ['done',
                     {'highlights': [],
                      'finish_reason': 'stop',
                      'citations': [],
                      'tool_calls': 0,
                      'context_chars_used': 0}]],
 'catalog': [['token',
              '雨の日は屋内の候補があります。\n'
              '・猛禽類保護センター（鳥海イヌワシみらい館）の見学\n'
              '・鳥海温泉保養センター あぽん西浜 日帰り入浴\n'
              '・道の駅象潟「ねむの丘」展望温泉「眺海の湯」\n'
              '・天寿酒造 蔵見学（事前予約）\n'
              '・そば打ち体験（四季の森 しらい自然館）（事前予約）\n'
              '開館・実施状況は各施設にご確認ください。'],
             ['done',
              {'highlights': [],
               'finish_reason': 'stop',
               'citations': [],
               'tool_calls': 0,
               'context_chars_used': 0}]],
 'recall_without_previous': [['token', '前回のプランは見つかりませんでした'],
                             ['done',
                              {'highlights': [],
                               'finish_reason': 'stop',
                               'citations': [],
                               'tool_calls': 0,
                               'context_chars_used': 0}]],
 'reuse_without_previous': [['plan', 'need_date'],
                            ['token', '前回のプランが見つかりません。ふつうに組みますね'],
                            ['done',
                             {'highlights': [],
                              'finish_reason': 'stop',
                              'citations': [],
                              'tool_calls': 0,
                              'context_chars_used': 0}]],
 'travel_answer_no_plan': [['token',
                            '移動時間は、道路地図（OpenStreetMap）の経路の距離から出した目安です。渋滞・工事・季節の通行止めは入っていないので、少し余裕を見てください。'],
                           ['done',
                            {'highlights': [],
                             'finish_reason': 'stop',
                             'citations': [],
                             'tool_calls': 0,
                             'context_chars_used': 0}]],
 'why_plan': [['token',
               '10月29日（木）、3人・車で、道の駅おおうち「ぽぽろっこ」から 9:00〜15:50の一日として組みました。\n'
               '・9:50 丸池様・牛渡川 周辺散策 — 今が見ごろです（サケの遡上）。午前の明るいうちに回れます\n'
               '・10:45 サケの遡上・採捕見学（月光川水系） — 今が見ごろです（サケの遡上）。午前の明るいうちに回れます\n'
               '・13:00 鳥海温泉保養センター あぽん西浜 日帰り入浴 — 温泉・ひと休みがお好きと伺いました。歩いたあとの午後の締めにぴったりです\n'
               '3 件を 9:50〜15:00 に並べました。昼食を 11:50 に入れました'],
              ['done',
               {'highlights': [],
                'finish_reason': 'stop',
                'citations': [],
                'tool_calls': 0,
                'context_chars_used': 0}]],
 'comparison': [['token', '案1と案2の違い：午後: 元滝伏流水 → 丸池様、出発: 09:00 → 13:00。'],
                ['done',
                 {'highlights': [],
                  'finish_reason': 'stop',
                  'citations': [],
                  'tool_calls': 0,
                  'context_chars_used': 0}]],
 'proposal_alternative': [['plan', 'ok'],
                          ['token', 'どの体験の代わりを探しましょうか？'],
                          ['done',
                           {'highlights': [],
                            'finish_reason': 'stop',
                            'citations': [],
                            'tool_calls': 0,
                            'context_chars_used': 0}]],
 'sunset': [['plan', 'ok'],
            ['token', 'この日の日の入りは16:44です。日の入りに合わせて眺海の湯（15:30〜17:00）を入れると、終わりが17:40ごろになります。延ばしますか？'],
            ['done',
             {'highlights': [],
              'finish_reason': 'stop',
              'citations': [],
              'tool_calls': 0,
              'context_chars_used': 0}]],
 'contextual_lunch': [['plan', 'ok'],
                      ['token',
                       '今の行程に入るお昼の候補です。鳥海温泉 遊楽里（日帰りプラン）: 値段は資料では確認できません。 / サンセット十六羅漢の食堂: 値段は資料では確認できません。 / '
                       '遊楽里 7階「ラ・メール」: 値段は資料では確認できません。'],
                      ['done',
                       {'highlights': [],
                        'finish_reason': 'stop',
                        'citations': [],
                        'tool_calls': 0,
                        'context_chars_used': 0}]],
 'information_bench': [['token',
                        '今の行程では、鳥海温泉 遊楽里（日帰りプラン）: 日帰りプランの食事（入浴＋食事＋個室休憩10:00〜15:00。利用条件は要確認） / 鳥海温泉保養センター '
                        'あぽん西浜 日帰り入浴で休憩できます。ベンチの有無は資料に記載がありません。'],
                       ['done',
                        {'highlights': [],
                         'finish_reason': 'stop',
                         'citations': [],
                         'tool_calls': 0,
                         'context_chars_used': 0}]],
 'accepted_offer': [['plan', 'ok'],
                    ['token', '丸池様を旧青山本邸に替えました。帰着は16:20です。'],
                    ['done',
                     {'highlights': [{'start': 0, 'end': 15, 'kind': 'plan', 'text': '丸池様を旧青山本邸に替えました'}],
                      'finish_reason': 'stop',
                      'citations': [],
                      'tool_calls': 0,
                      'context_chars_used': 0}]],
 'pure_acceptance': [['token', 'では、このプランで。シートの「このプランを登録」で残せます。'],
                     ['done',
                      {'highlights': [],
                       'finish_reason': 'stop',
                       'citations': [],
                       'tool_calls': 0,
                       'context_chars_used': 0}]],
 'clarification': [['token', '決めにくければ「おまかせ」で進めます。元の問い？'],
                   ['done',
                    {'highlights': [],
                     'finish_reason': 'stop',
                     'citations': [],
                     'tool_calls': 0,
                     'context_chars_used': 0}]],
 'small_talk': [['token', 'そうですね。'],
                ['done',
                 {'highlights': [],
                  'finish_reason': 'stop',
                  'citations': [],
                  'tool_calls': 0,
                  'context_chars_used': 0}]],
 'more_experiences_payload': [['plan', 'need_experience'],
                              ['token', 'こんなのはどうですか？気になるものを選んでください。'],
                              ['done',
                               {'highlights': [],
                                'finish_reason': 'stop',
                                'citations': [],
                                'tool_calls': 0,
                                'context_chars_used': 0}]],
 'delegated_edit_unchanged': [['tool_start'],
                              ['tool_end'],
                              ['token', 'The plan remains unchanged.'],
                              ['done',
                               {'highlights': [],
                                'finish_reason': 'stop',
                                'citations': [],
                                'tool_calls': 1,
                                'context_chars_used': 0}]]}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(CASES))
async def test_done_events_are_pinned(name):
    got = summary(await CASES[name]())
    dump = os.environ.get("DONE_EVENTS_DUMP")
    if dump:
        path = dump
        data = json.load(open(path)) if os.path.exists(path) else {}
        data[name] = got
        json.dump(data, open(path, "w"), ensure_ascii=False, indent=1)
        return
    assert got == GOLDEN[name]
