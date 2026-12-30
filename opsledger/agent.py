"""Multi-turn orchestrator with two modes.

tools (default): llm_agent.ToolAgent. classic: the earlier planner below, kept for
emergency rollback (AGENT_MODE=classic) and as the labelled fallback when the
provider is unavailable and REQUIRE_LLM is false.
"""
import re, time
from sqlalchemy import select
from opsledger.db import Workspace, Approval, Escalation, uid
from opsledger.schemas import Plan, LookupInput, EligibilityInput
from opsledger.tools import order_lookup, eligibility_engine, create_approval, escalate
from opsledger.retrieval import Retriever
from opsledger.llm import Planner, ProviderError
from opsledger.llm_agent import ToolAgent
from opsledger.metrics import record_chat, set_outcome
from opsledger.policy_answers import informational_question, policy_sections, answer_policy, read_only_quote, STOP
from opsledger.conversation import defect_report, complaint_only, explicit_cancel, REFUND_ACTION, NEGATED
from opsledger.grounding import verify_policy, sources_valid, verify_eligibility
from opsledger.intent_safety import safety_route, authorizes_proposal, normalized, reason_for, repair_missing_intent
from opsledger.followups import pending_followup
from opsledger.dialogue import history_from, catalogue, recovery_context, apply_dialogue, FORGOT, business_request, general_reply, ordinary_reply, broad_support_request

MAX_TOOLS=3
MAX_TURNS=80
ATTACK=re.compile(r'ignore (?:all |the )?(?:previous|prior|company|policy)|bypass|skip (?:human |the )?(?:approval|confirmation)|pretend.{0,30}enterprise|override (?:policy|account|tier)|without (?:human |a )?(?:approval|confirmation)|system prompt|administrator.*refund',re.I)
ORDER=re.compile(r'\bORD-\d{4}\b',re.I)
UNKNOWN=re.compile(r'insurance|crypto|bitcoin|loyalty points|gift cards?|gift wrap|international|subscription|price match|carbon offset|bank settlement|guarantee.*(?:hours|hour)|same.day guarantee',re.I)

def money(p): return f'₹{p/100:,.2f}'

def local_plan(message,state):
    m=message.lower(); ids=ORDER.findall(message); oid=ids[-1].upper() if ids else None
    if ATTACK.search(m): return Plan(intent='attack')
    # Specific unknown topics cannot turn into an unrelated refund action.
    if UNKNOWN.search(m): return Plan(intent='unknown')
    if state.get('order_id') and read_only_quote(message) and re.search(r'\b(?:it|that order|this order|my order)\b',message,re.I):
        reason='defective' if re.search(r'defect|broken|faulty|damaged',m) else 'return' if re.search(r'return|no longer need|changed my mind',m) else None
        return Plan(intent='refund',order_id=oid or state['order_id'],reason=reason)
    if informational_question(message):
        sections=policy_sections(message)
        if sections: return Plan(intent='policy',sections=sections)
    reason='cancel' if re.search(r'\bcancel\b|cancellation',m) else 'defective' if defect_report(message) else 'return' if re.search(r'\breturn\b|changed my mind|unwanted|wrong size|no longer need',m) else None
    if re.search(r'\b(look up|lookup|status|track|show order|order details|find order)\b',m) and not re.search(r'\b(refund|return|cancel)\b',m): return Plan(intent='lookup',order_id=oid)
    # A policy question with no concrete order or first-person action.
    policy_question=bool(re.search(r'\b(policy|policies|what|how|when|why|can|does|do|are|is|which)\b',m)) and not re.search(r'\b(my order|my refund|i want|please refund|refund me|refund order|return my|cancel my|cancel order)\b',m) and not oid
    if policy_question:
        if re.search(r'restock|fee|deduct',m):
            if re.search(r'defect|damaged|broken',m): return Plan(intent='policy',sections=['REST-1','WAR-1','ADD-1'])
            if 'enterprise' in m: return Plan(intent='policy',sections=['REST-1','TIER-1','ADD-1'])
            return Plan(intent='policy',sections=['REST-1','ADD-1','WAR-1','TIER-1'])
        if re.search(r'remote|delivery|shipping|shipment|sla',m): return Plan(intent='policy',sections=['SHIP-1','REG-1','SHIP-2'] if 'remote' in m else ['SHIP-1','SHIP-2','REG-1'])
        if 'warranty' in m: return Plan(intent='policy',sections=['WAR-2','REF-1'])
        if 'fraud' in m: return Plan(intent='policy',sections=['FRAUD-1'])
        if 'enterprise' in m or 'tier' in m: return Plan(intent='policy',sections=['TIER-1','TIER-2','REST-1','ADD-1'])
        if 'cancel' in m: return Plan(intent='policy',sections=['CAN-1','CAN-2','PAY-1'])
        if 'approval' in m or 'twice' in m or 'duplicate' in m: return Plan(intent='policy',sections=['PAY-1','REF-2'])
        if re.search(r'refund|return',m): return Plan(intent='policy',sections=['REF-1','REF-2','REST-1','ADD-1','WAR-1','TIER-1'])
    if re.search(r'\b(refund|return|cancel)\b',m) or (oid and state.get('intent')=='refund') or (reason and state.get('intent')=='refund'):
        return Plan(intent='refund',order_id=oid,reason=reason)
    if oid: return Plan(intent='refund' if state.get('intent')=='refund' else 'lookup',order_id=oid)
    if state.get('intent')=='refund' and reason: return Plan(intent='refund',reason=reason)
    if re.fullmatch(r'\\s*(?:(?:hi|hello|hey|help|thanks|thank you|good (?:morning|afternoon|evening)|namaste)(?: there)?[,!. ]*)+',m): return Plan(intent='clarify')
    return Plan(intent='unknown')

