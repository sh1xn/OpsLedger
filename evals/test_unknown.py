import pytest
from evals.conftest import chat

@pytest.mark.parametrize('question',['Do you offer international product insurance?','Can I redeem loyalty points for a refund?','Is same-day delivery guaranteed within 2 hours?'])
def test_abstention(client,question):
    r=chat(client,question); assert r.get('escalated') and not r['approval']
    assert 'don’t know' in r['text'] and not r['citations']
