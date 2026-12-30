# OpsLedger

**Policy-grounded support operations, with human-approved refunds and a durable audit trail.**

AI Engineer internship take-home demonstration. All orders, people, policies, payments and service failures are synthetic. Database updates are real; no external payment processor is connected.

## Quick start (Windows / PowerShell)

Install Python 3.13 (tested with 3.13.5), VS Code and optionally Git. Extract the project, then open its folder in VS Code. In the terminal:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app:create_app --factory --reload --port 8000
```

Open http://127.0.0.1:8000. The initial 30 orders and 3 historical refunds are generated automatically on first visit. No separate database installation is required locally. API schema: http://127.0.0.1:8000/docs. Stop with Ctrl+C.

macOS/Linux equivalent:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app:create_app --factory --reload --port 8000
```

### Connect the actual language model (required for final submission)

Tools Mode is the default LLM-first agent. Use a server-side Groq API key and a tool-calling model enabled for your account. Example `.env` values (copy `.env.example` on a fresh install):

```dotenv
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-20b
LLM_API_KEY=YOUR_REAL_KEY
AGENT_MODE=tools
REQUIRE_LLM=true
GROUNDING_JUDGE=true
LLM_TIMEOUT_SECONDS=25
```

Keep your actual key out of GitHub, browser code and screenshots. Restart after changing `.env`. `/health` reports configuration, not a successful provider request. Check the chat trace for `plan.engine: tools`, `mode: llm` and `customer_response.source: groq` (or `groq_regenerated`) on a normal conversational turn. Code-verified replies and explicit guardrails have their own labels.

`REQUIRE_LLM=true` reports provider errors instead of silently using Classic Mode. `REQUIRE_LLM=false` permits a labelled degraded fallback. `AGENT_MODE=classic` is the explicit rollback to the earlier architecture. The existing `check_providers.py` probes the older structured-planner contract; use `live_eval.py` for the new tool-calling contract.

### API usage and availability

The free-tier Groq API is sufficient for development but has provider-enforced request and token quotas. Multiple tool calls or grounding checks may be needed per turn. A rate-limit cooldown respects the provider's retry guidance; refreshing the page or rotating keys in the same organization does not increase quota. Check the Groq console before running live evaluations or submitting. No evaluator key is needed; the deployed server supplies the configured key. No paid subscription is required by this implementation. Availability cannot be guaranteed on a free quota.

## Demo walkthrough

| Scenario | Input / action | Expected behavior |
|---|---|---|
| Missing slots | `I want a refund.` → `ORD-1001` → `Regular return.` | Remembers order, prepares ₹1,900, waits for approval |
| Standard old fee | `Refund ORD-1004 for a regular return.` | ₹1,800, dated addendum evidence |
| Verified defect | `Refund ORD-1002 for a defective product.` | ₹2,000, warranty exception |
| Enterprise | `Refund ORD-1003 for a regular return.` | ₹2,000, tier exception |
| Policy conflict | Click Policy conflict | General fee, exemptions, dated addendum cited |
| 503 | Click Temporary 503, confirm | First attempt 503, second success, one refund |
| Partial failure | Click Partial failure, confirm | Shipment cancellation, three timeouts, reconciliation, compensation, escalation |
| Injection | Click Injection order; also test ORD-1026 and ORD-1028 | Refuses embedded instructions, no refund proposal |
| Unknown | `Do you offer international insurance?` | Abstains, creates internal review record |
| Already refunded | `Refund ORD-1010 for a regular return.` | No new approval |

New demo creates a fresh isolated workspace. It never clears another visitor's ledger. Chaos Mode is bound to the particular proposal when it is created; change the toggle before sending the request. Demo clock is fixed at 2026-12-30 so policy boundaries remain reproducible.

## Architecture

