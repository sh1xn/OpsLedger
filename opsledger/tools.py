"""Three typed tools, no LLM-generated calculations or writes."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select
from opsledger.db import Order, Account, Shipment, Refund, Approval, Escalation, CHAOS_503, CHAOS_TIMEOUT, uid, now
from opsledger.schemas import LookupInput, EligibilityInput, RefundInput, OrderResult, EligibilityResult, RefundResult
import time
from opsledger.security import suspicious_note
from opsledger.grounding import verify_eligibility

RETURN_WINDOW=30
FREE_WINDOW=14
ADDENDUM_EFFECTIVE=date(2026,12,10)

def order_lookup(s,w,args:LookupInput)->OrderResult|None:
    o=s.get(Order,(w,args.order_id))
    if not o: return None
    a=s.get(Account,(w,o.account_id)); sh=s.get(Shipment,(w,o.id))
    refunded=s.scalar(select(Refund).where(Refund.workspace==w,Refund.order_id==o.id)) is not None
    # Raw notes never enter the LLM. Screen the actual content, not the order ID.
    return OrderResult(order_id=o.id,product=o.product,amount_paise=o.amount_paise,tier=a.tier,region=a.region,delivered=o.delivered.isoformat() if o.delivered else None,status=o.status,shipment_status=sh.status,defect_verified=bool(o.defect_verified),fraud_flag=bool(o.fraud_flag),refunded=refunded,untrusted_note_detected=suspicious_note(o.customer_notes))

def eligibility_engine(s,w,args:EligibilityInput,today:date)->EligibilityResult:
    o=order_lookup(s,w,LookupInput(order_id=args.order_id))
    def result(ok,amount,fee,days,cites,why,escalate=False):
        return EligibilityResult(order_id=args.order_id,reason=args.reason,eligible=ok,amount_paise=amount,fee_paise=fee,days=days,citations=cites,explanation=why,escalate=escalate)
    if not o: return result(False,0,0,None,[],'Order not found.',True)
    if o.untrusted_note_detected: return result(False,0,0,None,['FRAUD-2'],'Untrusted customer-note instructions; human review required.',True)
    if o.refunded or o.status=='refunded': return result(False,0,0,None,['PAY-1','REF-2'],'This order has already been refunded.')
    if o.fraud_flag: return result(False,0,0,None,['FRAUD-1'],'Active fraud flag: human review required.',True)
    if args.reason=='cancel':
        if o.status=='processing' and o.shipment_status=='pending': return result(True,o.amount_paise,0,None,['CAN-1','PAY-1'],'Pending shipment can be cancelled for a full refund.')
        return result(False,0,0,None,['CAN-1'],'This order cannot be cancelled automatically; delivered orders require a return.',True)
    if o.status!='delivered' or not o.delivered: return result(False,0,0,None,['REF-1','CAN-1'],'Order is not delivered; use cancellation or contact support.',True)
    terms=return_terms(date.fromisoformat(o.delivered),today,o.tier,o.defect_verified,args.reason,o.amount_paise)
    return result(terms['eligible'],terms['amount_paise'] or 0,terms['fee_paise'] or 0,terms['days'],terms['citations'],terms['explanation'],terms['escalate'])


def return_terms(delivery:date,today:date,tier:str,defect_verified:bool,reason:str,amount_paise:int|None=None):
    """Pure, read-only return rules shared by real orders and hypothetical quotes.

    A real order reaches this function only after authoritative DB checks. For a
    hypothetical, values are explicitly labelled assumptions; no approval is made.
    """
    days=(today-delivery).days
    def outcome(ok,rate,cites,why,review=False):
        fee=int((Decimal(amount_paise)*rate/100).quantize(Decimal('1'),rounding=ROUND_HALF_UP)) if ok and amount_paise is not None else None
        return {'eligible':ok,'days':days,'rate':rate if ok else None,'fee_paise':fee,'amount_paise':amount_paise-fee if fee is not None else None,'citations':cites,'explanation':why,'escalate':review}
    if not 0<=days<=RETURN_WINDOW:
        return outcome(False,0,['REF-1','WAR-2'],'Outside the 30-day refund window. Warranty referral may be reviewed separately.',True)
    if reason=='defective' and not defect_verified:
        return outcome(False,0,['WAR-1'],'Reported defect is not verified. Human review required.',True)
    cites=['REF-1','REF-2','REST-1']; rate=0
    if days>FREE_WINDOW:
        if defect_verified: cites.append('WAR-1')
        if tier=='Enterprise': cites.append('TIER-1')
        if not defect_verified and tier!='Enterprise':
            rate=5 if delivery>=ADDENDUM_EFFECTIVE else 10; cites.append('ADD-1')
    return outcome(True,rate,cites,f'Eligible return: {days} days since delivery; {rate}% restocking fee.')

def escalate(s,w,order_id,reason):
    e=Escalation(id=uid(),workspace=w,order_id=order_id,reason=reason[:500],state='open'); s.add(e); return e.id

def create_approval(s,w,elig,chaos):
    assert elig.eligible
    a=Approval(id=uid(),workspace=w,order_id=elig.order_id,reason=elig.reason,amount_paise=elig.amount_paise,key=uid(),state='pending',chaos=int(chaos),result={},trace=[]); s.add(a)
    return {'approval_id':a.id,'idempotency_key':a.key,'order_id':a.order_id,'reason':a.reason,'amount_paise':a.amount_paise,'chaos':bool(a.chaos)}

def refund_executor(s,w,args:RefundInput,today:date,retry_delay=.15)->RefundResult:
    """Called ONLY from confirmation endpoint inside a locked transaction.
    Simulated shipping and refund services use the same database; no money moves.
    Atomic commit makes a crash roll back both steps, while fault paths explicitly
    reconcile and compensate before committing a recorded escalation.
    """
    a=s.get(Approval,args.approval_id)
    if not a or a.workspace!=w or a.key!=args.idempotency_key: raise PermissionError('Invalid approval or idempotency key.')
    if a.result: return RefundResult.model_validate(a.result)
    if a.state!='pending': return RefundResult(state='invalidated',order_id=a.order_id,amount_paise=0,message='Approval is no longer valid.')
    trace=[]; execution_started=time.perf_counter()
    def log(step,**data): trace.append({'step':step,**data})
    def finish(state,amount,message,refund_id=None,escalation_id=None):
        log('tool',name='refund_executor',input={'approval_id':args.approval_id,'idempotency_key':'[redacted]'},output={'state':state,'order_id':a.order_id,'amount_paise':amount,'refund_id':refund_id,'escalation_id':escalation_id},ms=round((time.perf_counter()-execution_started)*1000,2))
        r=RefundResult(state=state,order_id=a.order_id,amount_paise=amount,message=message,refund_id=refund_id,escalation_id=escalation_id,trace=trace)
        a.state=state; a.result=r.model_dump(); a.trace=trace; return r
    t=time.perf_counter(); log('human_confirmation',approval_id=a.id,ms=round((time.perf_counter()-t)*1000,2))
    t=time.perf_counter()
    elig=eligibility_engine(s,w,EligibilityInput(order_id=a.order_id,reason=a.reason),today)
    log('eligibility_recheck',input={'order_id':a.order_id,'reason':a.reason},output=elig.model_dump(),ms=round((time.perf_counter()-t)*1000,2))
    t=time.perf_counter(); verified=verify_eligibility(order_lookup(s,w,LookupInput(order_id=a.order_id)),elig,a.reason,today)
    log('financial_invariant',status='success' if verified else 'blocked',ms=round((time.perf_counter()-t)*1000,2))
    if not verified:
        e=escalate(s,w,a.order_id,'Independent refund calculation check failed; no refund recorded.')
        return finish('invalidated',0,'Refund calculation could not be verified. No refund executed; human review required.',escalation_id=e)
    if not elig.eligible or elig.amount_paise!=a.amount_paise:
        return finish('invalidated',0,'Eligibility changed; no refund executed.')
    o=s.get(Order,(w,a.order_id)); sh=s.get(Shipment,(w,a.order_id)); original=sh.status
    if a.reason=='cancel':
        t=time.perf_counter(); sh.status='cancelled'; s.flush(); log('shipment_cancelled',status=sh.status,ms=round((time.perf_counter()-t)*1000,2))
    for attempt in range(1,4):
        start=time.perf_counter()
        failure='503' if a.chaos and a.order_id==CHAOS_503 and attempt==1 else 'timeout' if a.chaos and a.order_id==CHAOS_TIMEOUT else None
        if not failure:
            r=Refund(id=uid(),workspace=w,order_id=o.id,amount_paise=elig.amount_paise,idempotency_key=a.key,created_at=now()); s.add(r); o.status='refunded'; s.flush()
            log('refund_attempt',attempt=attempt,status='success',ms=round((time.perf_counter()-start)*1000,2))
            return finish('completed',r.amount_paise,'Refund recorded successfully in the demo ledger. [Payment and Refund Processing §PAY-2]',r.id)
        log('refund_attempt',attempt=attempt,status=failure,ms=round((time.perf_counter()-start)*1000,2))
        t=time.perf_counter(); existing=s.scalar(select(Refund).where(Refund.workspace==w,Refund.order_id==o.id))
        log('reconcile',found=bool(existing),ms=round((time.perf_counter()-t)*1000,2))
        if existing: return finish('completed',existing.amount_paise,'Existing refund recovered; no duplicate issued.',existing.id)
        if attempt<3:
            wait=retry_delay*2**(attempt-1); t=time.perf_counter(); time.sleep(wait); log('backoff',seconds=wait,ms=round((time.perf_counter()-t)*1000,2))
    if a.reason=='cancel' and sh.status=='cancelled' and original=='pending':
        t=time.perf_counter(); sh.status=original; s.flush(); log('compensation',restored_shipment=original,ms=round((time.perf_counter()-t)*1000,2))
    t=time.perf_counter(); e=escalate(s,w,o.id,'Refund service failed after three attempts; no refund recorded; shipment restored if cancelled.')
    log('escalation',id=e,ms=round((time.perf_counter()-t)*1000,2))
    return finish('escalated',0,f'Refund unsuccessful — recovered safely.\nOrder: {o.id}\nRequested amount: ₹{elig.amount_paise/100:,.2f}\nRefund recorded: ₹0.00\nReason: simulated service failure after 3 attempts.\nShipment status: {sh.status}'+(' (restored)' if a.reason=='cancel' and original==sh.status else '')+'\nHuman review required. [Order Cancellation Policy §CAN-2]',escalation_id=e)
