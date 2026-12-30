# Payment and Refund Processing
## PAY-1 | Approval and duplicate prevention
A refund or cancellation requires explicit human confirmation. Each approval has an idempotency key; repeated requests return the original result. The database allows only one refund per order.
## PAY-2 | Settlement
Refunds are recorded in the operations ledger immediately after successful execution. External bank settlement timing is not specified by this policy.