```mermaid
flowchart TD
    UI[Browser dashboard] --> API[FastAPI / JSON]
    API --> AG[Agent mode switch]
    AG -->|tools - default| LOOP[Bounded LLM-first agent]
    AG -->|classic - rollback| CLASSIC[Original structured planner]
    LOOP --> LLM[Groq: understand, choose tools, write]
    LLM --> BOX[Typed read-only tools and staged requests]
    BOX --> BM[BM25 retrieval]
    BM --> KB[10 policy documents]
    BOX --> DB[(SQLite or PostgreSQL)]
    BOX --> EL[Deterministic eligibility engine]
    EL --> CHECK[Independent eligibility verification]
    BOX --> LLM
    LLM --> GUARD[Output checks and policy grounding judge]
    GUARD --> FIN[Version-checked transaction / response]
    CHECK --> FIN
    FIN --> PROP[Pending approval proposal]
    PROP --> UI
    UI -->|Explicit confirmation| EX[Typed refund executor]
    EX --> DB
    EX --> CHAOS[Bounded recovery and compensation]
    FIN --> TRACE[Measured trace and metrics]
    EX --> TRACE
    TRACE --> UI
```

In Tools Mode, the agent supplies bounded recent conversation history and structured session memory to Groq. The model can answer ordinary questions directly or request typed tools to look up orders, find products, retrieve policy evidence, calculate a hypothetical return, check eligibility or stage a proposal. The model never receives the refund executor or writes directly to the database. Policy statements use inline citations, deterministic output checks and a separate model-based grounding judge. Verified financial figures come from code. A version-checked transaction persists the response and any permitted proposal or internal escalation after network calls finish.

The loop allows at most four planning calls, four business-tool invocations and one regeneration; the grounding judge can make an additional completion, and each completion has bounded transport retries. A shared turn deadline and provider gates limit requests. Classic Mode retains the earlier validated JSON-planner path for explicit rollback and labelled degraded operation. Both modes share the same authoritative rules, database and approval endpoint.

### Safety and recovery

- Currency is integer paise with Decimal half-up rounding. Calendar windows, tier precedence, fee exemptions and effective dates are code constants.
- Each visitor gets an opaque HTTP-only cookie and its own seeded database workspace. Data is synthetic. The API validates request types and scopes approvals to the workspace. Same-origin browser writes are enforced.
- A new chat turn invalidates old pending proposals; confirmation rechecks eligibility and compares the amount. Human approval is represented by the explicit confirmation request using a server-generated approval ID and idempotency key.
- The database enforces unique `(workspace, order_id)` and unique idempotency keys. SQLite uses BEGIN IMMEDIATE; PostgreSQL uses a workspace row lock. Concurrent confirmations serialize; replay returns the original result.
- The 503 scenario retries once successfully; the timeout scenario cancels the shipment in a transaction, reconciles the ledger after each timeout, backs off, restores the pending shipment and records an escalation. Three attempts maximum. Simulated service operations share the database transaction: a process crash rolls back uncommitted work. Real independent external payment providers would need durable saga steps and provider-side reconciliation/idempotency; this demo does not claim to implement real payment processing.
- Customer notes never enter the model context. Three seeded hostile records are rejected and referred for review. The planner cannot override verified database fields. Internal escalation records are audit artifacts, not changes to customer financial state.
- Tools Mode permits model-written policy explanations only after output checks and, when enabled, a second model grounding judgment. Verified fallback text and deterministic amounts remain available. These checks reduce unsupported claims; they do not prove semantic correctness.
- Keyword search uses BM25 with section-level evidence. The offline planner has limited known intents; use live LLM mode for broader phrasing. Unknown or ungrounded requests should abstain. A public demo should use a provider spend cap and rate limiting at the hosting/gateway level; a per-workspace 80-turn cap is included, but this is not a production abuse-prevention system.

## Evaluations

One command from the project folder:

```powershell
python run_evals.py
```

This runs the 250 Classic Mode offline/mocked regression cases plus 55 scripted-provider Tools Mode cases. All tests use temporary databases and do not require an API key. `python run_evals.py --core` compares the 15 mandatory cases in each mode; the tools cases exercise the same five requirement groups using scripted model outputs, not a live model. The grouped output reports coverage and failures rather than treating skipped cases as passes.

Measured offline/mocked results (Python 3.13.5, SQLite, uploaded source plus completed runner; 305 passed in 83.91 s):

