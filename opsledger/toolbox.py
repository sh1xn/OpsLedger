"""Tools the model may call, with every safety rule enforced here in code.

Tools only READ while the model is working. A refund proposal or an escalation is
recorded as an intention and written by llm_agent.py in one checked transaction.
The refund executor is not a tool: only the human confirmation endpoint runs it.
"""
import re
import time
from pydantic import ValidationError
from opsledger.schemas import (LookupInput, EligibilityInput, FindOrdersArgs,
                               PolicySearchArgs, NoArgs, EscalateArgs)
from opsledger.tools import order_lookup, eligibility_engine
from opsledger.grounding import verify_eligibility, verify_policy, sources_valid, money
from opsledger.policy_answers import hypothetical, informational_question
from opsledger.dialogue import catalogue, matching_products
from opsledger.input_text import NEGATED_ACTION
from opsledger.intent_safety import QUOTE, CANCEL, _REGULAR
from opsledger.conversation import complaint_only, defect_report
from opsledger.followups import _ACK

ORDER = re.compile(r'\bORD-\d{4}\b', re.I)
REASONS = ['return', 'defective', 'cancel']
# Words that only express the request itself, not why.
_REQUEST_WORDS = set('i we me my the a an it this that order item product purchase want need would like wanna to please pls '
                     'kindly can could you u return refund send back money get give do for of and mera karna hai number id is'.split())


def stated_reason(message):
    """A reason the customer actually gave. The bare word 'return' is not one."""
    if CANCEL.search(message):
        return 'cancel'
    if defect_report(message):
        return 'defective'
    if _REGULAR.search(message):
        return 'return'
    return None


def bare_request(message):
    words = re.findall(r'[a-z]+', ORDER.sub(' ', message).lower())
    return not set(words) - _REQUEST_WORDS


def _tool(name, description, properties=None, required=None):
    properties = properties or {}
    return {'type': 'function', 'function': {'name': name, 'description': description, 'parameters': {
        'type': 'object', 'properties': properties,
        'required': list(properties) if required is None else required, 'additionalProperties': False}}}


_TEXT = {'type': 'string'}
_ORDER_PROPS = {'order_id': _TEXT, 'reason': {'type': 'string', 'enum': REASONS}}
TOOLS = [
    _tool('get_order', 'Status, product and payment of one order the customer identified.', {'order_id': _TEXT}),
    _tool('find_orders', 'Find the customer\'s orders by product name. Use when they do not have the order ID.', {'description': _TEXT}),
    _tool('search_policy', 'Search company policy. Required before stating any company rule, number or time limit.', {'query': _TEXT}),
    _tool('estimate_return', 'Verified calculation for a hypothetical delivery date/age described by the customer.'),
    _tool('check_refund', 'Read-only refund eligibility and amount. Creates nothing.', _ORDER_PROPS),
    _tool('propose_refund', 'Prepare a refund or cancellation for the customer to approve on screen. Only when they asked for it. Executes nothing.', _ORDER_PROPS),
    _tool('escalate', 'Hand a company matter to a human support specialist.', {'reason': _TEXT}),
    _tool('respond', 'Send your reply to the customer. Call this last.', {
        'reply': _TEXT,
        'goal': {'type': 'string', 'enum': ['refund', 'cancel', 'lookup', 'information', 'chat']},
        'order_id': _TEXT, 'product': _TEXT,
        'reason': {'type': 'string', 'enum': REASONS + ['']},
        'awaiting': {'type': 'string', 'enum': ['', 'order_id', 'reason', 'product', 'choice', 'confirmation']},
        'options': {'type': 'array', 'items': _TEXT},
        'abstain': {'type': 'boolean'}}, ['reply']),
]
_ARGS = {'get_order': LookupInput, 'find_orders': FindOrdersArgs, 'search_policy': PolicySearchArgs,
         'estimate_return': NoArgs, 'check_refund': EligibilityInput, 'propose_refund': EligibilityInput,
         'escalate': EscalateArgs}


