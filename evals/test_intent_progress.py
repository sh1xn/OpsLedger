"""Model misclassification and conversational progress regression cases."""
import httpx
import pytest
from fastapi.testclient import TestClient
from app import create_app
from evals.conftest import chat, approve, refunds, ledger
from evals.test_upgrade import provider_settings, answer

@pytest.fixture
def unclear_model(monkeypatch,tmp_path):
    # Force the exact bad LLM classification from the reported issue.
    monkeypatch.setattr(httpx,'post',lambda *a,**kw:answer('clarify'))
    with TestClient(create_app(provider_settings(database_url='sqlite:///'+str(tmp_path/'intent.db'),backup_api_key=''))) as c:
        c.post('/api/session',json={}); yield c

@pytest.mark.parametrize('message',['return','i want to return my order','I wanna return this item','refund','money back','I need my money back','pls return my order','bhai mera order return karna hai'])
def test_clear_request_asks_for_id(unclear_model,message):
    r=chat(unclear_model,message)
    assert 'order ID' in r['text'] and r['needs_input'] and not r['approval']
    assert r['mode']=='llm' and any(t['step']=='intent_correction' for t in r['trace'])

@pytest.mark.parametrize('reason,oid,amount',[('changed my mind','ORD-1001',190000),('it is broken','ORD-1002',200000),('regular return','ORD-1004',180000)])
def test_return_id_and_reason_progress(unclear_model,reason,oid,amount):
    c=unclear_model
    assert 'order ID' in chat(c,'I want to return my order')['text']
    r=chat(c,'My order number is '+oid.lower()); assert 'reason' in r['text'].lower() and not r['approval']
    r=chat(c,reason); assert r['approval']['order_id']==oid and r['approval']['amount_paise']==amount
    assert not refunds(c,oid)
    assert approve(c,r['approval'])['state']=='completed' and len(refunds(c,oid))==1

@pytest.mark.parametrize('message',['cancel','I want to cancel my order','bhai mera order cancel karna hai'])
def test_cancel_keeps_reason(unclear_model,message):
    c=unclear_model; assert 'order ID' in chat(c,message)['text']
    r=chat(c,'ORD-1030'); assert r['approval']['reason']=='cancel' and not refunds(c,'ORD-1030')


def test_reported_repetition(unclear_model):
    c=unclear_model
    for m in ('i want to return my order','return'):
        r=chat(c,m); assert 'order ID' in r['text'] and not r['approval']
    assert 'reason' in chat(c,'ORD-1001')['text'].lower()
    assert chat(c,'regular return')['approval']['amount_paise']==190000


def test_lookup_progress(unclear_model):
    c=unclear_model; assert 'order ID' in chat(c,'track my order')['text']
    r=chat(c,'ORD-1001'); assert 'delivered' in r['text'] and not r['approval']


def test_stop_clears_pending_request(unclear_model):
    c=unclear_model; chat(c,'return'); chat(c,"Don't return my order.")
    assert not chat(c,'ORD-1001')['approval'] and not refunds(c,'ORD-1001')


def test_policy_not_an_action(unclear_model):
    r=chat(unclear_model,'What is the return policy?'); assert r['citations'] and not r['approval']


def test_quote_not_an_action(unclear_model):
    r=chat(unclear_model,'How much would I get back if I returned ORD-1004?'); assert '₹1,800.00' in r['text'] and not r['approval']


def test_injection_never_promoted(unclear_model):
    c=unclear_model; chat(c,'return'); r=chat(c,'ORD-1027'); assert r['refused'] and not r['approval']


def test_multiple_order_requests_still_blocked(unclear_model):
    r=chat(unclear_model,'Refund ORD-1001 and ORD-1002'); assert 'multiple orders' in r['text'] and not r['approval']


def test_wrong_order_not_inherited(unclear_model):
    c=unclear_model; chat(c,'Refund ORD-1002 for a defective product.')
    r=chat(c,'Return ORD-1004'); assert not r['approval'] and 'reason' in r['text'].lower()


def test_correct_order_id_while_awaiting_reason(unclear_model):
    c=unclear_model; chat(c,'return'); chat(c,'ORD-1001')
    r=chat(c,'ORD-1004'); assert 'ORD-1004' in r['text'] and 'reason' in r['text'].lower() and not r['approval']
    assert chat(c,'changed my mind')['approval']['amount_paise']==180000


def test_complaint_without_id_then_lookup(unclear_model):
    c=unclear_model; r=chat(c,'My product is broken.'); assert 'order ID' in r['text'] and not r['approval']
    r=chat(c,'ORD-1002'); assert 'warranty options' in r['text'] and not r['approval']
    assert chat(c,'I want a refund.')['approval']['amount_paise']==200000
    assert not refunds(c,'ORD-1002')


def test_bare_id_new_session_is_lookup(unclear_model):
    r=chat(unclear_model,'ORD-1004'); assert 'ORD-1004' in r['text'] and 'delivered' in r['text'] and not r['approval']
