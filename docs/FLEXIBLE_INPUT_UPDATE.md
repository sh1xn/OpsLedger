# OpsLedger v2.5 — Flexible input and contextual selection

Apply on top of v2.4. Stop Uvicorn, extract the ZIP into the folder containing app.py, then run `python run_evals.py` and restart. Start a new demo. No new dependencies or .env changes.

- Explicit order references are normalized to ORD-#### before planning and validation (case, spaces and missing hyphens). Digits are never guessed or corrected.
- Product search ranks exact compact names, significant exact tokens, and bounded approximate name matches against the current workspace catalogue. Spelling tolerance is heuristic and ambiguous matches remain read-only.
- Numeric and spelled-out ordinal references use the last displayed candidate list. The user must still supply the candidate ID; an out-of-range selection preserves the list.
- Stop-command negation is scoped to the action, not unrelated verbs such as remembering a reference. Genuine prohibitions still prevent proposals. Ordinary unrelated conversations can use Groq when they contain a stop verb but no business context or pending workflow.
- The planner prompt explains these semantics. All financial decisions, grounding and confirmation remain backend-enforced.

## Validation
212/212 tests passed in three separate local pytest batches (80 + 80 + 52). Includes 29 new flexible-input tests. Provider outputs were mocked; live Groq and PostgreSQL were not tested. The initial combined runner reached 175 dots before the environment timed out, so complete results come from the three successful batches.

Test unfamiliar descriptions and IDs with your configured Groq instance before deployment. The verifier does not guarantee unrestricted natural-language understanding or zero future errors.
