"""Independent allowlist/source-version and arithmetic check for constrained policy answers.

Not a semantic entailment model. Only reviewed claim/citation pairs and bounded
numeric renderings are accepted; arbitrary prose is rejected even with a valid
citation. A changed policy requires human review of the manifest and rule code.
"""
import hashlib
import json
import re
from pathlib import Path
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

MANIFEST = json.loads(Path(__file__).with_name('grounding_manifest.json').read_text(encoding='utf-8'))
CITATION = re.compile(r'\[([^\]\n]+) §([A-Z]+-\d+)\]')


def sources_valid(retriever, ids=None):
    ids=MANIFEST['sections'] if ids is None else ids
    for ident in ids:
        section=retriever.sections.get(ident)
        if not section: return False
        digest=hashlib.sha256(json.dumps(section.data(),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if MANIFEST['sections'].get(ident)!=digest: return False
    return True


def money(p): return f'₹{Decimal(p)/100:,.2f}'


def numeric_lines(calculation,message,today=None):
    """Independently compute expected age, rate, money, and permitted wording."""
    if not calculation or len(calculation)>4: return None
    # Bind independently checked money to the customer-provided input. The
    # parser supplies candidate dates and amounts, never the model.
    from opsledger.policy_answers import AMOUNT_RE, AGE_RE, dates_in
    amounts={int(Decimal((a[1] or a[2]).replace(',',''))*100) for a in AMOUNT_RE.finditer(message)}
    if len(amounts)>1: return None
    supplied_amount=next(iter(amounts),None)
    tiers=set(re.findall(r"\b(?:standard|premium|enterprise)\b",message.lower()))
    if len(tiers)>1: return None
    supplied_tier=next(iter(tiers)).title() if tiers else "Standard"
    ages={int(a[1] or a[2]) for a in AGE_RE.finditer(message)}
    dates={d for _,d in dates_in(message,(today or date.fromisoformat(calculation[0]['as_of'])).year)}
    lines=[]; ids=set(); context=[]
    for i,t in enumerate(calculation,1):
        delivery=date.fromisoformat(t['delivery']); clock=date.fromisoformat(t['as_of']); days=(clock-delivery).days
        tier=t['tier']; verified=t['defect_verified']; reason=t['reason']; amount=t['original_amount_paise']
        if tier not in ('Standard','Premium','Enterprise') or reason not in ('return','defective') or type(verified) is not bool or (amount is not None and (type(amount) is not int or not 0<amount<=100_000_000_000)): return None
        if amount!=supplied_amount or tier!=supplied_tier: return None
        if ages and days not in ages: return None
        if not ages and delivery not in dates: return None
        if today is not None and clock!=today and clock not in dates: return None
        eligible=0<=days<=30 and (reason!='defective' or verified)
        rate=(0 if days<=14 or verified or tier=='Enterprise' else 5 if delivery>=date(2026,12,10) else 10) if eligible else None
        fee=int((Decimal(amount)*rate/100).quantize(Decimal('1'),rounding=ROUND_HALF_UP)) if eligible and amount is not None else None
        refund=amount-fee if fee is not None else None
        if (t['days'],t['eligible'],t['rate'],t['fee_paise'],t['amount_paise'])!=(days,eligible,rate,fee,refund): return None
        if not eligible:
            why='Outside the 30-day refund window. Warranty referral may be reviewed separately.' if not 0<=days<=30 else 'Reported defect is not verified. Human review required.'
            required={'REF-1','WAR-2'} if not 0<=days<=30 else {'WAR-1'}
        else:
            why=f'Eligible return: {days} days since delivery; {rate}% restocking fee.'
            required={'REF-1','REF-2','REST-1'}
            if days>14:
                if verified: required.add('WAR-1')
                if tier=='Enterprise': required.add('TIER-1')
                if not verified and tier!='Enterprise': required.add('ADD-1')
        if t['explanation']!=why or set(t['citations'])!=required: return None
        prefix=f'Customer {i} — ' if len(calculation)>1 else ''
        if len(calculation)==1 and days>30:
            text=f'No — a return at day {days} is outside the 30-day refund window. Even a verified defect or Enterprise membership cannot extend it. A manufacturing defect may be referred for separate warranty service within 12 months of purchase.'
            required={'REF-1','WAR-2','WAR-1'}|({'TIER-1'} if tier=='Enterprise' else set())
        elif not eligible: text=prefix+f'{days} days since delivery: '+why
        else:
            text=prefix+f'{rate}% restocking fee for the {delivery.strftime("%d %b %Y")} delivery ({days} days before the return).'
            if days>14 and verified:
                text+=' The verified-defect exemption overrides the ordinary fee and dated addendum.'; required.add('ADD-1')
            elif days>14 and tier=='Enterprise':
                text+=' The Enterprise exemption overrides the ordinary fee and dated addendum.'; required.add('ADD-1')
            elif days>14: text+=f' The delivery was {"before" if delivery<date(2026,12,10) else "on or after"} the 10 December 2026 effective date.'
            if amount is not None: text+=f' Deduction: {money(fee)}; estimated refund: {money(refund)}.'
        lines.append(text); ids.update(required)
        context.append((clock,tier))
    if len(set(context))!=1: return None
    clock,tier=context[0]
    assumed=not re.search(r'\b(?:standard|premium|enterprise)\b',message,re.I)
    footer=f'Illustrative calculation as of {clock.strftime("%d %b %Y")}, using {tier} tier'+(' (assumed)' if assumed else '')+'. Actual eligibility depends on verified order records; no refund has been requested or executed.'
    return '\n'.join(lines),ids,footer


# Fixed, non-factual clarification messages that may be emitted without a citation.
CLARIFICATIONS={
 'Please provide valid calendar dates.',
 'Please provide a positive original payment amount in INR.',
 'Please identify which dates are delivery dates and which date is the return-request date.',
 'Please specify one return-request date for this comparison.',
 'Please provide either delivery dates or days since delivery, rather than both, so I can compare the scenarios accurately.',
 'Please provide a valid delivery date.',
 'The demo uses INR. Please supply the original amount in rupees; I cannot infer a currency conversion.',
 'Please compare at most four hypothetical deliveries at a time.',
 'Please give each hypothetical order separately with its own amount, delivery date and account tier.',
 'Please specify the account tier for each hypothetical customer separately.',
 'Please specify the return reason and defect verification separately for each customer.',
}


def verify_policy(answer,retriever,message,today=None):
    """Return (passed, reason); no model call; fail closed for unknown wording."""
    try:
        if not answer.ids and answer.needs_input and answer.text in CLARIFICATIONS and not answer.calculation: return True,'Clarification only'
        if not answer.ids or not sources_valid(retriever,answer.ids): return False,'Missing or changed policy source'
        allowed={(x['text'],frozenset(x['ids'])) for x in MANIFEST['claims']}
        # Direct extracts are also allowed, but only from the approved source version.
        allowed.update((retriever.sections[i].text,frozenset([i])) for i in answer.ids)
        numeric=numeric_lines(answer.calculation,message,today) if answer.calculation else None
        if answer.calculation and numeric is None: return False,'Calculation failed independent check'
        if numeric:
            allowed.add((numeric[0],frozenset(numeric[1]))); allowed.add((numeric[2],frozenset()))
        # Bounded age-only explanation, tied to the actual user-supplied age.
        m=re.search(r'\bafter\s+(\d{1,4})\s+days?\b',message,re.I)
        if m and int(m[1])>30:
            allowed.add((f'No — returns after {m[1]} days are beyond the 30-day standard refund window. Neither Enterprise status nor a verified defect extends that window.',frozenset(['REF-1','TIER-1','WAR-1'])))
        seen=set(); seen_text=set()
        for paragraph in answer.text.split('\n\n'):
            matches=list(CITATION.finditer(paragraph)); ids={m[2] for m in matches}
            if any(i not in answer.ids or retriever.sections[i].document!=m[1] for m in matches for i in [m[2]]): return False,'Invalid inline citation'
            # All citations must be at the end of the claim, not inserted into unrelated prose.
            plain=CITATION.sub('',paragraph).strip()
            expected=plain+(' '+' '.join(m[0] for m in matches) if matches else '')
            if paragraph.strip()!=expected or (plain,frozenset(ids)) not in allowed: return False,'Unapproved or unsupported policy claim'
            seen.update(ids); seen_text.add(plain)
        if seen!=set(answer.ids): return False,'Inline citations do not match source list'
        if numeric and (numeric[0] not in seen_text or numeric[2] not in seen_text): return False,'Calculation or assumptions missing from answer'
        return True,'Reviewed claims, source versions and calculations verified'
    except (KeyError,TypeError,ValueError,ArithmeticError,AttributeError): return False,'Malformed claim or calculation'


def verify_eligibility(order,result,reason,today):
    """Independent numeric/eligibility invariant over typed, authoritative data.

    Called both before presenting a proposal and within the confirmation lock.
    Does not trust any model output for prices or policy applicability.
    """
    try:
        if order is None or result.order_id!=order.order_id or result.reason!=reason: return False
        if type(order.amount_paise) is not int or order.amount_paise<=0 or order.tier not in ('Standard','Premium','Enterprise'): return False
        if order.untrusted_note_detected: eligible=False; days=None; ids={'FRAUD-2'}
        elif order.refunded or order.status=='refunded': eligible=False; days=None; ids={'PAY-1','REF-2'}
        elif order.fraud_flag: eligible=False; days=None; ids={'FRAUD-1'}
        elif reason=='cancel':
            eligible=order.status=='processing' and order.shipment_status=='pending'; days=None; ids={'CAN-1','PAY-1'} if eligible else {'CAN-1'}
        elif reason not in ('return','defective'): return False
        elif order.status!='delivered' or not order.delivered: eligible=False; days=None; ids={'REF-1','CAN-1'}
        else:
            delivery=date.fromisoformat(order.delivered); days=(today-delivery).days
            eligible=0<=days<=30 and (reason!='defective' or order.defect_verified)
            if not 0<=days<=30: ids={'REF-1','WAR-2'}
            elif not eligible: ids={'WAR-1'}
            else:
                ids={'REF-1','REF-2','REST-1'}
                if days>14:
                    if order.defect_verified: ids.add('WAR-1')
                    if order.tier=='Enterprise': ids.add('TIER-1')
                    if not order.defect_verified and order.tier!='Enterprise': ids.add('ADD-1')
        rate=0
        if eligible and days is not None and days>14 and not order.defect_verified and order.tier!='Enterprise':
            rate=5 if delivery>=date(2026,12,10) else 10
        fee=int((Decimal(order.amount_paise)*rate/100).quantize(Decimal('1'),rounding=ROUND_HALF_UP)) if eligible else 0
        amount=order.amount_paise-fee if eligible else 0
        return (result.eligible,result.days,result.fee_paise,result.amount_paise,set(result.citations))==(eligible,days,fee,amount,ids)
    except (ValueError,TypeError,AttributeError,ArithmeticError): return False
