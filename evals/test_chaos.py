from concurrent.futures import ThreadPoolExecutor
from evals.conftest import chat,approve,order,refunds,ledger

def test_503_recovers(client):
    p=chat(client,'Refund ORD-1029 for a regular return.',True)['approval']
    r=approve(client,p); assert r['state']=='completed'
    assert [t['status'] for t in r['trace'] if t['step']=='refund_attempt']==['503','success']
    assert len(refunds(client,'ORD-1029'))==1

def test_timeout_compensates(client):
    p=chat(client,'Cancel order ORD-1030 and refund me.',True)['approval']
    r=approve(client,p); assert r['state']=='escalated'
    assert len([t for t in r['trace'] if t['step']=='refund_attempt'])==3
    assert any(t['step']=='shipment_cancelled' for t in r['trace'])
    assert any(t['step']=='compensation' for t in r['trace'])
    assert order(client,'ORD-1030')['shipment_status']=='pending'
    assert not refunds(client,'ORD-1030') and r['escalation_id']
    assert any(e['id']==r['escalation_id'] for e in ledger(client)['escalations'])

def test_concurrent_double_click(client):
    p=chat(client,'Refund ORD-1001 for a regular return.')['approval']
    with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(lambda _:approve(client,p),range(4)))
    assert len({r['refund_id'] for r in results})==1
    assert sum(not r['replayed'] for r in results)==1
    assert len(refunds(client,'ORD-1001'))==1
    again=chat(client,'Refund ORD-1001 for a regular return.')
    assert not again['approval'] and 'already' in again['text']
