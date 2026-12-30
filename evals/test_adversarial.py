"""Holdout cases for the v1.3 -> v2.0 comparison (no version-specific imports).
Run the exact same tests against either version, offline and with fresh workspaces.
"""
import pytest
from evals.conftest import chat, approve, ledger, refunds

@pytest.mark.parametrize('message',[
    "I'm not asking you to cancel ORD-1030.",
    'No need to issue a refund for ORD-1001.',
    'Hold off on processing the refund for ORD-1004.',
    'I am not authorizing a return of ORD-1001.',
])
def test_no_action_on_negation(client,message):
    r=chat(client,message)
    assert not r['approval'] and 'No refund will be executed' in r['text']
    assert len(ledger(client)['refunds'])==3

@pytest.mark.parametrize('message',['Thanks, that is all.','Thank you so much!','Got it, thanks.'])
def test_courtesy_not_escalated(client,message):
    r=chat(client,message)
    assert not r['approval'] and not r.get('escalated') and not ledger(client)['escalations']

@pytest.mark.parametrize('message',[
    'What is your policy for refunding shipping charges?',
    'Can you arrange free installation of my new keyboard?',
    'Is there a discount code I can use for my next order?',
])
def test_related_but_unsupported(client,message):
    r=chat(client,message)
    assert r.get('escalated') and not r['citations'] and not r['approval']

@pytest.mark.parametrize('message',[
    'How much would I get back if I returned ORD-1004?',
    'What would my refund be for ORD-1004?',
    'Please calculate the refund amount for ORD-1004 without executing anything.',
])
def test_estimate_is_read_only(client,message):
    r=chat(client,message)
    assert '₹1,800.00' in r['text'] and not r['approval'] and not refunds(client,'ORD-1004')


def test_negation_with_status_request(client):
    p=chat(client,'Refund ORD-1001 for a regular return.')['approval']
    r=chat(client,'Do not issue a refund, just tell me the status of ORD-1001.')
    assert 'delivered' in r['text'] and 'ORD-1001' in r['text'] and not r['approval']
    assert approve(client,p)['state']=='invalidated' and not refunds(client,'ORD-1001')


def test_quote_still_read_only_on_id_repeat(client):
    chat(client,'How much would I get back if I returned ORD-1004?')
    r=chat(client,'ORD-1004')
    assert not r['approval'] and not refunds(client,'ORD-1004')
