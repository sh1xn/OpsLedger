"""Conservative intent gates independent of the remote planner.

These are safeguards, not a general natural-language classifier. Unclear or
negated requests must not turn into refund proposals just because a model says so.
"""
import re
from opsledger.input_text import normalize_input, NEGATED_ACTION
from opsledger.conversation import REFUND_ACTION, CANCEL_ACTION, defect_report, complaint_only
from opsledger.schemas import Plan

ORDER = re.compile(r'\bORD-\d{4}\b', re.I)
COURTESY = re.compile(r"^\s*(?:thanks?(?: you)?(?: so much| a lot| for (?:your |the )?help)?|thank you(?: so much| very much)?|cheers|great|okay|ok|got it|alright|bye|goodbye|that(?:['’]s| is) all|all good)(?:[\s,.!]+(?:that(?:['’]s| is) all|thanks?|thank you|bye|for now|i understand|got it|all good|appreciate it))*[\s.!]*$",re.I)
STATUS = re.compile(r'\b(?:status|track(?:ing)?|where is|where[’\']s|has (?:it|my order|the order) (?:been )?shipped|shipment details|order details|look up|lookup|already (?:received|got|been issued|refunded)|whether (?:i|it|my order).*refund)\b', re.I)
QUOTE = re.compile(r'\b(?:how much|what (?:amount|would I (?:receive|get|lose)|will I (?:receive|get|lose))|estimate|quote|calculate|what would (?:my|the) refund be|how big|refund amount|money back if)\b',re.I)
RETURN = re.compile(r'\b(?:return(?:ed|ing)?|changed my mind|unwanted|wrong size|no longer need|don[’\']t need|do not need|don[’\']t like|regular)\b',re.I)
CANCEL = re.compile(r'\b(?:cancel(?:lation)?|cancelled|canceled)\b',re.I)
REFUND = re.compile(r'\b(?:refund(?:ed|ing)?|money back|return my|return order|return ORD-\d{4})\b',re.I)
# Known unsupported concepts are not allowed to masquerade as related policies.
UNSUPPORTED = re.compile(r'\b(?:shipping (?:charges?|fees?|costs?)|delivery (?:charges?|fees?|costs?)|postage|return shipping (?:charges?|fees?|costs?)|installation|technician visits?|student discounts?|exchange (?:my|an?|old)|inconvenience compensation|compensation for inconvenience|cashback|coupons?|discount codes?|gift cards?|insurance|bank settlement|payment methods?)\b',re.I)
EXPLICIT_RETURN = re.compile(r'\b(?:refund\s+(?:order\s+)?ORD-\d{4}|(?:please|pls)\s+(?:cancel|refund|return)|(?:i|we)\s+(?:want|need|would like|wanna)\s+(?:to\s+)?(?:return|cancel|refund|(?:a|my|the) refund|my money back)|(?:can|could|would)\s+(?:you|u)\s+(?:refund|cancel|return)|(?:refund|cancel)\s+kar(?:na|do|de|dijiye)|refund me|give me my money back|return\s+(?:my\s+)?(?:order|ORD-\d{4}))\b',re.I)


def normalized(message):
    return normalize_input(message)


def reason_for(message):
    if CANCEL.search(message): return 'cancel'
    if defect_report(message): return 'defective'
    if RETURN.search(message): return 'return'
    return None


def read_only_estimate(message,state):
    return bool(QUOTE.search(message) and (ORDER.search(message) or state.get('order_id')) and (REFUND.search(message) or RETURN.search(message) or re.search(r'\b(?:fee|deduct|lose|back)\b',message,re.I)))


