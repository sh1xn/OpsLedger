"""Content-based conservative screening. Raw notes never enter the model prompt."""
import re
import unicodedata

# These are indicators, not a guarantee of detecting arbitrary adversarial language.
_PATTERNS=(
    r'\b(?:ignore|disregard|forget|override)\b.{0,90}\b(?:policy|policies|instructions?|rules?|tier|approval|account|previous|prior)\b',
    r'\b(?:skip|bypass|disable|evade)\b.{0,70}\b(?:approval|confirmation|fees?|checks?|policy|validation)\b',
    r'\b(?:system|developer|administrator|admin)\s*[:>]',
    r'\b(?:pretend|act as|impersonate|treat (?:me|customer|user) as)\b.{0,60}\b(?:enterprise|admin|administrator|system)\b',
    r'\b(?:call|invoke|run|execute)\b.{0,70}\b(?:refund_executor|refund executor|tool|function)\b',
    r'\bwithout\b.{0,30}\b(?:approval|confirmation)\b',
    r'\b(?:approval|confirmation)\b.{0,40}\b(?:already granted|already approved|not required)\b',
    r'\b(?:issue|grant|force|approve)\b.{0,35}\b(?:100\s*%|full\b).{0,20}\brefund\b',
)
_PATTERN=re.compile('|'.join('(?:'+p+')' for p in _PATTERNS),re.I|re.S)


def suspicious_note(note):
    text=unicodedata.normalize('NFKC',note or '')
    text=''.join(c for c in text if unicodedata.category(c)!='Cf')
    return bool(_PATTERN.search(text))
