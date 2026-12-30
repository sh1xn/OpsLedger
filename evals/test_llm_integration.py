"""Provider contract tests; no live credentials or external calls needed."""
from dataclasses import replace
import json
import httpx
import pytest
from opsledger.config import Settings
from opsledger.llm import Planner


def settings(strict=True):
    return replace(Settings(), llm_base_url='https://api.groq.com/openai/v1',
                   llm_model='openai/gpt-oss-20b', llm_api_key='mock-secret', require_llm=strict)


def ok():
    return httpx.Response(200, json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'intent':'policy','order_id':None,'reason':None,'sections':['REF-1']})}}], 'usage':{'total_tokens':100}})


def test_groq_structured_plan(monkeypatch):
    def post(url, **kw):
        assert url == 'https://api.groq.com/openai/v1/chat/completions'
        assert kw['json']['response_format']['json_schema']['strict'] is True
        assert kw['json']['reasoning_effort'] == 'low'
        assert kw['headers']['Authorization'] == 'Bearer mock-secret'
        return ok()
    monkeypatch.setattr(httpx,'post',post)
    p, trace = Planner(settings()).plan('Refund policy?',{},[])
    assert p.intent == 'policy' and trace['mode'] == 'llm' and trace['usage']['total_tokens'] == 100
    assert 'mock-secret' not in str(trace)


@pytest.mark.parametrize('status',[400,401,403,404,429])
def test_provider_error_safe(monkeypatch,status):
    calls=[]
    def post(*a,**kw):
        calls.append(1); return httpx.Response(status,text='mock-secret')
    monkeypatch.setattr(httpx,'post',post)
    with pytest.raises(RuntimeError, match=f'HTTP {status}') as err:
        Planner(settings()).plan('Test',{},[])
    assert 'mock-secret' not in str(err.value) and len(calls)==1


def test_invalid_plan(monkeypatch):
    monkeypatch.setattr(httpx,'post',lambda *a,**kw:httpx.Response(200,json={'choices':[{'message':{'content':'{"intent":"refund|lookup"}'}}]}))
    with pytest.raises(RuntimeError,match='Plan schema'):
        Planner(settings()).plan('Test',{},[])


def test_transient_retry(monkeypatch):
    responses=iter([httpx.Response(503),ok()])
    monkeypatch.setattr(httpx,'post',lambda *a,**kw:next(responses))
    monkeypatch.setattr('opsledger.llm.time.sleep',lambda _:None)
    p,trace=Planner(settings()).plan('Test',{},[])
    assert p.intent=='policy' and len(trace['attempts'])==2


def test_fallback_on_rate_limit(monkeypatch):
    monkeypatch.setattr(httpx,'post',lambda *a,**kw:httpx.Response(429))
    p,trace=Planner(settings(False)).plan('Test',{},[])
    assert p is None and trace['mode']=='local' and '429' in trace['reason']
