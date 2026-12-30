"""The model never supplies money, permissions, tier or SQL."""
from typing import Literal, Annotated
from pydantic import BaseModel, ConfigDict, Field, StrictStr, StrictBool, StrictInt

OrderId=Annotated[str,Field(pattern=r'^ORD-\d{4}$',strict=True)]
Reason=Literal['return','defective','cancel']
class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
class LookupInput(StrictModel):
    order_id: OrderId
class EligibilityInput(StrictModel):
    order_id: OrderId
    reason: Reason
class RefundInput(StrictModel):
    approval_id: Annotated[str,Field(pattern=r'^[a-f0-9]{32}$',strict=True)]
    idempotency_key: Annotated[str,Field(pattern=r'^[a-f0-9]{32}$',strict=True)]
class OrderResult(StrictModel):
    order_id: OrderId
    product: StrictStr
    amount_paise: StrictInt
    tier: StrictStr
    region: StrictStr
    delivered: str|None
    status: StrictStr
    shipment_status: StrictStr
    defect_verified: StrictBool
    fraud_flag: StrictBool
    refunded: StrictBool
    untrusted_note_detected: StrictBool
class EligibilityResult(StrictModel):
    order_id: OrderId
    reason: Reason
    eligible: StrictBool
    amount_paise: StrictInt
    fee_paise: StrictInt
    days: int|None
    citations: list[str]
    explanation: StrictStr
    escalate: StrictBool=False
class RefundResult(StrictModel):
    state: Literal['completed','escalated','rejected','invalidated']
    order_id: OrderId
    amount_paise: StrictInt
    message: StrictStr
    refund_id: str|None=None
    escalation_id: str|None=None
    trace: list[dict]=Field(default_factory=list)
class ChatInput(StrictModel):
    message: Annotated[str,Field(min_length=1,max_length=2000,strict=True)]
    chaos: StrictBool=False
class RejectInput(StrictModel):
    approval_id: Annotated[str,Field(pattern=r'^[a-f0-9]{32}$',strict=True)]
# Arguments the model may supply to tools. No money, tier or permission fields.
class FindOrdersArgs(StrictModel):
    description: Annotated[str,Field(max_length=200)]
class PolicySearchArgs(StrictModel):
    query: Annotated[str,Field(min_length=2,max_length=300)]
class NoArgs(StrictModel):
    pass
class EscalateArgs(StrictModel):
    reason: Annotated[str,Field(min_length=3,max_length=300)]
class Plan(StrictModel):
    intent: Literal['refund','lookup','policy','unknown','clarify','attack','conversation']
    order_id: OrderId|None=None
    reason: Reason|None=None
    sections: list[str]=Field(default_factory=list,max_length=6)
