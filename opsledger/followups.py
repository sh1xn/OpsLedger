"""Resolve answers to pending support questions without authorizing transactions."""
import re
from opsledger.schemas import Plan

_ACK = re.compile(r"^(?:yes|yeah|yep|yup|sure|ok(?:ay)?|alright|of course|certainly|please|go ahead|please do|do it|sounds good|that sounds good|haan|han|ji|bilkul)(?:[\s,.!]+(?:please|thanks|thank you|go ahead|do it))*[\s.!]*$", re.I)
_UNSURE = re.compile(r"^(?:not sure|i(?:['’]m| am) not sure|i don['’]?t know|no idea|which one|what do you recommend|what should i do|either|anything|whatever(?: works)?|both(?: please)?|all(?: of them)?)[\s.!?]*$", re.I)
_DECLINE = re.compile(r"^(?:no|nope|nah|no thanks|no thank you|not now|not yet|never mind|nevermind|leave it|forget it|maybe later)[\s.!]*$", re.I)
_REFUND = re.compile(r"\b(?:refund|money back|reimbursement)\b", re.I)
_WARRANTY = re.compile(r"\b(?:warranty|repair)\b", re.I)
_CHOICE = re.compile(r"^(?:(?:yes|yeah|sure|ok(?:ay)?|please|actually)\s*[, ]+)*(?:(?:the\s+)?(?:first|second|1st|2nd)(?:\s+(?:one|option))?|(?:option|number|choice)\s*[12]|[12])[\s.!]*$", re.I)
_CHECK = re.compile(r"^(?:(?:yes|yeah|sure|ok(?:ay)?|please|actually)\s*[, ]+)*(?:(?:i(?:['’]d| would) like to|can you|could you|please)\s+)?(?:check|see|find out|tell me|explain|show me|look into)\b",re.I)
_BARE = re.compile(r"^(?:(?:yes|yeah|sure|ok(?:ay)?|please|actually)[, ]+)*(?:(?:the|my)\s+)?(?:refund|money back|reimbursement|warranty|repair)(?:\s+(?:option|options|eligibility|please|first|instead))*[\s.!?]*$",re.I)
_ORDER = re.compile(r'\bORD-\d{4}\b',re.I)

def pending_followup(message,state):
    m=message.strip(); waiting=state.get('_awaiting'); oid=state.get('order_id')
    if _ORDER.search(m): return None
    if waiting=='complaint_options' and oid and state.get('_complaint_only'):
        warranty=('followup_warranty',Plan(intent='policy',sections=['WAR-2','WAR-1','REF-1']))
        quote=('quote',Plan(intent='refund',order_id=oid,reason='defective'))
        if _DECLINE.fullmatch(m): return 'followup_decline',Plan(intent='clarify')
        if re.fullmatch(r'\s*(?:both(?: please)?|all of them|both options)[.! ]*',m,re.I): return 'followup_both',quote[1]
        if _ACK.fullmatch(m) or _UNSURE.fullmatch(m): return 'followup_options',Plan(intent='clarify')
        if _CHOICE.fullmatch(m): return warranty if re.search(r'\b(?:second|2nd|2)\b',m,re.I) else quote
        if _BARE.fullmatch(m) or _CHECK.match(m):
            r,w=bool(_REFUND.search(m)),bool(_WARRANTY.search(m))
            if r and w: return 'followup_both',quote[1]
            if w: return warranty
            if r: return quote
    if waiting in ('order_id','reason'):
        if _DECLINE.fullmatch(m): return 'followup_decline',Plan(intent='clarify')
        if _ACK.fullmatch(m) or _UNSURE.fullmatch(m):
            if state.get('_finding_order'): return 'followup_product',Plan(intent='clarify')
            return ('followup_id' if waiting=='order_id' else 'followup_reason'),Plan(intent='clarify')
    return None
