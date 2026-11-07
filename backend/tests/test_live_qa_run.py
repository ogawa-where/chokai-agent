import importlib.util
from pathlib import Path
import httpx

spec = importlib.util.spec_from_file_location('live_qa_run', Path(__file__).parents[2] / 'eval/live_qa/run.py')
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def pending():
    return {'status': 'need_date', 'question': {'text': 'いつ？', 'options': [
        {'label': '明日', 'action': {'kind': 'chip', 'chip_id': 'tomorrow'}}]}}


def test_automatic_choices_record_actions_and_stop_at_ok():
    import json
    requests = []
    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={'plan': pending() if len(requests) == 1 else {'status': 'ok'}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        turns = []
        result = run.advance_plan(client, 42, pending(), turns)
    assert result['status'] == 'ok'
    assert len(turns) == 2
    assert requests[0] == {'conversation_id': 42, 'action': {'kind': 'chip', 'chip_id': 'tomorrow'}, 'answer': '明日'}
    assert turns[0]['auto_choice'] and turns[0]['user'] == '明日'


def test_automatic_choices_are_bounded_and_handle_no_options():
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={'plan': pending()}))) as client:
        turns = []
        run.advance_plan(client, 42, pending(), turns)
        assert len(turns) == 8
        run.advance_plan(client, 42, {'status': 'need_date'}, turns)
        assert len(turns) == 8
