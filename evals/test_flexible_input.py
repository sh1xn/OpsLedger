"""Verify flexible input parsing against actual DB records and mocked LLM routes."""
import pytest
from evals.conftest import chat, ledger, refunds
from evals.test_dialogue import model_answer
from evals.test_free_conversation import open_chat
from opsledger.input_text import normalize_input, NEGATED_ACTION

@pytest.mark.parametrize('typed', ['ord1019','ord-1019','ord 1019','ORD–1019','Ord #1019'])
def test_order_reference_variants(client,typed):
    r=chat(client,typed)
    assert 'ORD-1019' in r['text'] and 'monitor stand' in r['text'].lower()
    assert not r['approval'] and not refunds(client,'ORD-1019')

@pytest.mark.parametrize('typed', ['monitorstand','moniter stand','monitor stnad','wirelessheadphones','mechanicalkeybord'])
def test_product_search_variants(client,typed):
    chat(client,'I want to return my order'); chat(client,'I forgot my order ID')
    r=chat(client,'it was a '+typed)
    expected='monitor stand' if 'monit' in typed else 'wireless headphones' if 'wireless' in typed else 'mechanical keyboard'
    assert r['order_candidates'] and all(x['product'].lower()==expected for x in r['order_candidates'])
    assert not r['approval'] and len(ledger(client)['refunds'])==3

@pytest.mark.parametrize('typed', ['2nd one','option 2','number 2','2','the second order'])
def test_numeric_selection_read_only(client,typed):
    chat(client,'I want to return my order'); chat(client,'I forgot my order ID')
    choices=chat(client,'monitorstand')['order_candidates']
    r=chat(client,typed)
    assert r['order_candidates']==[choices[1]] and 'order ID' in r['text'] and not r['approval']
    assert len(ledger(client)['refunds'])==3
    # Selection did not authorize an operation; explicitly supplying the ID resumes it.
    r=chat(client,choices[1]['order_id'].lower().replace('-',''))
    assert choices[1]['order_id'] in r['text'] and not r['approval']


def test_invalid_position_preserves_choices(client):
    chat(client,'I forgot my order ID'); choices=chat(client,'monitor stand')['order_candidates']
    r=chat(client,'option 9'); assert r['order_candidates']==choices and 'not in the list' in r['text']
    assert chat(client,'2nd one')['order_candidates']==[choices[1]]
    assert chat(client,'actually third')['order_candidates']==[choices[2]]

@pytest.mark.parametrize('message', ["i had ordered a product i dont remember the order id but i would like to return it", "I don't know my order number, but please cancel my order", "I can't find my order reference and I want my money back"])
def test_missing_id_not_stop(client,message):
    r=chat(client,message)
    assert 'No refund will be executed' not in r['text'] and not r['approval']
    assert r.get('order_candidates')==[] and not r.get('escalated')

@pytest.mark.parametrize('message', ["I don't remember my order ID, but don't refund anything", "I do not want you to cancel my order", "Hold off on processing the refund for ORD-1001", "I am not authorizing a return of ORD-1001", "Please do not let anyone refund ORD-1001", "Don’t go ahead and cancel ORD-1030"])
def test_real_prohibition_remains(client,message):
    assert NEGATED_ACTION.search(message)
    r=chat(client,message); assert not r['approval'] and len(ledger(client)['refunds'])==3


def test_live_contract_for_reported_sequence(open_chat):
    c,sent=open_chat([
        model_answer('clarify','ask_product','Happy to help. What product did you buy?'),
        model_answer('clarify','select_order','I found possible matches. Which order ID is yours?'),
        model_answer('conversation','general','Sure, the second one.'),
        model_answer('unknown','none',''),
        model_answer('refund','intro','Let’s check the details.',oid='ORD-1019',reason='return')])
    r=chat(c,'i had ordered a product i dont remember the order id but i would like to return it')
    assert 'What product' in r['text'] and r['mode']=='llm' and not r['approval']
    r=chat(c,'it was a monitorstand'); assert len(r['order_candidates'])==3
    r=chat(c,'2nd one'); assert r['order_candidates'][0]['order_id']=='ORD-1019' and not r['approval']
    r=chat(c,'ord1019'); assert 'ORD-1019' in r['text'] and not r['approval']
    r=chat(c,'changed my mind'); assert not refunds(c,'ORD-1019') and len(sent)==5


def test_no_fuzzy_order_number(client):
    assert normalize_input('ord9999')=='ORD-9999'
    r=chat(client,'ord9999'); assert '9999' in r['text'] and not r['approval']
    assert normalize_input('ord10190')=='ord10190'


def test_general_conversation_not_a_stop(open_chat):
    c,sent=open_chat([model_answer('conversation','general','In Python, return sends a value back to the caller.')])
    r=chat(c,"I don't remember how to return a value in Python")
    assert r['text']=='In Python, return sends a value back to the caller.' and r['mode']=='llm'
    assert not r.get('escalated') and not r['approval']


def test_unrelated_negated_action_is_normal_dialogue(open_chat):
    c,sent=open_chat([model_answer('conversation','general','You can keep your weekend plans if they still work for you.')])
    r=chat(c,"I don't want to cancel my weekend plans")
    assert r['text']=='You can keep your weekend plans if they still work for you.' and r['mode']=='llm'
    assert not r['approval'] and not ledger(c)['escalations']
