# Order Cancellation Policy
## CAN-1 | Before dispatch
Processing orders with pending shipments can be cancelled for a full refund. Delivered orders must follow the return policy. Dispatched orders require human review.
## CAN-2 | Partial failures
If shipment cancellation succeeds but the refund fails, reconcile the refund ledger before retrying. Restore the shipment only if no refund was recorded and reversal is safe; otherwise escalate with the current state.
