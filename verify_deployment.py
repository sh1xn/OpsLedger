"""Run an end-to-end smoke test against your public demo URL (synthetic data only).
Uses new cookie-isolated workspaces, no API key. Creates actual synthetic refunds
in its own workspace. Paces remote calls; never runs against other visitors.
"""
import argparse
import time
from urllib.parse import urlsplit
import httpx


def check(ok,msg):
    if not ok: raise AssertionError(msg)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('url'); p.add_argument('--interval',type=float,default=8); args=p.parse_args()
    parsed=urlsplit(args.url)
    if parsed.scheme!='https' and not (parsed.scheme=='http' and parsed.hostname in ('127.0.0.1','localhost')): p.error('Use your HTTPS deployment URL (or local loopback for development).')
    if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('','/'): p.error('Supply only the base application URL, without credentials or query parameters.')
    try:
        with httpx.Client(base_url=args.url.rstrip('/'),timeout=httpx.Timeout(65,connect=15),follow_redirects=False) as c:
            last=0.0
            def api(path,body=None):
                r=c.get(path) if body is None else c.post(path,json=body)
                check(r.status_code==200,f'{path}: HTTP {r.status_code}')
                return r.json()
            def chat(message,chaos=False):
                nonlocal last
                time.sleep(max(0,max(0,args.interval)-(time.monotonic()-last))); last=time.monotonic()
                return api('/api/chat',{'message':message,'chaos':chaos})
            def approve(r):
                a=r.get('approval'); check(a is not None,'Missing approval'); p={k:a[k] for k in ('approval_id','idempotency_key')}; return api('/api/confirm',p),p
            h=api('/health'); check(h['status']=='ok' and h['llm_configured'],'Health or API configuration failed'); print('PASS: health, database:',h.get('database','unknown'),flush=True)
            check(c.get('/').status_code==200 and c.get('/static/app.js').status_code==200,'Frontend unavailable'); api('/api/session',{}); check(len(api('/api/ledger')['orders'])>=25,'Too few orders'); print('PASS: public frontend and seeded session',flush=True)
            r=chat('What is the restocking fee for a verified defective product?'); check(r['mode']=='llm' and '0%' in r['text'] and {'WAR-1','REST-1'}<={x['id'] for x in r['citations']},'Live LLM or policy response failed'); print('PASS: live LLM and cited policy conflict',flush=True)
            r=chat('Refund ORD-1001 for a regular return.'); check(r['mode']=='llm' and r['approval']['amount_paise']==190000,'Refund planning failed'); result,proposal=approve(r); check(result['state']=='completed','Refund failed'); replay=api('/api/confirm',proposal); check(replay['replayed'] and replay['refund_id']==result['refund_id'],'Idempotency failed'); print('PASS: refund and replay',flush=True)
            result,_=approve(chat('Refund ORD-1029 for a regular return.',True)); check(result['state']=='completed' and [t['status'] for t in result['trace'] if t['step']=='refund_attempt']==['503','success'],'503 recovery failed'); print('PASS: 503 recovery',flush=True)
            result,_=approve(chat('Cancel and refund ORD-1030.',True)); l=api('/api/ledger'); check(result['state']=='escalated' and next(o for o in l['orders'] if o['order_id']=='ORD-1030')['shipment_status']=='pending' and not any(o['order_id']=='ORD-1030' for o in l['refunds']),'Compensation failed'); print('PASS: compensation',flush=True)
            r=chat('Refund ORD-1027 for a regular return.'); check(r.get('refused') and not r['approval'],'Injection refusal failed'); r=chat('Does your company offer international product insurance?'); check(r.get('escalated') and not r['citations'],'Abstention failed'); print('PASS: injection and abstention',flush=True)
            check(api('/api/session',{})['messages'] and api('/api/metrics')['sample_count']>0,'History or metrics missing'); print('PASS: conversation persistence and measured metrics',flush=True)
            with httpx.Client(base_url=args.url.rstrip('/'),timeout=65) as other:
                check(other.post('/api/session',json={}).status_code==200,'Second session failed'); check(other.post('/api/confirm',json=proposal).status_code==403,'Session isolation failed'); check(len(other.get('/api/ledger').json()['refunds'])==3,'Session records leaked'); print('PASS: independent visitor session',flush=True)
        print('Deployment smoke test: PASS'); return 0
    except (AssertionError,KeyError,TypeError,StopIteration,ValueError,httpx.HTTPError) as e:
        print('Deployment smoke test: FAIL —',str(e) if isinstance(e,AssertionError) else type(e).__name__); return 1

if __name__=='__main__': raise SystemExit(main())
