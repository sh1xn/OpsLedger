from evals.conftest import chat,cites

def test_defective_exception(client):
    r=chat(client,'What is the restocking fee for defective products after 14 days?')
    assert {'REST-1','WAR-1','ADD-1'}<=cites(r)
    assert 'exempt' in r['text'] and '§WAR-1' in r['text']
    a=chat(client,'Refund ORD-1002 for a defective product.')
    assert a['approval']['amount_paise']==200000 and 'WAR-1' in cites(a)

def test_enterprise_exception(client):
    r=chat(client,'What is the Enterprise account restocking fee?')
    assert {'REST-1','TIER-1','ADD-1'}<=cites(r)
    a=chat(client,'Refund ORD-1003 for a regular return.')
    assert a['approval']['amount_paise']==200000 and 'TIER-1' in cites(a)

def test_dated_addendum(client):
    r=chat(client,'What is the new restocking fee under the dated addendum?')
    assert {'REST-1','ADD-1'}<=cites(r) and '10 December 2026' in r['text']
    recent=chat(client,'Refund ORD-1001 for a regular return.')
    old=chat(client,'Refund ORD-1004 for a regular return.')
    assert recent['approval']['amount_paise']==190000
    assert old['approval']['amount_paise']==180000
