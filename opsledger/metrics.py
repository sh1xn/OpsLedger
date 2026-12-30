"""Measured, workspace-scoped operational metrics; no fabricated tokens or costs."""
import math
from sqlalchemy import select
from opsledger.db import TicketMetric, uid, now


def provider_usage(provider):
    sent=[a for a in provider.get('attempts',[]) if a.get('sent')]
    inputs=outputs=total=0; unknown_tokens=unknown_cost=0; cost=0.0
    for a in sent:
        u=a.get('usage',{})
        inputs+=u.get('prompt_tokens',0); outputs+=u.get('completion_tokens',0)
        if 'total_tokens' in u: total+=u['total_tokens']
        elif 'prompt_tokens' in u and 'completion_tokens' in u: total+=u['prompt_tokens']+u['completion_tokens']
        else: unknown_tokens+=1
        if a.get('estimated_usd') is None: unknown_cost+=1
        else: cost+=a['estimated_usd']
    return {'input_tokens':inputs,'output_tokens':outputs,'total_tokens':total,
            'estimated_usd':round(cost,10),'calls':len(sent),'unknown_token_calls':unknown_tokens,'unknown_cost_calls':unknown_cost}


def record_chat(s,w,response,provider,ticket_id):
    a=response.get('approval'); ident=uid()
    m=TicketMetric(id=ident,ticket_id=ticket_id,workspace=w,approval_id=a['approval_id'] if a else None,
                   mode='degraded' if provider.get('degraded') else provider['mode'],
                   provider=provider.get('provider'),chat_ms=response['duration_ms'],execution_ms=0,
                   usage=provider_usage(provider),status='awaiting_approval' if a else 'escalated' if response.get('escalated') else 'awaiting_input' if response.get('needs_input') else 'answered',created_at=now())
    s.add(m)
    response['ticket_id']=ticket_id
    response['metrics']={'chat_ms':m.chat_ms,**m.usage}


def set_outcome(s,w,approval_id,status,elapsed=0):
    m=s.scalar(select(TicketMetric).where(TicketMetric.workspace==w,TicketMetric.approval_id==approval_id))
    if m and m.status=='awaiting_approval': m.status=status; m.execution_ms=round(elapsed,2)
    return m.ticket_id if m else None


def percentile(values,p):
    """Nearest rank, with no invented samples."""
    return round(sorted(values)[max(0,math.ceil(len(values)*p)-1)],2) if values else None


def report(s,w):
    rows=list(s.scalars(select(TicketMetric).where(TicketMetric.workspace==w).order_by(TicketMetric.created_at,TicketMetric.id)))
    fields=('input_tokens','output_tokens','total_tokens','calls','unknown_token_calls','unknown_cost_calls')
    groups={}
    for r in rows:
        t=groups.setdefault(r.ticket_id,{'ticket_id':r.ticket_id,'created_at':r.created_at,'turns':0,'chat_ms':0.0,
              'execution_ms':0.0,'estimated_usd':0.0,'modes':[], 'providers':[], **{k:0 for k in fields}})
        t['turns']+=1; t['chat_ms']+=r.chat_ms; t['execution_ms']+=r.execution_ms; t['status']=r.status
        if r.mode not in t['modes']: t['modes'].append(r.mode)
        if r.provider and r.provider not in t['providers']: t['providers'].append(r.provider)
        for k in fields: t[k]+=r.usage.get(k,0)
        t['estimated_usd']+=r.usage.get('estimated_usd',0)
    tickets=list(groups.values())
    for t in tickets:
        t['active_ms']=round(t['chat_ms']+t['execution_ms'],2)
        for k in ('chat_ms','execution_ms'): t[k]=round(t[k],2)
        t['estimated_usd']=round(t['estimated_usd'],10)
        t['mode']=' + '.join(t['modes']); t['provider']=' + '.join(t['providers']) or None
    times=[t['active_ms'] for t in tickets]
    totals={k:sum(t[k] for t in tickets) for k in fields}
    cost=round(sum(t['estimated_usd'] for t in tickets),10)
    return {'sample_count':len(tickets),'turn_count':len(rows),'p50_ms':percentile(times,.5),'p95_ms':percentile(times,.95),
            **totals,'estimated_usd':cost,'mean_known_usd_per_ticket':round(cost/len(tickets),10) if tickets else None,
            'llm_tickets':sum('llm' in t['modes'] for t in tickets),'degraded_tickets':sum('degraded' in t['modes'] for t in tickets),
            'tickets':list(reversed(tickets))[:80]}
