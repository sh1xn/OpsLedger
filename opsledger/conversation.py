"""Small, auditable conversational repairs around the LLM planner.

These signals clarify an explicit user intent, never override financial rules.
Ambiguous complaints are read-only until the user requests a refund.
"""
import re
from opsledger.input_text import NEGATED_ACTION

DEFECT = re.compile(r"\b(?:defect(?:ive|s)?|broken|faulty|damaged|malfunction(?:ing)?|stopped working|(?:isn['’]?t|aren['’]?t|ain['’]?t|not) working|doesn['’]?t work|won['’]?t (?:work|turn on)|not functioning|kharab)\b", re.I)
CANCEL_ACTION = re.compile(r"\b(?:cancel\s+(?:and refund\s+)?(?:my\s+|the\s+|order\s+)*ORD-\d{4}|(?:please|pls|can (?:you|u)|could you|i (?:want|need) to)\s+cancel\b|cancel\s+kar(?:na|do|de|dijiye|dena)\b|(?:cancel|cancellation)\s+please\b)", re.I)
REFUND_ACTION = re.compile(r"\b(?:refund\s+(?:my\s+|the\s+|order\s+)*ORD-\d{4}|(?:please|pls)\s+(?:refund|return)|refund me|refund my|(?:i|we)\s+(?:want|need|would like|wanna)\s+(?:to\s+(?:refund|return)|(?:a|my|the)\s+refund|my money back)|give me my money back|(?:can|could)\s+(?:you|u)\s+refund|refund\s+kar(?:na|do|de)\b)", re.I)
NEGATED = re.compile(NEGATED_ACTION.pattern + r"|\b(?:only|just)\s+(?:checking|asking|want(?:ed)? to know)\b", re.I)
FULL_MONEY = re.compile(r"\b(?:all (?:of )?my money back|full (?:refund|amount|money back)|entire (?:amount|payment)|(?:all|full) (?:of )?(?:the |my )?(?:money|amount|payment) back|100\s*%\s*refund)\b",re.I)

def defect_report(message):
    return bool(DEFECT.search(message) and not re.search(r'\b(?:non[- ]defective|not defective|no defects?)\b',message,re.I))

def explicit_cancel(message):
    return bool(CANCEL_ACTION.search(message) and not NEGATED.search(message) and not re.search(r'\b(?:if|whether|hypothetically|suppose|estimate|how much|what happens)\b',message,re.I))

def complaint_only(message):
    return bool(defect_report(message) and not REFUND_ACTION.search(message) and not CANCEL_ACTION.search(message) and not re.search(r'\b(?:refund|return|warranty|fee|policy|eligible|entitled)\b',message,re.I))
