"""Opt-in real PostgreSQL check using a fresh, disposable schema.

Never use another application's DB. No API calls and no mutations of existing
OpsLedger tables: create and drop only the random verification schema.
"""
import os
from getpass import getpass
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema
from fastapi.testclient import TestClient
from app import create_app
from opsledger.config import Settings
from opsledger.db import normalize_database_url


def must(condition,message):
    if not condition: raise AssertionError(message)


def main():
    raw=os.getenv('EVAL_POSTGRES_URL') or getpass('Dedicated PostgreSQL connection URI (hidden): ')
    engine=None; apps=[]; created=False; schema='opsledger_verify_'+uuid4().hex; ok=False
    try:
        url=make_url(normalize_database_url(raw.strip()))
        must(url.get_backend_name()=='postgresql','A PostgreSQL URI is required.')
        engine=create_engine(url,pool_pre_ping=True,connect_args={'connect_timeout':10})
        with engine.begin() as connection: connection.execute(CreateSchema(schema))
        created=True
        cfg=replace(Settings.from_env(),database_url=raw.strip(),test_schema=schema,llm_api_key='',backup_api_key='',require_llm=False,secure_cookie=False,retry_delay=0)
        app=create_app(cfg); apps.append(app)
        with TestClient(app) as c:
            must(c.post('/api/session',json={}).status_code==200,'Session initialization failed')
            w=c.cookies.get('opsledger_session')
            def ledger():
                r=c.get('/api/ledger'); must(r.status_code==200,'Ledger failed'); return r.json()
            def proposal(msg,chaos=False):
                r=c.post('/api/chat',json={'message':msg,'chaos':chaos}); must(r.status_code==200,'Chat failed'); p=r.json().get('approval'); must(p,'Approval missing'); return {k:p[k] for k in ('approval_id','idempotency_key')}
            def approve(p):
                r=c.post('/api/confirm',json=p); must(r.status_code==200,'Confirm failed'); return r.json()
            must(len(ledger()['orders'])==30 and len(ledger()['refunds'])==3,'Seed data mismatch'); print('PASS: PostgreSQL seed and ledger')
            p=proposal('Refund ORD-1001 for a regular return.')
            with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(lambda _:approve(p),range(4)))
            must(all(r['state']=='completed' and r['amount_paise']==190000 for r in results),'Refund result mismatch')
            must(len({r['refund_id'] for r in results})==1 and sum(not r['replayed'] for r in results)==1,'Concurrent idempotency failed')
            must(sum(r['order_id']=='ORD-1001' for r in ledger()['refunds'])==1,'Duplicate refund'); print('PASS: four concurrent confirmations, one refund')
            q=proposal('Refund ORD-1029 for a regular return.',True); r=approve(q)
            must(r['state']=='completed' and [t['status'] for t in r['trace'] if t['step']=='refund_attempt']==['503','success'],'503 recovery failed'); print('PASS: temporary failure recovery')
            q=proposal('Cancel and refund ORD-1030.',True); r=approve(q)
            l=ledger(); o=next(x for x in l['orders'] if x['order_id']=='ORD-1030')
            must(r['state']=='escalated' and o['shipment_status']=='pending' and not any(x['order_id']=='ORD-1030' for x in l['refunds']) and any(x['id']==r['escalation_id'] for x in l['escalations']),'Compensation failed'); print('PASS: compensation + escalation')
            with TestClient(app) as other:
                must(other.post('/api/session',json={}).status_code==200,'Second session failed')
                must(other.post('/api/confirm',json=p).status_code==403,'Session isolation failed')
                must(len(other.get('/api/ledger').json()['refunds'])==3,'Session data leaked'); print('PASS: workspace isolation')
        app.state.db.engine.dispose()
        restarted=create_app(cfg); apps.append(restarted)
        with TestClient(restarted) as c:
            c.cookies.set('opsledger_session',w)
            l=c.get('/api/ledger').json(); must(sum(x['order_id']=='ORD-1001' for x in l['refunds'])==1,'Persistence failed')
            must(c.post('/api/confirm',json=p).json()['replayed'],'Idempotency after restart failed'); print('PASS: database persists after app restart')
        ok=True
    except AssertionError as exc: print('FAIL:',exc)
    except Exception as exc:
        # Do not print DB URI, connection exceptions or SQL containing credentials.
        print('FAIL:',type(exc).__name__,'— check PostgreSQL driver, connectivity, SSL and schema privileges.')
    finally:
        for app in apps: app.state.db.engine.dispose()
        if created:
            try:
                with engine.begin() as connection: connection.execute(DropSchema(schema,cascade=True))
                print('Temporary verification schema removed.')
            except Exception: print('Cleanup failed for temporary schema:',schema); ok=False
        if engine is not None: engine.dispose()
    print('PostgreSQL verification:', 'PASS' if ok else 'FAIL')
    return int(not ok)

if __name__=='__main__': raise SystemExit(main())