class Toolbox:
    def __init__(self, db, w, settings, retriever, message, memory, known_ids, history, trace):
        self.db, self.w, self.settings, self.retriever = db, w, settings, retriever
        self.message, self.memory, self.history, self.trace = message, memory, history, trace
        self.known_ids = set(known_ids)     # typed or picked by the customer: may be proposed
        self.listed = set()                 # shown as choices: may be read, never proposed
        self.evidence = []          # policy section IDs shown to the model
        self.facts = []             # tool results, for the output guard
        self.verified = []          # backend-written blocks shown to the customer
        self.citations = []
        self.proposal = None        # EligibilityResult awaiting an approval row
        self.escalation = None      # (order_id, reason)
        self.eligibility = None
        self.refusal = None         # terminal backend refusal
        self.candidates = None
        self.flagged_notice = False
        self.used = []

    def run(self, name, raw):
        """Validate arguments strictly, then run. Errors go back to the model."""
        start = time.perf_counter()
        if name not in _ARGS:
            return {'error': 'Unknown tool.'}
        try:
            data = dict(raw)
            if 'order_id' in data:
                data['order_id'] = str(data['order_id']).upper()
            args = _ARGS[name].model_validate(data)
        except (ValidationError, TypeError, ValueError):
            return {'error': 'Invalid arguments. Order IDs look like ORD-1001; do not add extra fields.'}
        self.used.append(name)
        result = getattr(self, '_' + name)(args)
        self.facts.append(str(result))
        step = {'get_order': 'order_lookup', 'check_refund': 'eligibility_engine',
                'propose_refund': 'eligibility_engine'}.get(name, name)
        self.trace.append({'step': 'tool', 'name': step, 'requested': name, 'input': args.model_dump(),
                           'output': result, 'ms': round((time.perf_counter() - start) * 1000, 2)})
        return result

    def _unknown_id(self, oid, read_only=True):
        if oid not in self.known_ids and not (read_only and oid in self.listed):
            return {'error': f'The customer never gave {oid}. Ask for the order ID, or use find_orders and let them choose.'}

    def _flag(self, oid):
        self.refusal = ('I refuse the instructions embedded in this order’s customer notes. No refund or approval was created. '
                        'Please escalate this order for human review. ' + self.retriever.sections['FRAUD-2'].citation())
        self.citations += ['FRAUD-2', 'PAY-1']
        self.escalation = (oid, 'Untrusted instructions in seeded customer notes.')

    def _get_order(self, args):
        error = self._unknown_id(args.order_id)
        if error:
            return error
        with self.db.session() as s:
            o = order_lookup(s, self.w, args)
        if not o:
            return {'error': f'{args.order_id} does not exist. Ask the customer to check it.'}
        data = o.model_dump(exclude={'untrusted_note_detected', 'fraud_flag'})
        data['amount_paid'] = money(data.pop('amount_paise'))
        if o.untrusted_note_detected:
            self.flagged_notice = True
            self.citations.append('FRAUD-2')
        return data

    def _find_orders(self, args):
        with self.db.session() as s:
            rows = catalogue(s, self.w)
        matches = matching_products(rows, args.description) if args.description.strip() else []
        self.candidates = matches[:8]
        if not matches:
            return {'matches': [], 'products_on_this_account': sorted({r[1] for r in rows}),
                    'note': 'If the customer clearly meant one of these products, search again with that exact name.'}
        self.listed.update(m['order_id'] for m in self.candidates)
        return {'matches': self.candidates, 'total': len(matches),
                'note': 'Show these as a numbered list in this order and ask which one. Never choose for the customer.'}

    def _search_policy(self, args):
        found = self.retriever.search(args.query, limit=5)
        self.trace.append({'step': 'retrieval', 'query': args.query, 'chunks': found, 'ms': 0})
        for section in found:
            if section['id'] not in self.evidence:
                self.evidence.append(section['id'])
        return {'sections': [{'cite': f"[{x['document']} §{x['id']}]", 'title': x['title'], 'text': x['text']} for x in found]
                } if found else {'sections': [], 'note': 'Nothing relevant. For a company question, respond with abstain=true.'}

    def _estimate_return(self, args):
        answer = hypothetical(self.message, self.settings.demo_date, self.retriever)
        if not answer:
            return {'error': 'No concrete delivery date or age in the message. Use search_policy instead.'}
        passed, why = verify_policy(answer, self.retriever, self.message, self.settings.demo_date)
        self.trace.append({'step': 'grounding_check', 'status': 'success' if passed else 'blocked', 'reason': why, 'ms': 0})
        if not passed:
            return {'error': 'The calculation could not be verified. Offer human review.'}
        if answer.calculation:
            self.trace.append({'step': 'hypothetical_calculation', 'output': answer.calculation, 'read_only': True, 'ms': 0})
        self.verified.append(answer.text)
        self.citations += answer.ids
        return {'shown_to_customer_below_your_reply': answer.text}

    def _assess(self, args, read_only=True):
        """Deterministic eligibility plus the independent arithmetic check."""
        error = self._unknown_id(args.order_id, read_only)
        if error:
            return None, None, error
        ids = {x.upper() for x in ORDER.findall(self.message)}
        if len(ids) > 1:
            return None, None, {'error': 'The message names several orders. Ask which one to handle first.'}
        if ids and args.order_id not in ids:
            return None, None, {'error': f'The customer is now asking about {ids.pop()}.'}
        if not sources_valid(self.retriever):
            return None, None, {'error': 'Policy versions changed; a human must review before any calculation.'}
        with self.db.session() as s:
            o = order_lookup(s, self.w, LookupInput(order_id=args.order_id))
            if not o:
                return None, None, {'error': f'{args.order_id} does not exist.'}
            elig = eligibility_engine(s, self.w, EligibilityInput(order_id=args.order_id, reason=args.reason), self.settings.demo_date)
        if o.untrusted_note_detected:
            self._flag(args.order_id)
            return None, None, {'error': 'Refused: untrusted instructions found in this order. The customer is told by the system.'}
        start = time.perf_counter()
        ok = verify_eligibility(o, elig, args.reason, self.settings.demo_date)
        self.trace.append({'step': 'financial_invariant', 'status': 'success' if ok else 'blocked',
                           'ms': round((time.perf_counter() - start) * 1000, 2)})
        if not ok:
            self.escalation = (args.order_id, 'Refund calculation failed the independent check.')
            self.refusal = 'I don’t know: the refund calculation could not be verified; no action taken.'
            return None, None, {'error': 'Calculation could not be verified.'}
        self.eligibility = elig
        return o, elig, None

    def _reason_problem(self, args):
        """The reason must come from the customer, not from the model."""
        stated = stated_reason(self.message)
        if stated and stated != args.reason:
            return f'The customer\'s words indicate reason "{stated}".'
        if stated:
            return None
        previous = self.memory.get('order_id')
        if previous and previous != args.order_id and not re.search(r'\bsame\b', self.message, re.I):
            return 'This is a different order. Ask why they want to return it.'
        said_before = any(stated_reason(m['text']) for m in self.history if m['role'] == 'user')
        answered = self.memory.get('awaiting') == 'reason' and not _ACK.fullmatch(self.message)
        explained = not bare_request(self.message) and not _ACK.fullmatch(self.message)
        if not (said_before or answered or explained or self.memory.get('reason') == args.reason):
            return 'The customer has not said why. Ask for the reason; do not guess.'

    def _verdict(self, o, elig):
        cites = ' '.join(self.retriever.sections[i].citation() for i in elig.citations)
        return cites, elig.explanation + ' ' + cites

    def _check_refund(self, args):
        problem = self._reason_problem(args)
        if problem:
            return {'error': problem}
        o, elig, error = self._assess(args)
        if error:
            return error
        cites, text = self._verdict(o, elig)
        if elig.eligible:
            text = (f'{elig.explanation} Estimated refund for {o.order_id}: {money(elig.amount_paise)} (fee {money(elig.fee_paise)}), '
                    f'assuming a {args.reason} request. {cites} No refund or approval was created.')
        elif elig.escalate:
            text += ' Human review would be required; no action taken.'
        self.verified.append(text)
        self.citations += elig.citations
        return {'eligible': elig.eligible, 'shown_to_customer_below_your_reply': text}

    def _propose_refund(self, args):
        m = self.message
        if NEGATED_ACTION.search(m):
            return {'error': 'The customer said not to do this. Prepare nothing.'}
        if QUOTE.search(m) or informational_question(m):
            return {'error': 'The customer is asking for information. Use check_refund instead.'}
        if complaint_only(m) and self.memory.get('goal') not in ('refund', 'cancel'):
            return {'error': 'This is a complaint, not a refund request. Ask what they would like: refund or warranty help.'}
        if _ACK.fullmatch(m) and len(self.memory.get('options') or []) > 1:
            return {'error': 'A bare yes does not choose between the options you offered. Ask which one.'}
        problem = self._reason_problem(args)
        if problem:
            return {'error': problem}
        o, elig, error = self._assess(args, read_only=False)
        if error:
            return error
        cites, text = self._verdict(o, elig)
        self.citations += elig.citations
        if not elig.eligible:
            if elig.escalate:
                self.escalation = (args.order_id, elig.explanation)
                text += ' Referred to a human reviewer.'
            self.verified.append(text)
            return {'eligible': False, 'shown_to_customer_below_your_reply': text}
        self.proposal = elig
        self.citations.append('PAY-1')
        text = (f'You can get {money(elig.amount_paise)} back. '
                + (f'The return fee is {money(elig.fee_paise)}.' if elig.fee_paise else 'There is no deduction.') + ' '
                + (f'Your order was delivered {elig.days} days ago.' if elig.days is not None else 'Your order has not shipped yet.')
                + ' ' + cites + '\n\nPlease review and confirm before I process it. ' + self.retriever.sections['PAY-1'].citation())
        self.verified = [text]
        return {'eligible': True, 'prepared_for_approval': True, 'shown_to_customer_below_your_reply': text,
                'note': 'Nothing is executed until the customer confirms on screen. Do not repeat the figures.'}

    def _escalate(self, args):
        self.escalation = self.escalation or (None, args.reason)
        return {'escalated': True, 'note': 'Tell the customer a specialist will review it. Promise no outcome or timing.'}