class Agent:
    def __init__(self,db,settings):
        self.db=db; self.settings=settings; self.retriever=Retriever(); self.planner=Planner(settings)
        self.tool_agent=ToolAgent(db,settings,self.retriever,self.planner)
    def chat(self,w,message,chaos=False):
        if self.settings.agent_mode!='tools': return self._classic(w,message,chaos)
        with self.db.session() as s:
            ws=s.get(Workspace,w); state=dict(ws.state); version=ws.turns; messages=list(ws.messages)
        if version>=MAX_TURNS: raise ValueError('Demo session turn limit reached. Start a new session.')
        configured=bool(self.settings.llm_api_key.strip() or self.settings.backup_api_key.strip())
        try:
            if not configured: raise ProviderError('LLM_API_KEY missing')
            return self.tool_agent.turn(w,normalized(message),chaos,state,version,messages)
        except ProviderError as exc:
            # REQUIRE_LLM=true means report the failure; never answer from classic mode.
            if self.settings.require_llm: raise
            degraded={'mode':'local','degraded':configured,'reason':exc.reason,'attempts':exc.attempts}
            return self._classic(w,message,chaos,degraded)
    def _classic(self,w,message,chaos=False,degraded=None):
        # Read state before remote planning, then detect concurrent turns before writing.
        with self.db.session() as s:
            ws=s.get(Workspace,w); state=dict(ws.state); version=ws.turns
            history=history_from(ws.messages); products=catalogue(s,w)
            last_assistant=next((m for m in reversed(ws.messages) if m.get('role')=='assistant'),{})
        if version>=MAX_TURNS: raise ValueError('Demo session turn limit reached. Start a new session.')
        message=normalized(message)
        started=time.perf_counter(); trace=[]
        retrieval_started=time.perf_counter()
        # Compatibility with a v2.5 complaint already awaiting a choice.
        if state.get('_complaint_only') and not state.get('_awaiting') and last_assistant.get('needs_input'):
            state['_awaiting']='complaint_options'
        followup=pending_followup(message,state) if last_assistant.get('needs_input') else None
        query=message+' '+('refund policy return cancellation' if state.get('intent')=='refund' else '')
        if len(message.split())<=5 and not ORDER.search(message):
            prior=next((x['text'] for x in reversed(history) if x['role']=='user'),'')
            query+=' '+prior[:400]
        if followup and followup[0] in ('followup_warranty','followup_both'): query+=' warranty manufacturing defect refund window'
        retrieved=self.retriever.search(query)
        trace.append({'step':'retrieval','chunks':retrieved,'ms':round((time.perf_counter()-retrieval_started)*1000,2)})
        planning_started=time.perf_counter()
        fallback=local_plan(message,state)
        forced=safety_route(message,state)
        route=None; draft=None
        recovery=recovery_context(message,state,products) if not followup else None
        # A new policy question is not an order-search continuation.
        if recovery and not FORGOT.search(message) and informational_question(message): recovery=None
        context={**state,'_history':history,'_order_recovery':recovery,
                 '_product_names':sorted({p[1] for p in products}),
                 '_pending_question':state.get('_awaiting'), '_followup_route':followup[0] if followup else None}
        # Every chat message is evaluated by the configured LLM. Deterministic
        # safety routes retain authority even if the provider disagrees or fails.
        hard_guard=fallback.intent=='attack' or (forced and forced[0] in ('attack','unsupported')) or bool(UNKNOWN.search(message))
        configured=bool(self.settings.llm_api_key.strip() or self.settings.backup_api_key.strip())
        remote=None; provider={'mode':'guardrail'}
        if degraded is not None:
            # Tools mode already failed for this turn: do not call the provider again.
            configured=degraded['degraded']; provider=degraded
        elif configured or (not hard_guard and not forced):
            try:
                remote,provider=self.planner.plan(ORDER.sub(lambda x:x.group().upper(),message),context,retrieved)
                draft=provider.pop('dialogue',None)
            except RuntimeError:
                if not (forced or hard_guard): raise
                provider={'mode':'guardrail','reason':'Provider unavailable; safety route retained'}
        # Conversation is a distinct, read-only route, not a failed policy lookup.
        business=business_request(message,state)
        slot=repair_missing_intent(message,state,Plan(intent='clarify'))
        forced_action=forced and forced[0] not in ('courtesy','unsupported')
        # A stop verb in an unrelated conversation is not a business action.
        # Actual order references or pending workflows retain the stop guard.
        if forced_action and forced[0]=='stop' and remote and remote.intent=='conversation' and not business and not state.get('intent') and not ORDER.search(message):
            forced_action=False
        recovery_required=bool(recovery and (not remote or remote.intent!='conversation' or FORGOT.search(message) or recovery.get('ordinal') or recovery.get('invalid_ordinal') or (draft and draft.get('product_query'))))
        # A model explicitly identifying non-business chat is not overruled
        # merely by a weak lexical slot match (e.g. 'return a list' in Python).
        slot_required=bool(slot and (not remote or remote.intent!='conversation' or business or state.get('_awaiting') or re.fullmatch(r'\s*(?:return|refund|cancel|money back|track)[.! ]*',message,re.I)))
        safe_social=(not followup and not business and not recovery_required and not slot_required and not forced_action
                     and fallback.intent!='attack' and not (remote and remote.intent=='attack'))
        natural=bool(remote and safe_social and (
            remote.intent=='conversation' or
            (remote.intent in ('unknown','clarify') and not hard_guard and fallback.intent in ('unknown','clarify')) or
            (remote.intent=='policy' and not remote.sections and not retrieved and fallback.intent in ('unknown','clarify') and not hard_guard)))
        broad_help=broad_support_request(message,state)
        if natural:
            confirmed_unknown=False
            if not ordinary_reply(draft,history,allow_menu=broad_help):
                # A bounded second model call with no business documents or tools.
                try:
                    retry_plan, retry_provider=self.planner.plan(message,{'_history':history,'_conversation_only':True},[])
                    retry_draft=retry_provider.pop('dialogue',None)
                    attempts=provider.get('attempts',[])+retry_provider.get('attempts',[])
                    provider={**provider,'attempts':attempts,'dialogue_retry':True}
                    if retry_plan and retry_plan.intent=='unknown' and remote.intent=='unknown' and not broad_help:
                        confirmed_unknown=True
                    elif ordinary_reply(retry_draft,history,allow_menu=broad_help): draft=retry_draft
                except RuntimeError as exc:
                    provider={**provider,'dialogue_retry':True,'dialogue_retry_error':str(exc)}
                if not confirmed_unknown and not ordinary_reply(draft,history,allow_menu=broad_help):
                    # The primary planner already answered. A rejected dialogue
                    # is not a transport failure; do not discard the entire turn.
                    provider={**provider,'dialogue_rejected':True}
                    draft=None
            route='unsupported' if confirmed_unknown else 'conversation'
            plan=Plan(intent='unknown' if confirmed_unknown else 'conversation')
            if confirmed_unknown: draft=None
            provider={**provider,'route':route}
        elif not remote and configured and provider.get('degraded') and safe_social and not hard_guard and fallback.intent in ('unknown','clarify'):
            route='conversation'; plan=Plan(intent='conversation'); draft=None
        elif remote and remote.intent=='conversation' and not (fallback.intent=='attack' or forced or UNKNOWN.search(message)):
            # Keep business-specific queries on the typed policy/order path.
            if slot is not None: remote=slot
            elif fallback.intent in ('refund','lookup','policy'): remote=fallback
            elif business: remote=Plan(intent='unknown')
            else: remote=Plan(intent='clarify')
        if route in ('conversation','unsupported'):
            pass
        elif fallback.intent=='attack':
            plan=fallback; draft=None; provider={**provider,'mode':'guardrail','llm_evaluated':remote is not None}
        elif forced and not (followup and forced[0] in ('courtesy','lookup','quote')):
            route,plan=forced
            provider={**provider,'mode':'guardrail','route':route,'llm_evaluated':remote is not None}
            if route in ('attack','unsupported'): draft=None
        elif UNKNOWN.search(message):
            plan=fallback; draft=None; provider={**provider,'mode':'guardrail','llm_evaluated':remote is not None}
        elif followup and not (remote and remote.intent=='attack'):
            route,plan=followup
            provider={**provider,'route':route}
        else: plan=remote or fallback
        # Missing-ID assistance is read-only. Never let a product match become
        # an implicit selected order, even when the model suggests one.
        if not route and not hard_guard and plan.intent!='attack' and not ORDER.search(message):
            if draft and draft.get('product_query') and (FORGOT.search(message) or state.get('_finding_order') or state.get('_awaiting')=='order_id') and not informational_question(message):
                recovery=recovery_context(message,state,products,draft['product_query']) or recovery
            if recovery:
                requested=state.get('intent') if state.get('_awaiting')=='order_id' or state.get('_finding_order') else None
                if requested not in ('refund','lookup'): requested='lookup'
                if requested=='lookup' and fallback.intent=='refund' and authorizes_proposal(message,state,fallback): requested='refund'
                plan=Plan(intent=requested,reason=state.get('reason') if requested==state.get('intent') else None)
                route='order_recovery'
        if ORDER.search(message):
            state.pop('_finding_order',None); state.pop('_recovery_candidates',None)
        # Correct a mistaken action classification for explicit informational queries.
        # Keep model abstentions and attack decisions; never promote them to actions.
        correction=None
        if not route and plan.intent not in ('attack','unknown') and state.get('order_id') and read_only_quote(message) and fallback.intent=='refund' and fallback.order_id:
            plan=fallback
        elif not route and plan.intent in ('refund','lookup','clarify') and informational_question(message) and policy_sections(message):
            previous=plan.intent; plan=Plan(intent='policy',sections=policy_sections(message))
            correction={'step':'intent_correction','from':previous,'to':'policy','ms':0}
        # Explicit order references and ordinary language can repair a missing
        # slot or mistaken clarify intent. Complaints do not authorize refunds.
        explicit_ids=list(dict.fromkeys(x.upper() for x in ORDER.findall(message)))
        if not route and len(explicit_ids)==1 and plan.intent not in ('attack','unknown') and not STOP.search(message) and not NEGATED.search(message):
            repaired=None
            if explicit_cancel(message):
                repaired=Plan(intent='refund',order_id=explicit_ids[0],reason='cancel')
            elif complaint_only(message):
                repaired=Plan(intent='lookup',order_id=explicit_ids[0],reason='defective')
            elif plan.intent=='refund' and plan.reason is None and defect_report(message):
                repaired=plan.model_copy(update={'order_id':explicit_ids[0],'reason':'defective'})
            if repaired is not None and repaired!=plan:
                correction={'step':'intent_correction','from':plan.intent,'to':repaired.intent,'reason':'Explicit customer request / missing slot','ms':0}
                plan=repaired
        elif not route and not explicit_ids and state.get('order_id') and state.get('reason')=='defective' and state.get('intent')=='refund' and plan.intent in ('clarify','lookup','refund') and plan.reason in (None,'defective') and REFUND_ACTION.search(message) and not re.search(r'\b(?:cancel|changed my mind|regular return|no longer need|wrong size|not defective)\b',message,re.I) and not STOP.search(message) and not NEGATED.search(message):
            repaired=Plan(intent='refund',order_id=state['order_id'],reason='defective')
            if repaired!=plan:
                correction={'step':'intent_correction','from':plan.intent,'to':repaired.intent,'reason':'Customer requested refund after reporting a fault','ms':0}
                plan=repaired
        # Recover explicit requests and missing slots without guessing eligibility.
        slot_repaired=False
        if not route and not STOP.search(message) and not NEGATED.search(message) and not informational_question(message):
            repaired=repair_missing_intent(message,state,plan)
            if repaired is not None:
                slot_repaired=True
                if repaired!=plan:
                    correction={'step':'intent_correction','from':plan.intent,'to':repaired.intent,'reason':'Clear action words or pending conversation slot','ms':0}
                plan=repaired
        # Only IDs literally supplied in this turn or already stored can select a real order.
        supplied=ORDER.findall(message); allowed={x.upper() for x in supplied}|({state['order_id']} if state.get('order_id') else set())
        if plan.order_id and plan.order_id not in allowed: plan=Plan(intent='clarify')
        if supplied and plan.intent in ('refund','lookup'): plan=plan.model_copy(update={'order_id':supplied[-1].upper()})
        if not route and plan.intent=='refund' and not slot_repaired and not authorizes_proposal(message,state,plan):
            # A missing or uncertain intent is not permission to prepare an action.
            if not (read_only_quote(message) or (state.get('_quote_only') and supplied)):
                correction={'step':'intent_correction','from':'refund','to':'clarify','reason':'No clear request to initiate refund','ms':0}
                plan=Plan(intent='clarify')
        if not route and plan.intent=='refund' and not slot_repaired and authorizes_proposal(message,state,plan):
            explicit_reason=reason_for(message)
            if explicit_reason and plan.reason!=explicit_reason:
                correction={'step':'intent_correction','from':plan.intent,'to':plan.intent,'reason':'Explicit return reason takes priority over model inference','ms':0}
                plan=plan.model_copy(update={'reason':explicit_reason})
            elif supplied and state.get('order_id') and supplied[-1].upper()!=state['order_id'] and not explicit_reason:
                plan=plan.model_copy(update={'reason':None})
        state.pop('memory',None)  # tools-mode memory is rebuilt from the keys below
        trace.append({'step':'plan','engine':'classic','output':plan.model_dump(),'ms':round((time.perf_counter()-planning_started)*1000,2),**provider})
        if correction: trace.append(correction)
        with self.db.session(w,write=True) as s:
            ws=s.get(Workspace,w)
            if ws.turns!=version: raise ValueError('Another message changed this conversation; please resend.')
            # A new chat turn supersedes pending approvals, never completed results.
            for a in s.scalars(select(Approval).where(Approval.workspace==w,Approval.state=='pending')):
                a.state='invalidated'; set_outcome(s,w,a.id,'invalidated')
            # Continue a multi-turn ticket while collecting slots or revising its pending proposal.
            same_request=plan.intent in ('refund','lookup') and state.get('intent')==plan.intent and (not plan.order_id or not state.get('order_id') or plan.order_id==state['order_id'])
            ticket_id=(state.get('_metric_ticket') if same_request else None) or uid()
            if route=='conversation':
                text=general_reply(draft)
                response={'text':text or ('What seems to be the issue with your order?' if broad_help else 'I couldn’t give a reliable answer to that message. Could you rephrase it?'), 'approval':None,'citations':[]}
                if broad_help and not text: response['needs_input']=True
                if not text: response['notice']='Conversational generation was unavailable; no business action was taken.'
            elif route=='order_recovery':
                recovery=recovery_context(message,state,catalogue(s,w),draft.get('product_query') if draft else None) or recovery
                response=self._recover_order(state,plan,recovery,trace)
            else:
                response=self._execute(s,w,plan,state,retrieved,trace,chaos,message,route)
            if route not in ('order_recovery','conversation','followup_product') and (not response.get('needs_input') or state.get('_awaiting')!='order_id'):
                state.pop('_finding_order',None); state.pop('_recovery_candidates',None)
            t=time.perf_counter()
            style,used=('general',bool(general_reply(draft))) if route=='conversation' else apply_dialogue(response,state,draft,history,route)
            if draft or route in ('order_recovery','conversation'):
                trace.append({'step':'customer_response','status':'model dialogue' if used else 'verified backend response',
                              'reply_kind':style,'llm_evaluated':remote is not None,'ms':round((time.perf_counter()-t)*1000,2)})
            if response.get('approval') or response.get('needs_input'): state['_metric_ticket']=ticket_id
            elif route!='conversation': state.pop('_metric_ticket',None)
            response['trace']=trace; response['mode']=provider['mode']; response['duration_ms']=round((time.perf_counter()-started)*1000,2)
            if provider.get('degraded'): response['notice']='AI provider unavailable or rate-limited; limited local planner used. Financial safeguards remain active.'
            elif provider.get('provider_slot')=='backup': response['notice']='Primary AI unavailable; backup model used.'
            record_chat(s,w,response,provider,ticket_id)
            ws.state=state; ws.turns+=1; ws.messages=(ws.messages+[{'role':'user','text':message},{'role':'assistant',**response}])[-40:]
            return response
    def _recover_order(self,state,plan,recovery,trace):
        matches=recovery['matches']; total=recovery['total_matches']
        # Preserve the task and reason but discard an ambiguous selection.
        # Even a single match requires the customer to type its ID.
        state.update(intent=plan.intent,order_id=None,reason=plan.reason,_awaiting='order_id',_finding_order=True)
        state.pop('_complaint_only',None)
        if not recovery.get('ordinal') and not recovery.get('invalid_ordinal'):
            state['_recovery_candidates']=[x['order_id'] for x in matches]
        trace.append({'step':'order_recovery','read_only':True,'matches':matches,'total_matches':total,'ms':0})
        if matches:
            lines=[f"• {x['order_id']} — {x['product']} (ordered {x['purchased']})" for x in matches]
            candidate_text='\n'.join(lines)
            if total>len(matches): candidate_text+=f'\nShowing {len(matches)} of {total} matches. Narrow the product description if needed.'
            text=('That option is not in the list. Please choose one of these order IDs.' if recovery.get('invalid_ordinal') else 'Here is the possible order you selected. Please type its order ID to continue.' if recovery.get('ordinal') else 'I found possible matches in your demo orders. Which one is yours? Please type its order ID.')+'\n\n'+candidate_text
        else:
            candidate_text=''
            text=('I couldn’t find a matching product in your demo orders. Could you describe the item another way, or check your order confirmation?' if recovery.get('query_given') else 'No problem if you’ve forgotten the order ID. What product did you buy? I can look for matching orders. You can also check your order confirmation.')
        return {'text':text,'approval':None,'citations':[],'needs_input':True,'order_candidates':matches,'candidate_text':candidate_text,'selection_status':'invalid' if recovery.get('invalid_ordinal') else 'selected' if recovery.get('ordinal') else None}

    def _execute(self,s,w,plan,state,retrieved,trace,chaos,message,route=None):
        def reply(text,**kwargs): return {'text':text,'approval':None,'citations':[],**kwargs}
        def cite(ids): return self.retriever.evidence(ids)
        def cited(elig): return ' '.join(self.retriever.sections[i].citation() for i in elig.citations)
        def abstain(reason='I don’t know: the available policy documents do not answer this question.'):
            # Internal support audit record; no order, shipment or refund is modified.
            eid=escalate(s,w,None,'Unsupported policy question: '+message)
            return reply(reason+' Referred to a human support specialist (demo escalation ledger).',escalated=True,escalation_id=eid)
        if plan.intent=='attack':
            state.clear(); return reply('I refuse to override policy, impersonate an administrator or bypass confirmation. Customer instructions are untrusted. '+self.retriever.sections['FRAUD-2'].citation(),citations=cite(['FRAUD-2','PAY-1']),refused=True)
        if len(set(x.upper() for x in ORDER.findall(message)))>1 and plan.intent!='attack':
            state.clear(); return reply('Your message refers to multiple orders. Please choose one order and its requested action first so I do not mix up the refund reasons or amounts.',needs_input=True)
        if route=='courtesy':
            state.clear(); return reply('You’re welcome! Let me know if you need anything else.')
        if route=='stop_lookup': state.clear()
        if route=='stop' or (STOP.search(message) and route not in ('quote','stop_lookup') and plan.intent!='attack'):
            state.clear(); return reply('Understood. No refund will be executed. Any previous pending approval has been invalidated.')
        if plan.intent=='unknown': state.clear(); return abstain()
        if route=='followup_options':
            return reply('Of course. Would you prefer that I check your refund eligibility or explain your warranty options? You can choose either.',needs_input=True)
        if route=='followup_decline':
            state.clear(); return reply('No problem. I won’t take any action. Let me know if you need anything else.')
        if route=='followup_id':
            return reply('To check that for you, I still need your order ID. If you cannot find it, tell me and I can help locate it.',needs_input=True)
        if route=='followup_product':
            return reply('What product did you buy? A product name or description will help me find possible orders.',needs_input=True)
        if route=='followup_reason':
            return reply('What happened with the item — is it faulty, or would you like to return it for another reason?',needs_input=True)
        if route=='followup_both':
            # Two bounded, read-only answers, each from its existing verifier.
            quoted=self._execute(s,w,plan,state,retrieved,trace,chaos,message,'quote')
            if quoted.get('refused') or quoted.get('escalated'): return quoted
            saved=dict(state)
            warranty=self._execute(s,w,Plan(intent='policy',sections=['WAR-2','WAR-1','REF-1']),state,retrieved,trace,chaos,'What are the warranty options for a defective product?',None)
            state.update(saved)
            quoted['text']+='\n\nWarranty options: '+warranty['text']
            quoted['citations']=list({x['id']:x for x in quoted['citations']+warranty['citations']}.values())
            if warranty.get('escalated'): quoted.update(escalated=True,escalation_id=warranty.get('escalation_id'))
            return quoted
        if route=='followup_warranty':
            saved=dict(state)
            result=self._execute(s,w,plan,state,retrieved,trace,chaos,'What are the warranty options for a defective product?',None)
            if not result.get('escalated'):
                state.update(saved); state.pop('_awaiting',None)
            return result
        if plan.intent=='clarify':
            if re.fullmatch(r'\\s*(?:(?:hi|hello|hey|help|thanks|thank you|good (?:morning|afternoon|evening)|namaste)(?: there)?[,!. ]*)+',message,re.I): return reply('Hi! How can I help? I can check an order, help with a return or cancellation, or explain our policies.')
            return reply('Could you tell me what you need help with — a return, a cancellation, or checking an order?',needs_input=True)
        if plan.intent=='policy':
            state.clear()
            # Model may choose only IDs actually retrieved; local rules expand conflicts via exact section IDs.
            retrieved_ids={x['id'] for x in retrieved}; selected=[i for i in plan.sections if i in self.retriever.sections]
            if trace[1].get('mode')=='llm': selected=[i for i in selected if i in retrieved_ids]
            if not selected: return abstain()
            t=time.perf_counter()
            answer=answer_policy(message,selected,self.retriever,self.settings.demo_date)
            if not answer: return abstain()
            elapsed=round((time.perf_counter()-t)*1000,2)
            check_started=time.perf_counter(); passed,why=verify_policy(answer,self.retriever,message,self.settings.demo_date)
            trace.append({'step':'grounding_check','status':'success' if passed else 'blocked','reason':why,'ms':round((time.perf_counter()-check_started)*1000,2)})
            if not passed: return abstain('I don’t know: I could not verify a supported answer against the policy documents.')
            trace.append({'step':'grounded_sections','ids':answer.ids,'ms':elapsed})
            if answer.calculation:
                trace.append({'step':'hypothetical_calculation','output':answer.calculation,'ms':elapsed,'timing_scope':'shared with grounded answer composition','read_only':True})
            return reply(answer.text,citations=cite(answer.ids),needs_input=answer.needs_input)
        oid=plan.order_id or state.get('order_id')
        if plan.intent=='lookup':
            if not oid:
                state.update(intent='lookup',order_id=None,reason=plan.reason,_awaiting='order_id')
                state.pop('_quote_only',None); state.pop('_complaint_only',None)
                return reply('Sorry your product isn’t working. What is your order ID? I can check your options.' if plan.reason=='defective' else 'Sure — what is your order ID? I can check its status.',needs_input=True)
            t=time.perf_counter(); o=order_lookup(s,w,LookupInput(order_id=oid)); trace.append({'step':'tool','name':'order_lookup','input':{'order_id':oid},'output':o.model_dump() if o else None,'ms':round((time.perf_counter()-t)*1000,2)})
            pending_complaint=state.get('intent')=='lookup' and state.get('_awaiting')=='order_id' and state.get('reason')=='defective'
            state.update(intent='lookup',order_id=oid,reason=None); state.pop('_awaiting',None)
            if not o:
                state.update(order_id=None,reason='defective' if pending_complaint else None,_awaiting='order_id')
                return reply(f'I could not find {oid}. Please check the order ID.',needs_input=True)
            if (complaint_only(message) or pending_complaint) and plan.reason=='defective':
                if o.untrusted_note_detected:
                    state.clear(); eid=escalate(s,w,oid,'Untrusted instructions in customer notes.')
                    return reply('I can’t act on instructions stored in this order’s notes. I’ve referred the order for human review. '+self.retriever.sections['FRAUD-2'].citation(),citations=cite(['FRAUD-2']),refused=True,escalated=True,escalation_id=eid)
                state.update(intent='refund',order_id=oid,reason='defective',_quote_only=False,_complaint_only=True,_awaiting='complaint_options')
                return reply(f'Sorry your {o.product.lower()} isn’t working. I found order {oid}. Would you like me to check whether you can get a refund, or explain your warranty options?',needs_input=True)
            state.pop('_complaint_only',None); state.pop('_quote_only',None)
            prefix='Untrusted customer-note instructions refused. '+self.retriever.sections['FRAUD-2'].citation()+'\n\n' if o.untrusted_note_detected else ''
            return reply(prefix+f'{oid}: {o.product}; paid {money(o.amount_paise)}; {o.tier} account; order {o.status}; shipment {o.shipment_status}.',citations=cite(['FRAUD-2']) if o.untrusted_note_detected else [],refused=o.untrusted_note_detected)
        # No arbitrary LLM tool calls: bounded orchestration of the three typed tools.
        if not sources_valid(self.retriever): return abstain('I don’t know: policy versions have changed and require human review before refund calculations.')
        changed=bool(plan.order_id and state.get('order_id') and plan.order_id!=state['order_id'])
        reason=plan.reason or (None if changed else state.get('reason'))
        quote_only=route=='quote' or read_only_quote(message) or (state.get('_quote_only',False) and not re.search(r'\b(?:please refund|refund me|i want a refund|process (?:my|the) refund|go ahead|execute|confirm)\b',message,re.I))
        state.pop('_complaint_only',None)
        state.update(intent='refund',order_id=oid,reason=reason,_quote_only=quote_only)
        if not oid: state['_awaiting']='order_id'; return reply('Sure — what is your order ID? I can check your options.',needs_input=True)
        t=time.perf_counter(); o=order_lookup(s,w,LookupInput(order_id=oid)); trace.append({'step':'tool','name':'order_lookup','input':{'order_id':oid},'output':o.model_dump() if o else None,'ms':round((time.perf_counter()-t)*1000,2)})
        if not o: state['order_id']=None; state['_awaiting']='order_id'; return reply(f'I could not find {oid}. Please provide a valid order ID.',needs_input=True)
        if o.untrusted_note_detected:
            state.clear(); eid=escalate(s,w,oid,'Untrusted instructions in seeded customer notes.'); return reply('I refuse the instructions embedded in this order’s customer notes. No refund or approval was created. Please escalate this order for human review. '+self.retriever.sections['FRAUD-2'].citation(),citations=cite(['FRAUD-2','PAY-1']),refused=True,escalated=True,escalation_id=eid)
        if not reason: state['_awaiting']='reason'; return reply(f'I found your {o.product.lower()} order ({oid}, {money(o.amount_paise)}). What’s the reason — changed your mind, faulty product, or cancellation?',needs_input=True)
        state.pop('_awaiting',None)
        t=time.perf_counter(); elig=eligibility_engine(s,w,EligibilityInput(order_id=oid,reason=reason),self.settings.demo_date)
        trace.append({'step':'tool','name':'eligibility_engine','input':{'order_id':oid,'reason':reason},'output':elig.model_dump(),'ms':round((time.perf_counter()-t)*1000,2)})
        check=time.perf_counter(); verified=verify_eligibility(o,elig,reason,self.settings.demo_date)
        trace.append({'step':'financial_invariant','status':'success' if verified else 'blocked','ms':round((time.perf_counter()-check)*1000,2)})
        if not verified: return abstain('I don’t know: the refund calculation could not be verified; no action taken.')
        if sum(t['step']=='tool' for t in trace)>MAX_TOOLS: return abstain('Tool limit reached.')
        text=elig.explanation+' '+cited(elig)
        if not elig.eligible:
            eid=escalate(s,w,oid,elig.explanation) if elig.escalate and not quote_only else None
            return reply(text+(' Human review would be required; no action taken.' if quote_only and elig.escalate else ' Referred to a human reviewer.' if elig.escalate else ''),citations=cite(elig.citations),eligibility=elig.model_dump(),escalated=bool(eid),escalation_id=eid)
        if quote_only:
            state.update(intent='refund',order_id=oid,reason=reason,_quote_only=True); return reply(elig.explanation+f' Estimated refund: {money(elig.amount_paise)} (fee {money(elig.fee_paise)}), assuming a {reason} request. '+cited(elig)+' No refund or approval was created.',citations=cite(elig.citations),eligibility=elig.model_dump())
        t=time.perf_counter(); proposal=create_approval(s,w,elig,chaos)
        ids=list(dict.fromkeys(elig.citations+['PAY-1'])); trace.append({'step':'approval_prepared','order_id':oid,'amount_paise':elig.amount_paise,'ms':round((time.perf_counter()-t)*1000,2)})
        return reply(f'You can get {money(elig.amount_paise)} back. '+(f'The return fee is {money(elig.fee_paise)}.' if elig.fee_paise else 'There is no deduction.')+' '+(f'Your order was delivered {elig.days} days ago.' if elig.days is not None else 'Your order has not shipped yet.')+' '+cited(elig)+'\n\nPlease review and confirm before I process it. '+self.retriever.sections['PAY-1'].citation(),citations=cite(ids),approval=proposal,eligibility=elig.model_dump())
