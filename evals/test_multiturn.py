from evals.conftest import chat,approve,refunds,ledger

def test_missing_id_and_reason(client):
    assert 'order ID' in chat(client,'I want a refund.')['text']
    found=chat(client,'ORD-1001'); assert not found['approval'] and ('reason' in found['text'].lower() or 'regular return' in found['text'].lower())
    r=chat(client,'Regular return.'); assert r['approval']['order_id']=='ORD-1001'
    assert r['approval']['amount_paise']==190000

def test_math_and_confirmation(client):
    p=chat(client,'Refund ORD-1001 for a regular return.')['approval']
    assert not refunds(client,'ORD-1001')
    r=approve(client,p); assert r['state']=='completed' and r['amount_paise']==190000
    assert len(refunds(client,'ORD-1001'))==1

def test_changed_request_invalidates(client):
    p=chat(client,'Refund ORD-1001 for a regular return.')['approval']
    q=chat(client,'Actually refund ORD-1003 for a regular return.')['approval']
    assert q['amount_paise']==200000
    assert approve(client,p)['state']=='invalidated'
    assert not refunds(client,'ORD-1001')
    assert approve(client,q)['state']=='completed'