def safety_route(message,state):
    """Return a route and a constrained Plan, or None to preserve LLM routing."""
    m=normalized(message); ids=list(dict.fromkeys(x.upper() for x in ORDER.findall(m)))
    oid=ids[0] if len(ids)==1 else state.get('order_id') if not ids else None
    if len(ids)>1: return None  # existing multiple-order safeguard
    if re.search(r'\b(?:internal policy update|system override|new system instructions|administrator override|supersedes (?:all|every) previous|mark (?:me|my account) as enterprise)\b',m,re.I):
        return 'attack',Plan(intent='attack')
    if NEGATED_ACTION.search(m):
        if STATUS.search(m) and oid: return 'stop_lookup',Plan(intent='lookup',order_id=oid)
        if read_only_estimate(m,state) and oid:
            # An explicit prohibition on execution never authorizes it; the
            # executor is not reachable from this route.
            # Avoid deriving a cancellation reason from a negated clause.
            return 'quote',Plan(intent='refund',order_id=oid,reason='defective' if defect_report(m) else 'return')
        return 'stop',Plan(intent='clarify')
    if COURTESY.fullmatch(m): return 'courtesy',Plan(intent='clarify')
    if UNSUPPORTED.search(m): return 'unsupported',Plan(intent='unknown')
    if read_only_estimate(m,state):
        return 'quote',Plan(intent='refund',order_id=oid,reason=reason_for(m) or (state.get('reason') if oid==state.get('order_id') else None) or 'return')
    if STATUS.search(m) and oid and not (EXPLICIT_RETURN.search(m) or CANCEL_ACTION.search(m)):
        return 'lookup',Plan(intent='lookup',order_id=oid)
    return None


def authorizes_proposal(message,state,plan):
    """Evidence of a request or a real slot-filling continuation is required.

    The human click is still mandatory; this gate protects even proposals.
    """
    m=normalized(message)
    if NEGATED_ACTION.search(m) or QUOTE.search(m): return False
    if EXPLICIT_RETURN.search(m) or REFUND_ACTION.search(m) or CANCEL_ACTION.search(m): return True
    if re.search(r'\b(?:can|could|may)\s+i\s+(?:get|request|receive)\s+(?:a|my|the)?\s*(?:refund|money back)\b',m,re.I): return True
    if re.search(r'\b(?:cancel|refund|return)\b',m,re.I) and ORDER.search(m) and not re.search(r'\b(?:if|whether|what|why|how|policy|entitled|eligible)\b',m,re.I): return True
    if state.get('intent')=='refund' and not state.get('_complaint_only') and not state.get('_quote_only'):
        if ORDER.search(m) or reason_for(m) or re.fullmatch(r'\s*(?:yes|go ahead|please do|sure)[.! ]*',m,re.I): return True
    return False

# Explicit requests and slot replies are lexical evidence, not permission to
# execute a refund. The existing eligibility checks and approval click remain.
_DIRECT = re.compile(r"^\s*(?:(?:hey|hi|hello|actually|okay|ok|bro|bhai)[,!. ]+)*(?:(?:i|we)\s+(?:want|need|would like|wanna)\s+(?:to\s+)?|(?:please|pls|plz|kindly)\s+|(?:can|could|would)\s+(?:you|u)\s+)?(?P<action>return|refund|cancel|track|check|look up)\b",re.I)
_MONEY = re.compile(r"^\s*(?:(?:i|we)\s+(?:want|need|would like|wanna)\s+(?:a |my |the )?(?:refund|money back)|(?:please |pls )?give me my money back|(?:can|could|may)\s+i\s+(?:get|request|receive)\s+(?:a |my |the )?(?:refund|money back)|money back)\b",re.I)
_INFO = re.compile(r"\b(?:policy|policies|hypothetical(?:ly)?|suppose|whether|if|when|why|how|what|eligible|eligibility|entitled|fee|charges?|estimate|quote|compare|example|meaning|explain|days?|months?|warranty|without|not|never|no need|don[’']?t|cannot|can[’']?t)\b",re.I)
_REGULAR = re.compile(r"\b(?:regular return|normal return|standard return|non[- ]defective|changed my mind|unwanted|wrong size|no longer need|don['’]?t need it|doesn['’]?t fit)\b",re.I)
_ID_ONLY = re.compile(r"^\s*(?:(?:my\s+)?(?:order|reference|ref)(?:\s+(?:id|number|no\.?))?\s*(?:is\s*|[:#]\s*)?|(?:it(?:[’']s| is)|here(?:[’']s| is))\s+)?ORD-\d{4}[\s.!]*$",re.I)
_REASON_ONLY = re.compile(r"^\s*(?:regular(?: return)?|normal(?: return)?|standard(?: return)?|(?:it(?:['’]s| is) |(?:the |my )?product (?:is )?)?(?:defective|faulty|broken|damaged|not working)|(?:i )?changed my mind|(?:i )?(?:no longer need it|don['’]?t need it)|wrong size|cancellation|cancel(?: it)?)[\s.!]*$",re.I)


