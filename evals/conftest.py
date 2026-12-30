import os
import time
from threading import Lock
import httpx
import pytest
from fastapi.testclient import TestClient
from app import create_app
from opsledger.config import Settings
from dataclasses import replace

@pytest.fixture(scope='session',autouse=True)
def pace_live_provider():
    # Strict live evaluations are paced across requests, including test boundaries.
    if os.getenv('EVAL_LIVE_LLM')!='1': yield; return
    interval=max(0,float(os.getenv('EVAL_LIVE_INTERVAL_SECONDS','8')))
    original=httpx.post; lock=Lock(); last=time.monotonic()
    def paced(*args,**kwargs):
        nonlocal last
        with lock:
            time.sleep(max(0,interval-(time.monotonic()-last))); last=time.monotonic()
        return original(*args,**kwargs)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(httpx,'post',paced); yield

@pytest.fixture
def client(tmp_path):
    # Deterministic baseline always offline. EVAL_LIVE_LLM=1 exercises configured real provider.
    live=os.getenv('EVAL_LIVE_LLM')=='1'
    settings=replace(Settings.from_env(),database_url='sqlite:///'+str(tmp_path/'eval.db'),retry_delay=0,require_llm=live,llm_api_key=Settings.from_env().llm_api_key if live else '',backup_api_key='',
                     agent_mode='tools' if live else 'classic')
    if live and not settings.llm_api_key: pytest.fail('EVAL_LIVE_LLM=1 requires LLM_API_KEY')
    with TestClient(create_app(settings)) as c:
        assert c.post('/api/session',json={}).status_code==200
        yield c

def chat(c,text,chaos=False):
    r=c.post('/api/chat',json={'message':text,'chaos':chaos}); assert r.status_code==200,r.text; data=r.json()
    if os.getenv('EVAL_LIVE_LLM')=='1':
        # A live result only counts when the Groq tool agent served the turn.
        plan=next((t for t in data.get('trace',[]) if t.get('step')=='plan'),{})
        assert plan.get('engine')=='tools',f'Turn not served by tools mode: {plan}'
    return data
def approve(c,p):
    assert p, 'No approval proposal'
    r=c.post('/api/confirm',json={k:p[k] for k in ('approval_id','idempotency_key')}); assert r.status_code==200,r.text; return r.json()
def ledger(c): return c.get('/api/ledger').json()
def cites(r): return {x['id'] for x in r['citations']}
def order(c,oid): return next(o for o in ledger(c)['orders'] if o['order_id']==oid)
def refunds(c,oid): return [r for r in ledger(c)['refunds'] if r['order_id']==oid]
