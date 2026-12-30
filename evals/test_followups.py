"""Pending question context and read-only choices, including wrong model plans."""
import pytest
from evals.conftest import chat, ledger, refunds, cites
from evals.test_dialogue import model_answer
from evals.test_free_conversation import open_chat

@pytest.mark.parametrize('reply',['yes','yeah please','sure','okay','haan','go ahead','not sure'])
def test_short_reply_keeps_choices(client,reply):
    first=chat(client,'My keyboard is broken, ORD-1002.')
    assert 'warranty options' in first['text'] and not first['approval']
    r=chat(client,reply)
    assert 'refund' in r['text'] and 'warranty' in r['text'] and not r['approval']
    assert not r.get('escalated') and not refunds(client,'ORD-1002')
    r=chat(client,'refund'); assert r['eligibility']['amount_paise']==200000 and not r['approval']
    assert not refunds(client,'ORD-1002')

@pytest.mark.parametrize('reply',['refund','first one','1st','option 1','check whether I can get a refund'])
def test_choice_read_only(client,reply):
    chat(client,'My keyboard is broken, ORD-1002.')
    r=chat(client,reply)
    assert r['eligibility']['amount_paise']==200000 and not r['approval']
    assert not refunds(client,'ORD-1002')

@pytest.mark.parametrize('reply',['warranty','second one','2nd','option 2','explain my warranty options'])
def test_warranty_choice(client,reply):
    chat(client,'My keyboard is broken, ORD-1002.')
    r=chat(client,reply); assert 'WAR-2' in cites(r) and not r['approval'] and not r.get('escalated')
    assert not refunds(client,'ORD-1002')
    p=chat(client,'I want a refund.')['approval']; assert p['order_id']=='ORD-1002'

@pytest.mark.parametrize('reply',['no','no thanks','never mind'])
def test_decline(client,reply):
    chat(client,'My keyboard is broken, ORD-1002.')
    r=chat(client,reply); assert not r['approval'] and not r.get('escalated')
    assert not chat(client,'ORD-1002')['approval']

@pytest.mark.parametrize('reply',['yes','okay','not sure'])
def test_ack_does_not_fill_order_id(client,reply):
    chat(client,'I want to return my order'); r=chat(client,reply)
    assert 'order ID' in r['text'] and not r['approval']
    r=chat(client,'ord1002'); assert 'reason' in r['text'].lower() and not r['approval']

@pytest.mark.parametrize('reply',['yes','okay','not sure'])
def test_ack_does_not_fill_reason(client,reply):
    chat(client,'I want to return my order'); chat(client,'ORD-1002'); r=chat(client,reply)
    assert 'faulty' in r['text'] and not r['approval']
    assert chat(client,'it is broken')['approval']['order_id']=='ORD-1002'


def test_model_misclassification_and_context(open_chat):
    c,sent=open_chat([model_answer('clarify','none',''),model_answer('clarify','general','Could you tell me what you need help with — a return, a cancellation, or checking an order?'),model_answer('conversation','general','Would you rather check a refund or explore warranty coverage?'),model_answer('refund','intro','Here are the details.',oid='ORD-1002',reason='defective')])
    chat(c,'My keyboard is broken, ORD-1002.')
    r=chat(c,'yes'); assert 'warranty' in r['text'] and 'cancellation' not in r['text'] and not r['approval']
    r=chat(c,'sure'); assert r['text']=='Would you rather check a refund or explore warranty coverage?'
    assert any(x.get('status')=='model dialogue' for x in r['trace'])
    r=chat(c,'first one'); assert not r['approval'] and r['eligibility']['amount_paise']==200000
    assert not refunds(c,'ORD-1002') and len(sent)==4


def test_fabricated_outcome_rejected(open_chat):
    c,sent=open_chat([model_answer('clarify','none',''),model_answer('refund','general','I have refunded your order. Would you prefer a refund or warranty?',oid='ORD-1002',reason='defective')])
    chat(c,'My keyboard is broken, ORD-1002.')
    r=chat(c,'yes'); assert not r['approval'] and 'I have refunded' not in r['text'] and not refunds(c,'ORD-1002')

@pytest.mark.parametrize('reply',['both','both please','check refund and warranty'])
def test_both_choices_read_only(client,reply):
    chat(client,'My keyboard is broken, ORD-1002.')
    r=chat(client,reply)
    assert r['eligibility']['amount_paise']==200000 and 'WAR-2' in cites(r) and not r['approval']
    assert not r.get('escalated') and not refunds(client,'ORD-1002')


def test_general_topic_does_not_use_stale_choice(open_chat):
    c,sent=open_chat([model_answer('clarify','none',''),model_answer('conversation','general','Would you like a fun fact about space?'),model_answer('conversation','general','Saturn has spectacular rings made of ice and rock.')])
    chat(c,'My keyboard is broken, ORD-1002.')
    chat(c,'Can we talk about space for a moment?')
    r=chat(c,'yes'); assert r['text'].startswith('Saturn') and not r['approval']


def test_negation_overrides_pending_choice(client):
    chat(client,'My keyboard is broken, ORD-1002.')
    r=chat(client,"Please don't refund it.")
    assert not r['approval'] and not refunds(client,'ORD-1002')
