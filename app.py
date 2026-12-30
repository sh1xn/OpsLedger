"""FastAPI HTTP boundary. Browser receives no provider key and cannot write orders directly."""
from pathlib import Path
import os
import time
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from urllib.parse import urlsplit
from opsledger.config import Settings
from opsledger.db import Database, Workspace, Order, Shipment, Refund, Approval, Escalation, Account
from opsledger.schemas import ChatInput, RefundInput, RejectInput
from opsledger.agent import Agent
from opsledger.tools import refund_executor
from opsledger.metrics import report, set_outcome
from opsledger.http_safety import WindowBudget, PublicBoundary
from opsledger.grounding import sources_valid

ROOT=Path(__file__).resolve().parent

def create_app(settings=None):
    settings=settings or Settings.from_env(); db=Database(settings); agent=Agent(db,settings)
    app=FastAPI(title='OpsLedger',version='2.0.0'); app.state.db=db; app.state.agent=agent
    app.add_middleware(PublicBoundary,rpm=settings.public_write_rpm)
    creations=WindowBudget(settings.session_create_rpm); chat_budget=WindowBudget(settings.workspace_chat_rpm)
    def new_workspace():
        if not creations.reserve(): raise HTTPException(429,'Demo session creation limit reached. Try again shortly.',headers={'Retry-After':'60'})
        return db.create_workspace()
    app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
    @app.get('/')
    def home(): return FileResponse(ROOT/'static'/'index.html')
    @app.get('/health')
    def health():
        try:
            with db.session() as s: s.execute(text('SELECT 1')).scalar_one()
        except SQLAlchemyError: raise HTTPException(503,'Database unavailable.') from None
        if not sources_valid(agent.retriever): raise HTTPException(503,'Policy source versions require review.')
        return {'status':'ok','database':'sqlite' if db.sqlite else 'postgresql','llm_configured':bool(settings.llm_api_key or settings.backup_api_key),'llm_required':settings.require_llm,'version':'2.0.0'}
    def workspace(request):
        w=request.cookies.get('opsledger_session','')
        if len(w)!=64 or not db.exists(w): raise HTTPException(401,'Initialize a demo session first.')
        return w
    def check_origin(request):
        # SameSite cookies + same-origin JSON API; reject cross-site browser writes.
        origin=request.headers.get('origin')
        if origin:
            try: parsed=urlsplit(origin)
            except ValueError: raise HTTPException(403,'Cross-origin request blocked.') from None
            scheme='https' if settings.secure_cookie else request.url.scheme
            if parsed.scheme!=scheme or parsed.netloc.lower()!=request.headers.get('host','').lower() or parsed.path or parsed.query or parsed.fragment:
                raise HTTPException(403,'Cross-origin request blocked.')
    @app.post('/api/session')
    def session(request:Request,response:Response):
        check_origin(request)
        w=request.cookies.get('opsledger_session','')
        if len(w)!=64 or not db.exists(w): w=new_workspace()
        response.set_cookie('opsledger_session',w,httponly=True,samesite='strict',secure=settings.secure_cookie,max_age=86400*7)
        with db.session() as s:
            ws=s.get(Workspace,w); messages=ws.messages
        return {'messages':messages,'demo_date':settings.demo_date.isoformat(),'llm_configured':bool(settings.llm_api_key or settings.backup_api_key)}
    @app.post('/api/reset')
    def reset(request:Request,response:Response):
        check_origin(request); w=new_workspace()
        response.set_cookie('opsledger_session',w,httponly=True,samesite='strict',secure=settings.secure_cookie,max_age=86400*7)
        return {'messages':[]}
    @app.post('/api/chat')
    def chat(body:ChatInput,request:Request):
        check_origin(request); w=workspace(request)
        if not chat_budget.reserve(w): raise HTTPException(429,'Too many requests in this demo. Try again shortly.',headers={'Retry-After':'60'})
        try: return agent.chat(w,body.message,body.chaos)
        except ValueError as e: raise HTTPException(409,str(e)) from None
        except RuntimeError as e: raise HTTPException(503,str(e)) from None
    @app.post('/api/confirm')
    def confirm(body:RefundInput,request:Request):
        check_origin(request); w=workspace(request)
        started=time.perf_counter()
        try:
            with db.session(w,write=True) as s:
                a=s.get(Approval,body.approval_id); replay=bool(a and a.workspace==w and a.result)
                if a and a.workspace==w and a.state=='pending' and not sources_valid(agent.retriever):
                    raise HTTPException(409,'Policy versions changed; refund not executed. Human review required.')
                result=refund_executor(s,w,body,settings.demo_date,settings.retry_delay)
                if not replay:
                    ticket_id=set_outcome(s,w,body.approval_id,result.state,(time.perf_counter()-started)*1000)
                    ws=s.get(Workspace,w)
                    if ticket_id and ws.state.get('_metric_ticket')==ticket_id:
                        ws.state={k:v for k,v in ws.state.items() if k!='_metric_ticket'}
                    ws.messages=(ws.messages+[{'role':'assistant','text':result.message,'trace':result.trace,'approval':None,'citations':[],'result':result.model_dump()}])[-40:]
                return {**result.model_dump(),'replayed':replay}
        except PermissionError as e: raise HTTPException(403,str(e)) from None
    @app.post('/api/reject')
    def reject(body:RejectInput,request:Request):
        check_origin(request); w=workspace(request)
        with db.session(w,write=True) as s:
            a=s.get(Approval,body.approval_id)
            if not a or a.workspace!=w: raise HTTPException(404,'Approval not found.')
            if a.state=='pending':
                a.state='rejected'; ticket_id=set_outcome(s,w,a.id,'rejected')
                ws=s.get(Workspace,w)
                if ticket_id and ws.state.get('_metric_ticket')==ticket_id: ws.state={k:v for k,v in ws.state.items() if k!='_metric_ticket'}
            return {'state':a.state}
    @app.get('/api/ledger')
    def ledger(request:Request):
        w=workspace(request)
        with db.session() as s:
            orders=[]
            for o in s.scalars(select(Order).where(Order.workspace==w).order_by(Order.id)):
                a=s.get(Account,(w,o.account_id)); sh=s.get(Shipment,(w,o.id))
                orders.append({'order_id':o.id,'product':o.product,'tier':a.tier,'region':a.region,'amount_paise':o.amount_paise,'delivered':o.delivered.isoformat() if o.delivered else None,'status':o.status,'shipment_status':sh.status})
            refunds=[{'refund_id':r.id,'order_id':r.order_id,'amount_paise':r.amount_paise,'created_at':r.created_at} for r in s.scalars(select(Refund).where(Refund.workspace==w).order_by(Refund.created_at.desc()))]
            escalations=[{'id':e.id,'order_id':e.order_id,'reason':e.reason,'state':e.state} for e in s.scalars(select(Escalation).where(Escalation.workspace==w))]
            approvals={a.id:a.state for a in s.scalars(select(Approval).where(Approval.workspace==w))}
            return {'orders':orders,'refunds':refunds,'escalations':escalations,'approvals':approvals}
    @app.get('/api/metrics')
    def metrics(request:Request):
        w=workspace(request)
        with db.session() as s: return report(s,w)
    @app.get('/api/policies')
    def policies(): return {'sections':[x.data() for x in agent.retriever.sections.values()]}
    return app

# Lazy ASGI entrypoint avoids creating an unused default DB when importing tests.
app = create_app() if (
    __name__ == "__main__"
    or os.getenv("OPSLEDGER_ASGI", "").strip().lower() == "true"
    or os.getenv("VERCEL") == "1"
) else None
if __name__=='__main__':
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=8000)
