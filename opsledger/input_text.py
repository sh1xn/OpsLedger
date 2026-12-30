"""Canonicalize explicitly supplied references, and scope stop commands to actions.

No inferred number, fuzzy ID or product match is permission to select an order.
"""
import re
import unicodedata

# Require the ORD prefix and exactly four ASCII digits. Never autocorrect digits.
_ORDER_REF = re.compile(r'\bORD\s*(?:[-‐‑‒–—−#:]\s*)?([0-9]{4})\b', re.I)


def normalize_input(message):
    text = ''.join(c for c in unicodedata.normalize('NFKC', message)
                   if unicodedata.category(c) != 'Cf')
    return _ORDER_REF.sub(lambda m: 'ORD-' + m[1], text)


# Negation must govern the action, not a different verb such as remember,
# know, find or like. Allow common request/permission phrases without an
# arbitrary wildcard crossing clause boundaries.
_ACTION = r'(?:cancel(?:lation|ling|ing)?|refund(?:ing)?|return(?:ing)?|process(?:ing)?|issue|issuing|execute|executing)\b'
_PREFIX = r"(?:(?:don['’]?t|do not|never|no need to|not asking(?: you)? to|not (?:requesting|authorizing|authorising|going to)|not (?:want|need)(?: you)? to|stop|hold off(?: on)?|withdraw)\s+)"
_MODIFIERS = r"(?:(?:actually|ever|immediately|yet|please|just|automatically|want|need|wish|intend|allow|let|ask|tell|try|start|proceed|with|go|ahead|and|anyone|anybody|someone|them|him|her|it|you|to|a|an|the|my)\s+){0,6}"
NEGATED_ACTION = re.compile(r'\b' + _PREFIX + _MODIFIERS + _ACTION +
    r"|\b(?:keep (?:it|the (?:order|item|product))|changed my mind about (?:returning|cancelling|canceling)|no (?:refund|cancellation)(?:\s+(?:please|needed|required)|[.!?]|$))\b", re.I)
