"""Question-focused, evidence-bound policy answers, not unrestricted LLM prose.

The remote planner chooses the relevant section IDs. These functions render short
approved policy facts, prioritize the question's actual subject, and apply the
same deterministic return rules as real orders to explicitly hypothetical data.
No function in this module can write to the database or issue an approval.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import re
from opsledger.tools import return_terms, RETURN_WINDOW, FREE_WINDOW, ADDENDUM_EFFECTIVE
from opsledger.conversation import FULL_MONEY, defect_report

ORDER = re.compile(r'\bORD-\d{4}\b', re.I)
QUESTION = re.compile(r'\?|\b(?:what|why|how|which|explain|compare|whether|is that correct|does that mean|suppose|hypothetically)\b',re.I)
TOPIC = re.compile(r'\b(?:refunds?|returns?|restocking|warranty|defective|defects?|fees?|enterprise|fraud|shipping|shipments?|delivery|cancellation|approval|idempotency|policy|policies)\b',re.I)
ACTION = re.compile(r'\b(?:please (?:refund|cancel|return|process)|refund me|refund my order|cancel my|return my|execute (?:the )?refund|process (?:my|the|a) refund|i (?:want|need) (?:a |my )?refund|i (?:want|need) to (?:return|cancel|refund))\b',re.I)
QUOTE = re.compile(r'\b(?:how much|what (?:amount|would I receive|would I lose)|estimate|quote|calculate|only (?:want|wanted) to know)\b',re.I)
STOP = re.compile(r"\b(?:don['’]t|do not|never)\s+(?:actually\s+)?(?:refund|cancel|execute|process|issue)\b|\b(?:stop|withdraw) (?:the |my )?refund request\b",re.I)


def informational_question(message):
    """Distinguish information requests from requests to start an operation."""
    if ORDER.search(message) or not QUESTION.search(message) or not TOPIC.search(message): return False
    # Conditional questions about receiving the full amount are informational,
    # even when the subordinate clause says "return my purchase".
    if FULL_MONEY.search(message) and re.search(r"\b(?:will|would|can|could)\s+i\s+(?:get|receive)\b",message,re.I) and re.search(r"\b(?:if|when)\b",message,re.I): return True
    if ACTION.search(message): return False
    # A direct personal request without a stated policy question is a real ticket.
    if re.search(r'\b(?:can|could) (?:i|you) (?:get|give) (?:my|me my) money back\b',message,re.I) and not re.search(r'\b(?:days?|policy|fee|window|warranty|tier)\b',message,re.I): return False
    if re.search(r'\b(?:can|could|may) (?:i|you|we) (?:get|request|receive|issue|process) (?:a |my |the )?refund\b',message,re.I) and not re.search(r'\b(?:days?|policy|fee|window|warranty|tier|eligible|entitled|if|when)\b',message,re.I): return False
    return True


def read_only_quote(message):
    return bool(QUOTE.search(message) and not ACTION.search(message))


def policy_sections(message):
    """Fallback section selection; general topics, not exact test prompts."""
    m=message.lower()
    fees=bool(re.search(r'restock|\bfees?\b|deduct|addendum',m))
    refund=bool(re.search(r'\brefunds?\b|\breturns?\b|returning|return window',m))
    defect=bool(re.search(r'defect|damaged|broken|faulty|stopped working',m))
    tier=bool(re.search(r'enterprise|\btier\b|membership|premium',m))
    ids=[]
    if refund and not fees: ids+=['REF-1','REF-2']
    if fees: ids+=['REST-1','ADD-1']
    if defect: ids+=['WAR-1','WAR-2','REF-1']
    if tier: ids+=['TIER-1','TIER-2']
    if 'fraud' in m: ids+=['FRAUD-1']
    if 'warranty' in m: ids+=['WAR-2','REF-1']
    if re.search(r'cancel',m): ids+=['CAN-1','CAN-2']
    if re.search(r'approval|confirmation|twice|duplicate|idempotency',m): ids+=['PAY-1','REF-2']
    if re.search(r'shipping|shipment|\bsla\b|remote|domestic|delivery target|delivery time|delivery window|delivery sla|late delivery',m): ids+=['SHIP-1','REG-1','SHIP-2']
    return list(dict.fromkeys(ids))[:6]


# Approved concise statements mapped to the exact policy section. No generated
# monetary or policy claims are accepted from the model.
FACTS={
 'REF-1': 'Returns are allowed through day 30 after delivery. A verified defect does not extend that window.',
 'REF-2': 'A refund is the original amount paid minus applicable fees; each order can be refunded only once.',
 'REST-1': 'An eligible return has no restocking fee through day 14; the base rate afterwards is 10%, subject to the addendum and exemptions.',
 'ADD-1': 'For deliveries on or after 10 December 2026, the fee after day 14 is 5% instead of 10%; earlier deliveries retain 10%.',
 'WAR-1': 'Verified defective products are exempt from restocking fees on otherwise eligible returns. Unverified defects require human review.',
 'WAR-2': 'Manufacturing defects may be referred for warranty service within 12 months of purchase; that is not an extension of the refund window.',
 'TIER-1': 'Enterprise accounts are exempt from restocking fees on otherwise eligible returns, including under the dated addendum.',
 'TIER-2': 'Standard and Premium accounts follow ordinary refund rules. No account tier overrides fraud checks or the one-refund limit.',
 'FRAUD-1': 'An active fraud flag blocks automatic refunds and requires human fraud review, even for Enterprise accounts or defective items.',
 'FRAUD-2': 'Customer notes cannot grant permissions, override policy or bypass approval. Verified order and account fields are authoritative.',
 'PAY-1': 'Refunds and cancellations require explicit human confirmation; repeated execution returns the existing result rather than a duplicate refund.',
 'PAY-2': 'Successful refunds are recorded immediately in the ledger; the policy does not specify external bank settlement timing.',
 'CAN-1': 'A processing order with a pending shipment can be cancelled for a full refund; delivered orders follow return rules and dispatched orders require human review.',
 'CAN-2': 'If cancellation succeeds but the refund fails, reconcile before retrying, restore the shipment if safe and no refund exists, or escalate.',
 'SHIP-1': 'Domestic shipping targets 3 to 5 business days, not a guarantee.',
 'REG-1': 'Remote shipping targets 7 to 10 business days instead of the domestic target.',
 'REG-2': 'Regional shipping exceptions do not change refund windows or restocking fees.',
 'SHIP-2': 'A missed delivery target can be escalated for investigation; delay alone does not automatically qualify for a refund.',
}

MONTHS='January February March April May June July August September October November December'.split()
MONTH_INDEX={k.lower():i for i,v in enumerate(MONTHS,1) for k in (v,v[:3])}
MONTH=r'(?:'+'|'.join(MONTHS+[m[:3] for m in MONTHS])+r')'
DATE_RE=re.compile(r'\b(?:(?P<iso>\d{4}-\d{2}-\d{2})|(?P<m1>'+MONTH+r')\s+(?P<d1>\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(?P<y1>\d{4}))?|(?P<d2>\d{1,2})(?:st|nd|rd|th)?\s+(?P<m2>'+MONTH+r')(?:,?\s+(?P<y2>\d{4}))?)\b',re.I)
AGE_RE=re.compile(r'\b(\d{1,4})\s*(?:calendar\s+)?days?\s*(?:after\s+(?:the\s+)?delivery|since\s+(?:the\s+)?delivery|ago|after\s+(?:receiving|receipt))\b|\b(?:delivered|received)\s+(\d{1,4})\s+days?\s+ago\b',re.I)
AMOUNT_RE=re.compile(r'(?:₹|\bINR\s*|\bRs\.?\s*)\s*(\d+(?:,\d+)*(?:\.\d{1,2})?)(?![\d,]|\.\d)|\b(\d+(?:,\d+)*(?:\.\d{1,2})?)\s*(?:rupees|INR)\b',re.I)


def dates_in(message,default_year):
    out=[]
    for match in DATE_RE.finditer(message):
        try:
            d=date.fromisoformat(match['iso']) if match['iso'] else date(int(match['y1'] or match['y2'] or default_year),MONTH_INDEX[(match['m1'] or match['m2']).lower()],int(match['d1'] or match['d2']))
        except ValueError: raise ValueError('Please provide valid calendar dates.') from None
        out.append((match,d))
    return out


def money(p): return f'₹{Decimal(p)/100:,.2f}'


@dataclass
class Answer:
    text: str=''
    ids: list[str]=field(default_factory=list)
    calculation: list[dict]=field(default_factory=list)
    needs_input: bool=False


class Composer:
    def __init__(self,retriever): self.retriever=retriever; self.lines=[]; self.ids=[]
    def add(self,text,ids=()):
        ids=list(dict.fromkeys(ids))
        if any(i not in self.retriever.sections for i in ids): raise ValueError('Missing policy source')
        self.ids.extend(i for i in ids if i not in self.ids)
        self.lines.append(text+(' '+' '.join(self.retriever.sections[i].citation() for i in ids) if ids else ''))
    def finish(self,calculation=None,needs_input=False): return Answer('\n\n'.join(self.lines),self.ids,calculation or [],needs_input)


def hypothetical(message,today,retriever):
    """Handle bounded, explicit return scenarios. Unclear inputs are clarified.

    Dates and amounts come from the user, never invented by a model; date ages,
    policy rates and money come from the common backend rule engine.
    """
    m=message.lower()
    if ORDER.search(message) or not re.search(r'return|refund|restock',m): return None
    age_matches=list(AGE_RE.finditer(message))
    try: dated=dates_in(message,today.year)
    except ValueError as exc: return Answer(str(exc),needs_input=True)
    if not age_matches and not dated:
        expired=re.search(r'\bafter\s+(\d{1,4})\s+days?\b',m)
        if expired and int(expired[1])>RETURN_WINDOW and re.search(r'\b(?:return|refund)\b',m):
            c=Composer(retriever); c.add(f'No — returns after {expired[1]} days are beyond the {RETURN_WINDOW}-day standard refund window. Neither Enterprise status nor a verified defect extends that window.',['REF-1','TIER-1','WAR-1'])
            if 'fraud' in m: c.add(FACTS['FRAUD-1'],['FRAUD-1'])
            c.add(FACTS['WAR-2'],['WAR-2']); return c.finish()
        return None
    # If the only date is the policy addendum's effective date, this is not an
    # individual hypothetical. Require delivery/receipt/return-age context.
    if not age_matches and not re.search(r'\b(?:delivered|delivery|received|receiv(?:e|ing)|arrived)\b',m): return None
    c=Composer(retriever)
    amounts=[]
    try:
        for a in AMOUNT_RE.finditer(message):
            v=Decimal((a[1] or a[2]).replace(',',''))*100
            if not 0<v<=100_000_000_000: raise ValueError
            amounts.append(int(v))
    except (InvalidOperation,ValueError): return Answer('Please provide a positive original payment amount in INR.',needs_input=True)
    # Only dates following a clear as-of/return-request marker count as the clock.
    as_of=[]; delivered=[]; previous_end=0; previous_role=None
    for match,d in dated:
        before=message[previous_end:match.start()].lower()
        # The nearest explicit event controls the date. An elliptical "the other
        # on ..." inherits the preceding delivery role, never the purchase date.
        markers=list(re.finditer(r'\b(?:as of|today is|current date is|request(?:ing|ed)?|return(?:ing|ed)?|refund(?:ing|ed)?|deliver(?:ed|y)|receiv(?:ed|e|ing)|arrived|purchase(?:d)?|bought|ordered|effective|addendum)\b',before))
        role=None
        for event in reversed(markers):
            word=event.group()
            tail=before[event.end():]
            if len(tail)>65: continue
            if word.startswith(('deliver','receiv','arriv')): role='delivery'; break
            if word.startswith(('purchase','bought','ordered')): role='purchase'; break
            if word.startswith(('effective','addendum')): role='policy'; break
            if word in ('as of','today is','current date is') or re.search(r'\b(?:on|as of)\s*$',tail): role='clock'; break
        if not role and previous_role=='delivery' and re.search(r'\b(?:other|second|another|customer|one)\b',before): role='delivery'
        if role=='delivery': delivered.append(d)
        elif role=='clock': as_of.append(d)
        elif role not in ('purchase','policy'):
            return Answer('Please identify which dates are delivery dates and which date is the return-request date.',needs_input=True)
        previous_end=match.end(); previous_role=role
    if len(set(as_of))>1: return Answer('Please specify one return-request date for this comparison.',needs_input=True)
    clock=as_of[0] if as_of else today
    if age_matches and delivered: return Answer('Please provide either delivery dates or days since delivery, rather than both, so I can compare the scenarios accurately.',needs_input=True)
    if age_matches:
        try: delivered=[clock-timedelta(days=int(a[1] or a[2])) for a in age_matches]
        except OverflowError: return Answer('Please provide a valid delivery date.',needs_input=True)
    if not delivered: return None
    if re.search(r'\b(?:USD|EUR|GBP|dollars|euros|pounds)\b|[$€£]',message,re.I) and not amounts:
        return Answer('The demo uses INR. Please supply the original amount in rupees; I cannot infer a currency conversion.',needs_input=True)
    if len(delivered)>4: return Answer('Please compare at most four hypothetical deliveries at a time.',needs_input=True)
    if len(amounts)>1 and len(set(amounts))>1:
        return Answer('Please give each hypothetical order separately with its own amount, delivery date and account tier.',needs_input=True)
    tiers=set(re.findall(r'\b(?:standard|premium|enterprise)\b',m))
    # Policy mentions are not necessarily customer types. Prefer an explicitly
    # stated type; otherwise ask when the comparison names different tiers.
    if len(tiers)>1: return Answer('Please specify the account tier for each hypothetical customer separately.',needs_input=True)
    tier=next(iter(tiers)).title() if tiers else 'Standard'
    # Separate a customer's stated conditions from quoted policy explanations.
    scenario_parts=re.split(r'[.!?]\s+',m)
    scenario=' '.join(part for part in scenario_parts if not re.search(r'(?:policy|addendum|rule)\s+(?:says|states|claims|specifies|provides)',part)) or m
    defect_mentioned=bool(re.search(r'defect|broken|faulty|damaged|stopped working',scenario))
    regular=bool(re.search(r'\b(?:non[- ]defective|not defective|regular return|regular returns)\b',scenario))
    if len(delivered)>1 and defect_mentioned and regular and not re.search(r'\b(?:non[- ]defective|not defective)\b',scenario):
        return Answer('Please specify the return reason and defect verification separately for each customer.',needs_input=True)
    defect=defect_mentioned and not regular
    verified=defect and bool(re.search(r'\bverified\s+(?:manufacturing\s+)?defect|\bdefect\s+(?:is\s+|was\s+)?verified',scenario)) and not bool(re.search(r'unverified|not verified|not been verified',scenario))
    amount=amounts[0] if amounts else None
    out=[]
    for delivery in delivered:
        terms=return_terms(delivery,clock,tier,verified,'defective' if defect else 'return',amount)
        out.append({'delivery':delivery.isoformat(),'as_of':clock.isoformat(),'tier':tier,'defect_verified':verified,'reason':'defective' if defect else 'return','original_amount_paise':amount,**terms})
    if len(out)==1 and not out[0]['eligible'] and out[0]['days']>RETURN_WINDOW:
        c.add(f'No — a return at day {out[0]["days"]} is outside the {RETURN_WINDOW}-day refund window. Even a verified defect or Enterprise membership cannot extend it. A manufacturing defect may be referred for separate warranty service within 12 months of purchase.',['REF-1','WAR-2','WAR-1']+(['TIER-1'] if tier=='Enterprise' else []))
    else:
        comparison_lines=[]; comparison_ids=[]
        for i,t in enumerate(out,1):
            prefix=f'Customer {i} — ' if len(out)>1 else ''
            if not t['eligible']:
                comparison_lines.append(prefix+f'{t["days"]} days since delivery: '+t['explanation']); comparison_ids.extend(t['citations']); continue
            text=prefix+f'{t["rate"]}% restocking fee for the {date.fromisoformat(t["delivery"]).strftime("%d %b %Y")} delivery ({t["days"]} days before the return).'
            ids=list(t['citations'])
            if t['days']>FREE_WINDOW and verified:
                text+=' The verified-defect exemption overrides the ordinary fee and dated addendum.'; ids+=['ADD-1']
            elif t['days']>FREE_WINDOW and tier=='Enterprise':
                text+=' The Enterprise exemption overrides the ordinary fee and dated addendum.'; ids+=['ADD-1']
            elif t['days']>FREE_WINDOW:
                text+=f' The delivery was {"before" if date.fromisoformat(t["delivery"])<ADDENDUM_EFFECTIVE else "on or after"} the 10 December 2026 effective date.'
            if amount is not None: text+=f' Deduction: {money(t["fee_paise"])}; estimated refund: {money(t["amount_paise"])}.'
            comparison_lines.append(text); comparison_ids.extend(ids)
        if comparison_lines: c.add('\n'.join(comparison_lines),comparison_ids)
    if 'fraud' in m: c.add(FACTS['FRAUD-1'],['FRAUD-1'])
    if re.search(r'approval|confirmation|without.*refund',m): c.add(FACTS['PAY-1'],['PAY-1'])
    c.add(f'Illustrative calculation as of {clock.strftime("%d %b %Y")}, using {tier} tier'+(' (assumed)' if not tiers else '')+'. Actual eligibility depends on verified order records; no refund has been requested or executed.')
    return c.finish(out)


def answer_policy(message,selected,retriever,today):
    """Compose a direct answer from validated section IDs and backend facts."""
    chosen=list(dict.fromkeys(selected)); valid=set(chosen)
    if not chosen: return None
    # Allow only documented rule families; do not let an irrelevant retrieved
    # section trigger a hypothetical calculation or unsupported factual claim.
    if valid & {'REF-1','REF-2','REST-1','ADD-1','WAR-1','WAR-2','TIER-1','TIER-2'}:
        calc=hypothetical(message,today,retriever)
        if calc: return calc
    c=Composer(retriever); m=message.lower()
    fee=bool(re.search(r'restock|\bfees?\b|deduct|addendum',m)); defect=bool(re.search(r'defect|damaged|broken|faulty',m)) and not bool(re.search(r'\b(?:non[- ]defective|not defective|no defects?)\b',m)); enterprise='enterprise' in m
    if FULL_MONEY.search(message) and valid & {'REF-1','REF-2','REST-1','ADD-1','WAR-1','TIER-1','TIER-2'} and not defect and not enterprise and not re.search(r'fraud|cancel|warranty|approval|duplicate',m):
        c.add('Not always. If you return an eligible item within 14 days of delivery, you get the full amount back.',['REF-1','REF-2','REST-1'])
        c.add('From day 15 to day 30, we may deduct 5% (delivered on or after 10 December 2026) or 10% (delivered earlier). Verified defective items and Enterprise customers pay no return fee.',['REST-1','ADD-1','WAR-1','TIER-1'])
        c.add('After 30 days, a standard refund is no longer available.',['REF-1'])
        return c.finish()
    if valid & {'CAN-1','CAN-2'} and re.search(r'cancel',m) and not re.search(r'timeout|fail|retry|compensat',m):
        c.add('Yes, if your order is still being processed and has not shipped, you can cancel it for a full refund. If it has shipped, it needs human review. If it has arrived, the return policy applies.',['CAN-1'])
        return c.finish()
    if fee and valid & {'REST-1','ADD-1','WAR-1','TIER-1'}:
        if defect:
            c.add('A 0% restocking fee applies to a verified defective product that is otherwise eligible for a refund. Verified defects are exempt even after day 14, and the dated fee change does not remove that exemption.',['WAR-1','REST-1','ADD-1'])
            if re.search(r'verif|claim|warranty',m): c.add('A reported defect must be verified; it does not extend the 30-day refund window.',['WAR-1','REF-1'])
        elif enterprise:
            c.add('Enterprise customers pay a 0% restocking fee on otherwise eligible returns. This exception overrides both the general fee and its dated addendum.',['TIER-1','REST-1','ADD-1'])
        else:
            c.add('The restocking fee is 0% through day 14. After day 14, it is 5% for deliveries on or after 10 December 2026, and 10% for earlier deliveries. Verified defects and Enterprise accounts are exempt.',['REST-1','ADD-1','WAR-1','TIER-1'])
        if re.search(r'fraud|restriction|regardless|window|60 days|approval',m):
            c.add(FACTS['REF-1'],['REF-1']); c.add(FACTS['FRAUD-1'],['FRAUD-1']); c.add(FACTS['PAY-1'],['PAY-1'])
        return c.finish()
    if valid & {'SHIP-1','REG-1','SHIP-2'} and re.search(r'shipping|\bsla\b|remote|domestic|delivery target|delivery time|delivery window|late delivery',m):
        c.add('Remote deliveries target 7 to 10 business days, rather than the domestic target of 3 to 5 business days.' if 'remote' in m else 'Domestic delivery targets 3 to 5 business days; remote regions target 7 to 10 business days. These are targets, not guarantees.',['REG-1','SHIP-1'])
        if re.search(r'late|delay|miss|escalat|refund',m): c.add(FACTS['SHIP-2'],['SHIP-2'])
        return c.finish()
    if defect and valid & {'WAR-1','WAR-2','REF-1'}:
        c.add('A verified defective product can be returned without a restocking fee within the normal 30-day return window. An unverified defect needs human review.',['WAR-1','REF-1'])
        if re.search(r'warranty|window|after|outside|month',m): c.add(FACTS['WAR-2'],['WAR-2'])
        return c.finish()
    # For other topics, the LLM's ranked evidence selection drives concise facts.
    # In an explicit general refund question, combine the applicable facts instead
    # of dumping all conflict documents or repeating overlapping explanations.
    if re.search(r'\b(?:standard|general|normal)?\s*refund policy\b|\breturn policy\b',m) and valid & {'REF-1','REF-2','REST-1','ADD-1'}:
        c.add(FACTS['REF-1'],['REF-1']); c.add('No fee through day 14; afterwards, 10% for deliveries before 10 December 2026 and 5% on or after that date. Verified defects and Enterprise accounts are exempt.',['REST-1','ADD-1','WAR-1','TIER-1']); c.add('The refund uses the paid amount minus any fee, requires human approval, and can be issued only once.',['REF-2','PAY-1']); return c.finish()
    for ident in chosen[:4]:
        if ident in FACTS: c.add(FACTS[ident],[ident])
        elif ident in retriever.sections: c.add(retriever.sections[ident].text,[ident])
    return c.finish() if c.ids else None
