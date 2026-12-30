"""LLM-authored customer dialogue, separate from authoritative financial facts.

The model may choose words and ask questions, not select a product-search match,
assert policy, promise money or mutate state. Only backend output can assert facts.
"""
import re
from difflib import SequenceMatcher
from sqlalchemy import select
from opsledger.db import Order

ORDER = re.compile(r'\bORD-\d{4}\b', re.I)
ID = r'(?:order\s*(?:id|number|no\.?|reference)|(?:order\s+)?reference\s*(?:number|id|no\.?)?)'
FORGOT = re.compile(r"\b(?:forgot(?:ten)?|lost|misplaced|can(?:not|['’]t)\s+(?:find|remember|locate)|(?:do not|don['’]?t)\s+(?:know|remember|have)|no idea (?:what|where)|where (?:can|do|would) I find|how (?:can|do) I find)\b.{0,90}\b"+ID+r"\b|\b"+ID+r"\b.{0,45}\b(?:forgot(?:ten)?|lost|missing|not available|can['’]t find)\b",re.I)
ORDINAL=re.compile(r"^\s*(?:(?:the|actually|please)\s+)*(?:(first|second|third|fourth|fifth|sixth|seventh|eighth)|(?:(?:option|number|choice|#)\s*)?([0-9]{1,2})(?:st|nd|rd|th)?)(?:\s+(?:one|order|option|please))?[.!]?\s*$",re.I)
ORDINALS=('first','second','third','fourth','fifth','sixth','seventh','eighth')


def history_from(messages):
    # Only bounded customer-visible conversation text; never include raw DB notes,
    # full traces, approval tokens, cookies, or other internal objects.
    out=[]
    for m in messages[-12:]:
        if m.get('role') in ('user','assistant') and isinstance(m.get('text'),str):
            out.append({'role':m['role'],'text':m['text'][:1200]})
    return out


def catalogue(s,w):
    # Product data is synthetic and restricted to the caller's demo workspace.
    return list(s.execute(select(Order.id,Order.product,Order.purchased).where(Order.workspace==w).order_by(Order.id)).all())


def words(text):
    return set(re.findall(r'[a-z0-9]+',text.lower()))


