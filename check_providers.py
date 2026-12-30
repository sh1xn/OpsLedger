"""Test configured providers without printing credentials; optional live backup test."""
from dataclasses import replace
from unittest.mock import patch
import sys
import httpx
from opsledger.config import Settings
from opsledger.llm import Planner
from opsledger.retrieval import Retriever

QUESTION='What is the refund window for a delivered product?'

def main():
    s=Settings.from_env(); bad=0; evidence=Retriever().search(QUESTION)
    for label,base,model,key in [('Primary',s.llm_base_url,s.llm_model,s.llm_api_key),('Backup',s.backup_base_url,s.backup_model,s.backup_api_key)]:
        if not key.strip():
            print(f'{label}: not configured'); bad+=int(label=='Primary'); continue
        cfg=replace(s,llm_base_url=base,llm_model=model,llm_api_key=key,backup_api_key='',require_llm=True)
        try:
            plan,trace=Planner(cfg).plan(QUESTION,{},evidence)
            if plan.intent!='policy' or 'REF-1' not in plan.sections or not set(plan.sections)<={x['id'] for x in evidence}: raise RuntimeError('Expected a grounded refund-window policy plan')
            print(f'{label}: live connection + schema + evidence PASS ({trace["provider"]}, {trace["model"]}, {trace["ms"]} ms)')
        except RuntimeError as e:
            print(f'{label}: FAIL — {e}'); bad+=1
    if '--failover' in sys.argv:
        if not s.llm_api_key or not s.backup_api_key or s.llm_base_url.rstrip('/')==s.backup_base_url.rstrip('/'):
            print('Failover: not run; two distinct configured endpoints are required.'); bad+=1
        else:
            real_post=httpx.post
            def inject(url,**kw):
                if url.startswith(s.llm_base_url.rstrip('/')+'/'): return httpx.Response(503)
                return real_post(url,**kw)
            try:
                with patch('opsledger.llm.httpx.post',side_effect=inject):
                    p,t=Planner(replace(s,require_llm=True)).plan(QUESTION,{},evidence)
                if t.get('provider_slot')!='backup' or p.intent!='policy' or 'REF-1' not in p.sections or not set(p.sections)<={x['id'] for x in evidence}: raise RuntimeError('Unexpected backup response')
                print('Failover: PASS (primary failure simulated; backup API call real)')
            except RuntimeError as e: print('Failover: FAIL —',e); bad+=1
    return int(bool(bad))

if __name__=='__main__': raise SystemExit(main())
