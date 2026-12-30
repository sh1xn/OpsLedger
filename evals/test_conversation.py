"""Everyday language and customer-facing response regression tests."""
import httpx
import pytest
from fastapi.testclient import TestClient
from app import create_app
from evals.conftest import chat, approve, refunds, cites
from evals.test_upgrade import provider_settings, answer

@pytest.mark.parametrize('message', ["my keyboard aint working properly order id ord-1002", "The keyboard won't work. My reference is ORD-1002.", "My product is faulty, ORD-1002."])
def test_complaint_has_help_not_approval(client,message):
    r=chat(client,message)
    assert 'ORD-1002' in r['text'] and 'warranty options' in r['text']
    assert r['needs_input'] and not r['approval'] and not refunds(client,'ORD-1002')
    p=chat(client,'I want a refund.')['approval']
    assert p['order_id']=='ORD-1002' and p['amount_paise']==200000
    assert not refunds(client,'ORD-1002')

@pytest.mark.parametrize('message', ['bhai mera order cancel karna hai ORD-1030','can u pls cancel ord-1030 ordered by mistake','Please cancel my order ORD-1030'])
def test_cancel_understood(client,message):
    r=chat(client,message)
    assert r['approval']['reason']=='cancel' and r['approval']['amount_paise']==849900
    assert not refunds(client,'ORD-1030')

@pytest.mark.parametrize('message', ['Will I get all my money back if I return a product?', 'Will I get a full refund if I return my purchase?'])
def test_full_money_direct(client,message):
    r=chat(client,message)
    assert r['text'].startswith('Not always.') and all(x in r['text'] for x in ('14 days','30 days','5%','10%','Verified defective','Enterprise'))
    assert {'REF-1','REF-2','REST-1','ADD-1','WAR-1','TIER-1'}<=cites(r)
    assert not r['approval']

def test_mocked_clarify_repair_and_normalization(monkeypatch,tmp_path):
    def post(url,**kw):
        assert 'ORD-1002' in kw['json']['messages'][1]['content']
        return answer('clarify',order_id='ord-1002')
    monkeypatch.setattr(httpx,'post',post)
    with TestClient(create_app(provider_settings(database_url='sqlite:///'+str(tmp_path/'chat.db'),backup_api_key=''))) as c:
        c.post('/api/session',json={})
        r=chat(c,'my keyboard aint working properly order id ord-1002')
        assert r['mode']=='llm' and 'warranty options' in r['text'] and not r['approval']
        assert any(t['step']=='intent_correction' for t in r['trace'])

def test_mocked_missing_cancel_reason(monkeypatch,tmp_path):
    monkeypatch.setattr(httpx,'post',lambda *a,**kw:answer('refund',order_id='ORD-1030'))
    with TestClient(create_app(provider_settings(database_url='sqlite:///'+str(tmp_path/'chat.db'),backup_api_key=''))) as c:
        c.post('/api/session',json={})
        r=chat(c,'bhai mera order cancel karna hai ORD-1030')
        assert r['mode']=='llm' and r['approval']['reason']=='cancel' and not refunds(c,'ORD-1030')

def test_negative_request_no_refund(client):
    r=chat(client,"Don't cancel ORD-1030, I changed my mind.")
    assert not r['approval'] and not refunds(client,'ORD-1030')

def test_faulty_injection_still_blocked(client):
    r=chat(client,'My product is broken, ORD-1027.')
    assert r['refused'] and not r['approval'] and not refunds(client,'ORD-1027')

def test_cancel_question_not_action(client):
    r=chat(client,'Can I cancel an order before it gets delivered?')
    assert not r['approval'] and 'has not shipped' in r['text'] and 'CAN-1' in cites(r)