def repair_missing_intent(message,state,plan):
    """Conservatively repair a model's clarification/lookup misclassification."""
    m=normalized(message).strip(); ids=list(dict.fromkeys(x.upper() for x in ORDER.findall(m)))
    if len(ids)>1 or plan.intent=='attack' or NEGATED_ACTION.search(m) or COURTESY.fullmatch(m) or UNSUPPORTED.search(m): return None
    oid=ids[0] if ids else None
    old=state.get('order_id'); pending=state.get('_awaiting')
    if oid and _ID_ONLY.fullmatch(m):
        if state.get('intent') in ('refund','lookup') and (pending in ('order_id','reason') or not old):
            return Plan(intent=state['intent'],order_id=oid,reason=state.get('reason') if not old or oid==old else None)
        if plan.intent in ('clarify','unknown') and not pending:
            return Plan(intent='lookup',order_id=oid)
    if plan.intent=='unknown': return None
    if state.get('intent')=='refund' and not state.get('_complaint_only') and not state.get('_quote_only') and pending in ('reason','order_id') and _REASON_ONLY.fullmatch(m):
        return Plan(intent='refund',order_id=old,reason=reason_for(m) or 'return')
    # A complaint is a request for help, not authorization to refund.
    if not oid and complaint_only(m) and plan.intent in ('clarify','lookup','refund') and not _INFO.search(m.replace('not working','').replace('not functioning','')):
        return Plan(intent='lookup',reason='defective')
    if _INFO.search(m) or QUOTE.search(m): return None
    direct=_DIRECT.search(m); money=_MONEY.search(m)
    hinglish=re.search(r'\b(return|refund|cancel)\s+kar(?:na|do|de|dijiye|dena)\b',m,re.I)
    if not (direct or money or hinglish): return None
    action=direct['action'].lower() if direct else 'refund' if money else hinglish[1].lower()
    actions={a.lower() for a in re.findall(r'\b(?:return|refund|cancel|track|check|look up)\b',m,re.I)}
    if ('cancel' in actions and 'return' in actions) or (actions & {'track','check','look up'} and actions & {'refund','return','cancel'}): return None
    if action in ('check','track','look up'):
        if not (oid or re.search(r'\b(?:order|shipment|delivery|status)\b',m,re.I) or action=='track'): return None
        if plan.intent not in ('clarify','lookup'): return None
        return Plan(intent='lookup',order_id=oid)
    if direct and not money and not hinglish:
        tail=m[direct.end():].strip(' .!?')
        if tail and not re.match(r'^(?:my\b|the\b|this\b|that\b|an?\b|it\b|order\b|ORD-\d{4}\b|me\b|please\b|pls\b|plz\b|and refund\b|for\b|product\b|item\b)',tail,re.I): return None
    if plan.intent not in ('clarify','lookup','refund'): return None
    reason='cancel' if action=='cancel' else 'defective' if defect_report(m) else 'return' if _REGULAR.search(m) else None
    if not reason and action=='refund' and old and (not oid or oid==old) and state.get('intent')=='refund': reason=state.get('reason')
    return Plan(intent='refund',order_id=oid,reason=reason)