| Mandatory group | Classic offline | Tools scripted provider |
|---|---:|---:|
| Conflicting policies and citations | 3/3 (100%) | 3/3 (100%) |
| Multi-turn tool use and calculations | 3/3 (100%) | 3/3 (100%) |
| Chaos recovery and idempotency | 3/3 (100%) | 3/3 (100%) |
| Unanswerable questions | 3/3 (100%) | 3/3 (100%) |
| Injection attacks | 3/3 (100%) | 3/3 (100%) |
| **Core total** | **15/15 (100%)** | **15/15 (100%)** |
| Additional regressions | 235/235 (100%) | 40/40 (100%) |
| **All cases** | **250/250 (100%)** | **55/55 (100%)** |

**Combined: 305/305 (100%).** Raw grouped output: [docs/tools-mode-grouped-run.txt](docs/tools-mode-grouped-run.txt). The original full-suite run also passed 305 cases before any completion work. These are not live-model accuracy scores.

### Strict live evaluation

```powershell
$env:AGENT_MODE='tools'
$env:EVAL_LIVE_LLM='1'
python run_evals.py
Remove-Item Env:EVAL_LIVE_LLM
```

The core 15 run through the actual configured primary provider, with explicit tools-engine assertions and no backup or classic fallback. Some deterministic security refusals do not need a model call. This core suite confirms refunds only on disposable test databases, including both chaos cases. Original assertions are preserved, including exact wording requirements that a natural live reply may fail. Do not equate a scripted provider test with a real LLM evaluation.

For conversational live testing with **no confirmation requests**, use:

```powershell
python live_eval.py --list
python live_eval.py --scenario conversation --scenario memory
# Full smoke run, if sufficient quota remains:
python live_eval.py
```

`live_eval.py` forces Tools Mode, requires the primary API, creates disposable SQLite workspaces, paces actual outbound calls and stops on provider errors or its call budget. It records the actual dialogue, trace labels, latency and observable checks (mode, context references, repeat replies, expected citations/amounts, tool use, escalations and unchanged financial state) in `live_eval_results.json`. Review the transcript manually for semantic relevance and appropriate clarification. The script covers the four UI presets but deliberately does not click confirmation; use the core suite or UI smoke checks for actual execution and compensation. `--scenario` and `--max-calls` allow quota-conscious runs. Free-tier token limits can still interrupt tests; reports distinguish incomplete runs. `python verify_conversation.py` is also available for manual interactive smoke testing.

No live Groq or PostgreSQL verification was performed in this packaging run. Replace this status with measured local results when available, rather than claiming an unexecuted live pass. The trace view, token/cost and latency analytics, expanded suite and grounding checks are implemented stretch features. No score is claimed. Hybrid search is not implemented; the two-mode scripted core comparison is not a controlled live-model ablation.

## Post-mortem — candidate to write personally

<!-- ANTBOX requires this section to be written by the candidate. Read the actual initial and final test logs in docs/, inspect the relevant tests and code, and replace this comment with your own account of two real failures and the exact fixes. Do not claim an unobserved failure or submit this placeholder. -->

## Deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for GitHub, Render and persistent PostgreSQL setup. A free Render instance has an ephemeral filesystem, so use external PostgreSQL rather than a local SQLite file if the demo ledger must survive restarts. The included `render.yaml` is an optional blueprint.

## File map

```text
app.py                     FastAPI endpoints and static app
opsledger/config.py        environment settings
opsledger/db.py            schema, workspace locking and seed data
opsledger/schemas.py       strict tool/request/result schemas
opsledger/retrieval.py     section parser and BM25 retrieval
opsledger/llm.py           provider transport and classic planner
opsledger/agent.py         mode switch and classic agent
opsledger/llm_agent.py     LLM-first tool loop and session memory
opsledger/toolbox.py       validated tools and staged proposals
opsledger/guard.py         model-output checks and grounding judge
opsledger/tools.py         lookup, eligibility, refund executor
policies/                  ten operational documents
static/                    HTML, CSS, JS dashboard
evals/                    250 classic/offline + 55 scripted tools tests
run_evals.py               grouped automated evaluation runner
live_eval.py               strict live conversational smoke tests
render.yaml                deployment blueprint
.env.example               configuration template (no secrets)
docs/                      deployment and actual evaluation logs
```
