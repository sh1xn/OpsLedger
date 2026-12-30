# OpsLedger v1.3 — Everyday conversation update

Apply on top of v1.2: stop Uvicorn, copy the ZIP contents into the existing OpsLedger folder, and replace files when prompted. No environment, DB, dependency, or frontend changes are necessary.

- Normalizes supplied order IDs, including lower-case IDs returned by the model, before strict schema validation. The order allowlist and database checks remain active.
- Adds conservative conversational intent repairs for explicit cancellation requests and product complaints; ambiguous defect reports lead to a read-only lookup and a specific follow-up question, not a refund approval. Any eventual refund still requires the existing eligibility and human-approval workflow.
- Improves direct answers about getting the full payment back and pre-shipment cancellation. Uses documented rules and inline citations. Simplifies eligible refund proposal language without modifying amounts or rules.
- The planner still uses the configured LLM; the answer composer uses verified facts and deterministic logic. Language patterns are limited, not universal multilingual support. Replies remain in English. No additional LLM calls are introduced.
- Adds 13 regression cases, including deliberately misclassified mocked LLM replies and safeguards for negation and malicious notes.

Run `python run_evals.py` for the complete offline/mocked suite (93 cases). Run the strict live core suite using `EVAL_LIVE_LLM=1` as before; it still covers the original 15 mandatory cases. The new regression tests do not contact the live provider. Verify the informal prompts with the actual model manually before deployment. The 93-case run in `conversation-grouped-run.txt` does not establish live provider performance.

No changes to the candidate-authored post-mortem or existing README. Update your README with measured results after verifying locally.
