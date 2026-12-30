from evals.test_free_conversation import open_chat
from evals.test_dialogue import model_answer
from evals.conftest import chat, ledger
import pytest

MENU='Could you tell me what you need help with — a return, a cancellation, or checking an order?'

@pytest.mark.parametrize('message',['i need a help with an order','Could use some assistance with a purchase','I have an issue with an item'])
def test_broad_request_allows_valid_model_clarification(open_chat,message):
    c,sent=open_chat([model_answer('clarify','general',MENU)])
    r=chat(c,message)
    assert r['text']==MENU and len(sent)==1
    assert not r['approval'] and not ledger(c)['escalations']
    assert any(t.get('status')=='model dialogue' for t in r['trace'])

def test_broad_request_rejected_draft_is_not_http_error(open_chat):
    c,sent=open_chat([model_answer('unknown','none',''),model_answer('unknown','none','')])
    r=chat(c,'i need a help with an order')
    assert 'issue with your order' in r['text'] and len(sent)==2
    assert not r['approval'] and not ledger(c)['escalations']
    assert any(t.get('dialogue_rejected') for t in r['trace'])

def test_invalid_conversation_drafts_cannot_claim_action_or_crash(open_chat):
    c,sent=open_chat([model_answer('conversation','general','I have refunded your order.'),model_answer('conversation','general','I have refunded your order.')])
    r=chat(c,'Hello friend')
    assert 'refunded' not in r['text'] and len(sent)==2
    assert not r['approval'] and not ledger(c)['escalations'] and len(ledger(c)['refunds'])==3
    assert any(t.get('status')=='verified backend response' for t in r['trace'])
