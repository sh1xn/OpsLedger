# OpsLedger v2.6 — Contextual follow-ups

Install over v2.5. Stop the server, merge the ZIP into the directory containing app.py, and replace matching files. No .env, UI, policy, database or dependency changes. Start a new demo session for testing.

## Root cause and changes
A faulty-product lookup saved the order ID and defective reason, but never recorded that it had offered a choice between checking refund eligibility and explaining warranty options. Short acknowledgments were classified as generic clarification. The new `complaint_options` pending slot and `followups.py` resolve acknowledgments, choices, uncertainty and declines against the previous support question. Missing-ID/product/reason prompts also retain their context. An unrelated conversational response suspends immediate follow-up resolution. The model receives the pending question and route, and validated model-authored wording can express the question in its own words. Targeted backend wording is retained as a safe fallback if the draft is generic or unsafe.

A bare yes to two alternatives does not choose either; a numbered choice selects the corresponding displayed option. Checking eligibility and explaining warranty are read-only, including a request for both. An explicit request to initiate a refund still follows the existing backend eligibility checks and human confirmation. A typed acknowledgment never executes a refund. Real negations and attack routes take precedence. Existing v2.5 sessions with an outstanding complaint question can recover their pending slot.

## Verification
Run `python run_evals.py` from the project root for the full offline/mocked suite. The 15 core live cases remain available with `EVAL_LIVE_LLM=1`. This update was tested using SQLite and mocked providers; live Groq wording and deployment are not verified by these tests. See followup-evaluation.txt for the actual batch results. No model training or fine-tuning was performed.

Try a new demo: `My keyboard is broken, ORD-1002.` → `yes` → `both`. Expect a targeted choice after yes, then read-only eligibility plus warranty information, with no refund or approval. Repeat with `first one` / `second one` in separate fresh demos. To request an operation explicitly, use `I want a refund.` and use the confirmation popup if eligible.
