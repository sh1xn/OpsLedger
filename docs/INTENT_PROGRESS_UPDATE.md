# Intent and conversation progress patch (v2.2)

Apply to the v2.0 backend with v2.1 Glass UI. Extract the ZIP contents into the project directory containing app.py. Only three Python implementation files, the evaluation runner, one new test module, and this documentation/evaluation log are included. Do not replace static/, .env, opsledger.db or your README.

## Observed failure and fix

The previous backend reproduced the user's clarification loop when the remote planner returned `clarify` for `i want to return my order`, `return`, and `ORD-1001`. This was reproduced with a mocked HTTP response, not live Groq. Previously, explicit action repair depended largely on an order ID being present. Now narrow lexical signals recover clear refund/return/cancel/lookup requests and explicit order-ID or reason continuations. The LLM remains the general intent planner. Missing slots are recorded in workspace state; providing an ID does not erase the previously established request. Clear cancellation retains the cancel reason. A return request alone does not imply a verified defect or a regular return; if the reason is absent, ask for it. A complaint without a refund request stays read-only. Existing security, policy and read-only estimate paths have priority. The same approval, eligibility, financial verification, and idempotency safeguards remain in effect.

The execution trace records corrected intents when the lexical/slot repair changes the model output. The heuristic is intentionally conservative; it is not full multilingual or unrestricted natural-language understanding. Ambiguous requests and unsupported questions can still need clarification or escalation. No UI/API contract changes are necessary.

## Verify

`python run_evals.py` runs the original suite plus new mocked misclassification and slot-progress cases. To run only the added tests: `python -m pytest -q evals/test_intent_progress.py`. Live Groq testing requires your private configured key; use the existing strict live core evaluation command and try the reported sequence in a fresh demo. Do not claim mocked results as live API results.
