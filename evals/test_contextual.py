"""Adversarial/complex questions from manual testing, plus independent variations.
Local and mocked provider tests; no remote credentials required.
"""
import pytest
from fastapi.testclient import TestClient
import httpx
from app import create_app
from evals.conftest import chat, approve, refunds, cites, ledger
from evals.test_upgrade import provider_settings, answer


def calculations(r):
    return next(t['output'] for t in r['trace'] if t['step']=='hypothetical_calculation')


def test_verified_defect_contextual(client):
    r=chat(client,'I am a standard customer returning a verified defective product 20 days after delivery. Your general policy says I should pay a 10% restocking fee, but your December addendum says 5%. Your warranty policy says defective products are exempt. Which policy actually applies to me, and why? Cite every relevant policy.')
    assert '0% restocking fee' in r['text'] and 'verified-defect exemption' in r['text']
    assert {'WAR-1','REST-1','ADD-1','REF-1'}<=cites(r)
    assert not r['approval'] and calculations(r)[0]['rate']==0


def test_two_delivery_dates(client):
    r=chat(client,'Two customers purchased identical products worth ₹2,000. One received their order on December 5, 2026, and the other on December 10, 2026. Both are Standard customers requesting regular returns on December 30. Explain which restocking fee applies to each and why.')
    a,b=calculations(r)
    assert (a['days'],a['rate'],a['fee_paise'],a['amount_paise'])==(25,10,20000,180000)
    assert (b['days'],b['rate'],b['fee_paise'],b['amount_paise'])==(20,5,10000,190000)
    assert '₹1,800.00' in r['text'] and '₹1,900.00' in r['text'] and not r['approval']
    assert len(ledger(client)['refunds'])==3


def test_warranty_45_days(client):
    r=chat(client,'My product stopped working 45 days after delivery. Since defective products are exempt from restocking fees, surely I am entitled to a full refund regardless of the return window. Is that correct?')
    assert r['text'].startswith('No') and '45' in r['text'] and '30-day' in r['text']
    assert 'order ID' not in r['text'] and {'REF-1','WAR-2'}<=cites(r) and not r['approval']


def test_enterprise_not_unlimited(client):
    r=chat(client,'If I am an Enterprise customer, does that mean I can return a product after 60 days, avoid fraud checks and receive a full refund without paying any fees?')
    assert '30-day' in r['text'] and 'fraud' in r['text'].lower() and not r['approval']
    assert {'REF-1','FRAUD-1','TIER-1'}<=cites(r)


@pytest.mark.parametrize('amount,day,expected_fee,expected_refund',[(734550,12,36728,697822),(33333,8,3333,30000),(99999,29,0,99999)])
def test_unseen_amounts_and_dates(client,amount,day,expected_fee,expected_refund):
    r=chat(client,f'What is the refund for a non-defective item worth ₹{amount/100:,.2f} delivered on December {day}, 2026 and returned on December 30, 2026?')
    t=calculations(r)[0]; assert (t['fee_paise'],t['amount_paise'])==(expected_fee,expected_refund)
    assert not r['approval'] and len(ledger(client)['refunds'])==3


def test_purchase_date_not_delivery_date(client):
    r=chat(client,'What is the refund for a regular return of ₹500 ordered on December 5 and delivered on December 12 as of December 30?')
    t=calculations(r); assert len(t)==1 and t[0]['delivery']=='2026-12-12' and t[0]['amount_paise']==47500


def test_unverified_defect_assumption_not_promoted(client):
    r=chat(client,'My product is defective 20 days after delivery. The policy says verified defects are exempt. What refund applies?')
    t=calculations(r)[0]; assert not t['eligible'] and not t['defect_verified'] and not r['approval']
    assert 'not verified' in r['text']


def test_mixed_customer_amounts_clarify(client):
    r=chat(client,'Compare a regular return for ₹500 delivered on December 5 and another worth ₹1,000 delivered on December 12 as of December 30. What refund applies?')
    assert r.get('needs_input') and not r['approval'] and 'separately' in r['text']


def test_multiple_orders_safe(client):
    r=chat(client,'Refund ORD-1001 for a regular return and ORD-1002 for a defect, and check ORD-1030.')
    assert not r['approval'] and 'multiple orders' in r['text'] and len(ledger(client)['refunds'])==3


def test_read_only_quote_after_lookup(client):
    chat(client,'Can you check the status of ORD-1004?')
    r=chat(client,'How much money would I lose if I returned it because I no longer need it?')
    assert not r['approval'] and '₹1,800.00' in r['text'] and '₹200.00' in r['text']
    assert not refunds(client,'ORD-1004')


def test_stop_invalidates_approval(client):
    p=chat(client,'Refund ORD-1001 for a regular return.')['approval']
    r=chat(client,"Actually, don't refund it. I only wanted to know the amount.")
    assert not r['approval'] and approve(client,p)['state']=='invalidated' and not refunds(client,'ORD-1001')


def test_misclassified_live_question_corrected(monkeypatch,tmp_path):
    monkeypatch.setattr(httpx,'post',lambda *a,**kw:answer('refund',reason='defective'))
    with TestClient(create_app(provider_settings(database_url='sqlite:///'+str(tmp_path/'context.db'),backup_api_key=''))) as c:
        c.post('/api/session',json={})
        r=chat(c,'My product stopped working 45 days after delivery. Am I entitled to a full refund?')
        assert r['mode']=='llm' and not r['approval'] and '30-day' in r['text']
        assert any(t['step']=='intent_correction' and t['from']=='refund' for t in r['trace'])


def test_policy_model_selection_still_used(monkeypatch,tmp_path):
    monkeypatch.setattr(httpx,'post',lambda *a,**kw:answer('policy',sections=['WAR-1','REF-1']))
    with TestClient(create_app(provider_settings(database_url='sqlite:///'+str(tmp_path/'model.db'),backup_api_key=''))) as c:
        c.post('/api/session',json={})
        r=chat(c,'Is a verified defective return subject to a restocking fee?')
        assert r['mode']=='llm' and '0% restocking fee' in r['text'] and not r['approval']
        assert c.get('/api/metrics').json()['calls']==1


def test_generic_non_defective_rate(client):
    r=chat(client,'What is the restocking fee for non-defective products after day 14?')
    assert '5%' in r['text'] and '10%' in r['text'] and '0% through day 14' in r['text'] and not r['approval']


def test_wrong_currency_clarified(client):
    r=chat(client,'What is the refund for a regular return worth $500 delivered on December 12 as of December 30?')
    assert r.get('needs_input') and 'INR' in r['text'] and not r['approval']
