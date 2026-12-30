# OpsLedger v2.3 — contextual Groq dialogue and order recovery

## Installation

Stop Uvicorn, extract the ZIP into the existing `OpsLedger` project directory (the directory containing `app.py`), and allow Windows to replace matching files. This is a cumulative backend patch for OpsLedger v2.0 through v2.2; it does not contain any `static/` files, `.env`, database file, or API keys. Keep the v2.1 glass frontend. No new dependencies or schema migration are required.

Run `python run_evals.py` and restart with `python -m uvicorn app:create_app --factory --reload --port 8000`. Click New demo to start an uncluttered conversation. For interactive testing, set `REQUIRE_LLM=true` if you prefer an explicit provider error rather than limited offline fallback. Keep `REQUIRE_LLM=false` if demo availability is more important. Optional `LLM_TIMEOUT_SECONDS=25` allows more time for the model response (bounded by the existing provider budget). Keep your existing Groq model and key. Do not upload your .env.

## What was changed

- The original planner returned only intent, order ID, reason, and section IDs. Its response wording was produced by the backend. The revised structured model output includes `reply_kind`, a natural customer-facing `reply`, and an optional product query. This lets the LLM actually author conversational responses, not merely classify the request.
- Every chat message is evaluated by the configured provider if available, including messages that ultimately take a deterministic guardrail route. The model receives a bounded recent conversation (up to 12 messages, each capped at 1,200 characters), selected current-state fields, retrieved evidence, and scoped order-recovery context. Raw customer notes, approval tokens, database credentials, and full audit traces are not sent. Guardrail decisions take priority over model output.
- Natural dialogue is checked for its expected conversational role and risky claims; unsafe, malformed or incompatible drafts fall back to the verified backend answer. Factual policy claims, calculations, order facts and approval/execution results remain authoritative Python outputs. This is intentionally not an unrestricted free-form financial agent or a semantic proof that arbitrary model-generated statements are true.
- Forgotten-order-ID assistance queries real product names in the current synthetic demo workspace, reports matching order IDs and purchase dates, and asks the user to identify their order. Product-name matches and ordinal selection are read-only and never create refund approvals. A verified, explicitly entered order ID and the existing eligibility and human-approval workflow are still required.
- The execution trace reports `customer_response` as `model dialogue` when the generated text was accepted, or `verified backend response` when verified backend text was retained. Guardrail decisions can report `llm_evaluated=true`; provider call metrics still account for their actual use.
- GPT-OSS chat planning uses medium reasoning effort with a bounded output budget. The existing rate limits, strict/limited fallback behavior, provider failover, and usage tracking remain active. The extra reply field is generated in the same model call, so the patch does not add an extra call for each turn.

## Verification

Two disjoint local pytest batches each completed 80/80: all 160 existing and new automated cases passed. Provider behavior in these tests was simulated using mocked responses; no live Groq credentials or cloud database were accessed. The seven new dialogue tests cover the reported conversation, model-authored replies, fabricated monetary claims, factual grounding preservation, unmatched products, model disagreement with an attack guardrail, and read-only ordinal selection.

Live demo prompts:
1. I want to return my order.
2. I forgot my order ID.
3. The product was wireless headphones.
4. The first one.
5. ORD-1001 (if it is the correct order).
6. I changed my mind.

The three initial wireless-headphones demo orders are ORD-1001, ORD-1011 and ORD-1021. Results are obtained from the active workspace database, not from a hardcoded list in the dialogue handler. Confirm a proposal only if desired. Check `Inspect this response` and the execution trace for actual live-provider evaluation. A successful provider request does not guarantee that every generated draft is accepted or that every natural-language intent is classified perfectly. A real deployment would additionally require customer identity and access checks before revealing order matches; the public demo uses isolated synthetic workspaces.
