# Contextual policy-answer upgrade (v1.2)

## Installation

Stop Uvicorn. Copy the contents of the upgrade archive into the existing `OpsLedger` project directory (the directory containing `app.py`), merging folders and replacing the matching files. The archive intentionally excludes `.env`, database files, README.md, virtual environments and the static UI. No new dependencies, environment variables or database migrations are necessary.

Run from the project directory:

```powershell
python run_evals.py
python -m uvicorn app:create_app --factory --reload --port 8000
```

Reload the page. To avoid consuming or invalidating old demo approvals during testing, use a fresh browser demo session.

## Changes

- `opsledger/llm.py`: clearer distinction between policy inquiries, hypothetical comparisons and operational requests; ranks evidence by relevance. Existing strict four-field JSON contract, provider fallback and request pacing preserved.
- `opsledger/agent.py`: corrects mistaken action intent for identifiable policy questions, calls the new answer composer, protects multiple-order requests by asking for one order at a time, handles read-only quotes and withdrawal of pending requests. No change to the confirmation endpoint.
- `opsledger/policy_answers.py`: concise cited policy facts; extracts supported hypothetical delivery dates, elapsed days and INR amounts, applies the shared return rules, and asks for clarification when the scenario is ambiguous. The LLM selects evidence, not the financial decision. No unrestricted model-written policy assertions are accepted. This is a constrained answer composer, not a universal natural-language reasoner or a general semantic grounding verifier. Update its approved policy fact wording if the corresponding policy documents change.
- `opsledger/tools.py`: factors existing return date/rate/fee logic into a shared pure function used by actual orders and hypothetical calculations. Real orders still require database verification, an approval and idempotent execution. Hypotheticals never create refund proposals or change order/refund/shipment records; chat audit records and metrics still persist.
- `evals/test_contextual.py`: 17 new regression cases, including the three manually discovered issues, varied amounts and dates, unsupported currency, ambiguous/multi-order input, read-only quotes, and mocked LLM misclassification.
- `run_evals.py`: includes the new group in the offline/mocked suite. The strict live mode still runs the 15 required cases.

## Measured evaluation result

Python 3.13.5, local SQLite and mocked provider responses. See `contextual-grouped-run.txt` for the actual output.

| Group | Passed |
|---|---:|
| Mandatory five groups | 15/15 |
| Extended cases | 20/20 |
| Mocked provider contract | 9/9 |
| Upgrade regression | 19/19 |
| Contextual policy and quote regression | 17/17 |
| Overall | 80/80 |

The previous v1.1 live Groq result shown by the candidate was 15/15. This revision changes the planner prompt and policy response behavior; rerun live tests before claiming that the current revision passed them. No live API or hosted PostgreSQL test was performed in this build environment. Do not combine offline and live counts into one claimed pass rate.

## Live verification

```powershell
$env:EVAL_LIVE_LLM='1'
python -m pytest -q evals/test_contextual.py -k "verified_defect_contextual or two_delivery_dates or warranty_45_days"
Remove-Item Env:EVAL_LIVE_LLM
```

Then rerun the mandatory live group when quota permits:

```powershell
$env:EVAL_LIVE_LLM='1'
python run_evals.py
Remove-Item Env:EVAL_LIVE_LLM
```

Update your README with the new local and actual live results, separately. The required post-mortem remains yours to write. The manual screenshots showing policy repetition and the incorrect order-ID request are evidence of real defects in the prior revision. Do not claim that all possible complex questions are supported: the composer handles documented rule families and supported input formats, and ambiguous/unsupported cases should be clarified or escalated.