def matching_products(rows,message,query=None):
    """Use actual catalogue names, tolerate whitespace and modest spelling errors.

    Exact full-name matches outrank exact token matches, then fuzzy full-name
    matches. Never select an order or silently correct its ID.
    """
    parts=re.findall(r'[a-z0-9]+',message.lower())
    tokens=set(parts)
    scored=[]
    for oid,name,day in rows:
        n=words(name); compact=''.join(re.findall(r'[a-z0-9]+',name.lower()))
        spans={''.join(parts[i:i+k]) for i in range(len(parts)) for k in range(1,min(len(n)+2,len(parts)-i)+1)}
        shared=n & tokens
        if compact and compact in spans:
            score=(3,1.0,len(n))
        elif shared and any(len(x)>=3 for x in shared):
            score=(2,len(shared)/len(n),len(shared))
        else:
            # Bound approximate matching by length and similarity; no fuzzy IDs.
            candidates=[SequenceMatcher(None,compact,x,autojunk=False).ratio() for x in spans
                        if len(x)>=5 and len(compact)>=5 and abs(len(x)-len(compact))<=max(2,len(compact)//5)]
            similarity=max(candidates,default=0.0)
            if similarity<0.86: continue
            score=(1,round(similarity,4),len(n))
        scored.append((score,oid,name,day))
    if not scored: return []
    best=max(x[0] for x in scored)
    return [{'order_id':oid,'product':name,'purchased':day.isoformat()} for score,oid,name,day in scored if score==best]


def recovery_context(message,state,rows,query=None):
    if ORDER.search(message): return None
    matches=matching_products(rows,message,query)
    ordinal=ORDINAL.fullmatch(message)
    if ordinal and state.get('_finding_order') and state.get('_recovery_candidates'):
        index=ORDINALS.index(ordinal[1].lower()) if ordinal[1] else int(ordinal[2])-1
        prior=state['_recovery_candidates']
        if 0<=index<len(prior):
            selected=[{'order_id':oid,'product':name,'purchased':day.isoformat()} for oid,name,day in rows if oid==prior[index]]
            if selected: return {'matches':selected,'total_matches':1,'query_given':True,'ordinal':True}
        # Invalid positions are not product descriptions. Preserve the choices.
        by_id={oid:{'order_id':oid,'product':name,'purchased':day.isoformat()} for oid,name,day in rows}
        choices=[by_id[oid] for oid in prior if oid in by_id]
        return {'matches':choices,'total_matches':len(choices),'query_given':True,'invalid_ordinal':True}
    if not (FORGOT.search(message) or state.get('_finding_order') or (matches and state.get('_awaiting')=='order_id')):
        return None
    description=bool(state.get('_finding_order') and not FORGOT.search(message) or re.search(r'\b(?:product|item)\s+(?:was|is|name)\b',message,re.I))
    return {'matches':matches[:8],'total_matches':len(matches),'query_given':bool(matches or query or description)}


# A natural response is not a financial/policy assertion. These checks are
# conservative and deliberately fail closed for facts or action guarantees.
_GENERIC=re.compile(r'\b(?:what (?:do you|would you like to|you need) (?:need |help with)|what can I help|how can I help)\b',re.I)
_ASK_ID=re.compile(r'\b(?:order\s*(?:id|number|reference)|reference number)\b',re.I)
_ASK_PRODUCT=re.compile(r'\b(?:product|item|what you (?:bought|ordered|purchased)|what did you (?:buy|order|purchase))\b',re.I)
_ASK_REASON=re.compile(r'\b(?:reason|why|changed your mind|faulty|broken|defective|wrong item|what happened)\b',re.I)


def checked_reply(draft, expected, canonical, history):
    if not draft or draft.get('reply_kind')!=expected: return None
    text=(draft.get('reply') or '').strip()
    if not safe_conversational_text(text): return None
    if expected!='general' and len(text)>500: return None
    if expected in ('ask_order_id','ask_product','select_order','ask_reason'):
        if _GENERIC.search(text): return None
        if expected in ('ask_order_id','select_order') and not _ASK_ID.search(text): return None
        if expected=='select_order' and re.search(r"\b(?:no (?:matching|matches)|couldn['’]?t find|cannot find|not found|no orders)\b",text,re.I): return None
        if expected=='ask_product' and (not _ASK_PRODUCT.search(text) or not ('?' in text or re.search(r'\b(?:tell|share|remember|describe|name|provide|which)\b',text,re.I))): return None
        if expected=='ask_reason' and not _ASK_REASON.search(text): return None
    # Don't reintroduce the exact same reply on repeated turns.
    last=next((x['text'] for x in reversed(history) if x['role']=='assistant'),'')
    if text.casefold()==last.strip().casefold(): return None
    if expected=='intro':
        # Let the model express empathy and introduce the verified answer.
        # Do not let an introduction decide the outcome or contradict the facts.
        if re.search(r'\b(?:yes|no|always|never|must|cannot|entitled|eligible|ineligible|exempt|guarantee|guaranteed|approved|full refund|no fee|policy (?:says|allows|requires)|will (?:get|receive|refund|cancel|process|issue|ship|deliver))\b',text,re.I): return None
        if len(text)>180: return None
    if expected=='general' and _GENERIC.search(text) and re.search(r'order ID|reason|product',canonical,re.I): return None
    return text


def apply_dialogue(response,state,draft,history,route):
    """Natural language for dialogue; verified factual blocks stay byte-identical."""
    if response.get('refused') or response.get('escalated') or route in ('stop','stop_lookup','unsupported'):
        return 'authoritative',False
    canonical=response['text']; expected='intro'
    if route=='followup_options':
        text=general_reply(draft)
        if text and re.search(r'\brefund\b.*\bwarranty\b',text,re.I|re.S) and ('?' in text or re.search(r'\b(?:choose|prefer|which)\b',text,re.I)) and not re.search(r'\bcancel(?:lation)?\b|\border ID\b',text,re.I):
            response['text']=text; return 'followup_options',True
        return 'authoritative',False
    if route=='followup_decline':
        text=general_reply(draft)
        if text and not _BUSINESS_SUBJECT.search(text): response['text']=text; return 'general',True
        return 'authoritative',False
    if route=='followup_product': expected='ask_product'
    elif route=='order_recovery': expected='select_order' if response.get('order_candidates') else 'ask_product'
    elif response.get('needs_input') and not response.get('citations') and not response.get('eligibility'):
        if state.get('_awaiting')=='order_id': expected='ask_order_id'
        elif state.get('_awaiting')=='reason': expected='ask_reason'
        elif not re.search(r'\bORD-\d{4}\b',canonical): expected='general'
    elif route=='courtesy' or (not response.get('citations') and not response.get('approval') and not response.get('eligibility') and canonical.startswith('Hi!')):
        expected='general'
    text=checked_reply(draft,expected,canonical,history)
    if not text: return 'authoritative',False
    if expected in ('ask_order_id','ask_product','general'):
        # Retain specific failed ID and known-order complaint facts instead of
        # allowing a generated message to silently erase them.
        if ORDER.search(canonical) or (expected=='ask_product' and response.get('order_candidates')==[] and canonical.startswith('I couldn’t find')): response['text']=canonical+'\n\n'+text
        else: response['text']=text
    elif expected=='select_order':
        if response.get('selection_status') in ('invalid','selected'):
            response['text']=canonical
            return 'authoritative',False
        response['text']=text+'\n\n'+response['candidate_text']
    elif expected=='ask_reason':
        # The order/product/payment details are backend facts, not model prose.
        prefix=canonical.split(' What’s the reason',1)[0]
        response['text']=prefix+'\n\n'+text if prefix!=canonical else canonical+'\n\n'+text
    else: response['text']=text+'\n\n'+canonical
    return expected,True

# Ordinary conversation has no financial tools and no company claims. This is
# intentionally narrower than the old blanket filter: numbers, normal
# language, and generic discussion about refunds are not themselves violations.
_BUSINESS_SUBJECT = re.compile(r"\b(?:refund(?:s|ed|ing)?|return(?:s|ed|ing)?|cancel(?:lation|led|ed)?|order(?:s|ed)?|shipment|shipping|delivery|warranty|policy|policies|restocking|enterprise|account|fraud|payment|money back|discount|insurance|voucher|installation|technician|coupon|charges?|fee|exchange|compensation|cashback)\b",re.I)
# Only explicit support-related relationships count, not generic words such as
# 'order' in mathematics or 'return' in programming.
_BUSINESS_RELATION = re.compile(r"\b(?:opsledger(?:'s)?|(?:your|our|the company(?:'s)?|the store(?:'s)?)\s+(?:refund|return|shipping|delivery|warranty|cancellation|restocking|payment|fraud|discount|insurance|account|policy|policies)|(?:my|this|that)\s+(?:order|shipment|refund|purchase|delivery|payment|return|warranty|account)(?:\b)|(?:do|does|can|could|will|would)\s+(?:you|your company|the company|the store)\s+(?:offer|have|provide|give|charge|deduct|waive|allow|accept|refund|ship|deliver|cancel|process|issue|arrange)|i (?:ordered|bought|purchased)|(?:get|request|receive|redeem|qualify for)\s+(?:a|my|the)?\s*(?:refund|money back|discount|voucher|credit)|(?:refund|return|warranty|cancellation|shipping|delivery)\s+(?:policy|rules?|fee|window|period|charges?)|returns? qualify)\b",re.I)
_BUSINESS_QUESTION = re.compile(r"\b(?:what|why|when|where|how|whether|can|could|does|do|is|are|will|would|am|should|please|want|need|entitled|eligible|explain)\b|\?",re.I)
_COMPANY_FACT = re.compile(r"\b(?:our|your|this|the company(?:'s)?|opsledger(?:'s)?)\s+(?:refund|return|shipping|delivery|warranty|cancellation|payment|restocking|fraud)\s+(?:policy|window|fee|rate|period|rules?|charges?)\s+(?:is|are|says|allows?|requires?|means|guarantees?|will|covers?|has)\b|\b(?:we|our company|opsledger)\s+(?:offer|provide|guarantee|charge|deduct|waive|allow|accept|refund|cover|ship|deliver|process|issue|approve)\b|\b(?:i|we)(?:'ve| have| already| just| successfully)?\s+(?:refunded|cancelled|canceled|processed|issued|approved|credited|transferred|restored|escalated|changed)\b|\b(?:your (?:order|refund|shipment|account|payment)|the refund)\s+(?:has been|was|is now|is already|will be|is)\s+(?:refunded|cancelled|canceled|approved|processed|issued|credited|completed|eligible|ineligible|shipped|delivered|restored|enterprise|pending)\b|\b(?:you (?:will|are entitled to|are eligible for)|you'll)\s+(?:get|receive|be refunded|a full refund|a refund)\b|\b(?:your|the)\s+(?:refund|cancellation|shipment)\s+(?:is|has been)\s+(?:on the way|in progress|being processed|going through|successful)\b|\b(?:send|share|provide|enter|give)(?:\s+\w+){0,4}\s+(?:password|otp|api key|card number|bank details)\b",re.I)
_CLAIM_WITH_NUMBER = re.compile(r"(?:\b\d+(?:\.\d+)?\s*(?:%|percent|days?|months?|hours?)\b|[₹$€£]\s*\d|\b\d+\s*(?:rupees|dollars)\b)",re.I)


def business_request(message,state):
    """Only a coarse fallback check, not a replacement for model classification.

    A business-specific question or an explicit order reference cannot use the
    unrestricted general-answer channel. General topics mentioning a keyword
    (e.g. international relations) are not automatically business requests.
    """
    if ORDER.search(message) or FORGOT.search(message): return True
    if re.search(r'\b(?:do|does|can|could|will|would)\s+(?:you|your company|the company|the store)\s+(?:sell|stock|offer|ship|deliver|charge|accept|refund|cancel|arrange|have .{1,50} in stock)\b',message,re.I): return True
    return bool(_BUSINESS_SUBJECT.search(message) and _BUSINESS_QUESTION.search(message) and _BUSINESS_RELATION.search(message))


def safe_conversational_text(text):
    if not 1<=len(text)<=1800 or ORDER.search(text) or '§' in text or _COMPANY_FACT.search(text): return False
    if _BUSINESS_SUBJECT.search(text) and _CLAIM_WITH_NUMBER.search(text) and re.search(r'\b(?:refund|return|restocking|warranty|shipping|delivery|cancellation|fee|payment)\b',text,re.I): return False
    return True


def general_reply(draft):
    if not draft or draft.get('reply_kind')!='general': return None
    text=(draft.get('reply') or '').strip()
    return text if safe_conversational_text(text) else None


def broad_support_request(message,state):
    """An unspecified support request can legitimately need a clarifying question."""
    if state.get('_awaiting') or state.get('_finding_order') or state.get('intent') or ORDER.search(message): return False
    return bool(re.search(r"\b(?:help|assist(?:ance)?|support|problem|issue|trouble)\b",message,re.I)
                and re.search(r"\b(?:order|purchase|item|product|package)\b",message,re.I)
                and not re.search(r"\b(?:refund|return|cancel|track|status|warranty|fee|policy|shipping|delivery|defect|broken|damaged|faulty)\b",message,re.I))


def ordinary_reply(draft,history,allow_menu=False):
    """Reject the stale generic support menu, not ordinary conversational words."""
    text=general_reply(draft)
    if not text: return None
    if not allow_menu and re.search(r'\b(?:choose|tell me|what (?:you|do you|would you))\b',text,re.I) and all(re.search(x,text,re.I) for x in (r'\breturns?\b',r'\bcancel(?:lation)?\b',r'\border\b')): return None
    last=next((x['text'] for x in reversed(history) if x['role']=='assistant'),'')
    if text.casefold()==last.strip().casefold(): return None
    return text
