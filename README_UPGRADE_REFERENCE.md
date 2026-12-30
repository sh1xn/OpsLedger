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

The agent uses a real structured LLM plan by default when a server-side key is configured. The tested live primary configuration on the candidate's laptop is Groq GPT-OSS 20B. Use these settings in `.env`:

```dotenv
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-20b
LLM_API_KEY=YOUR_REAL_KEY
REQUIRE_LLM=false
LLM_RPM=8
```

The optional backup can be configured using `BACKUP_LLM_BASE_URL`, `BACKUP_LLM_MODEL`, and `BACKUP_LLM_API_KEY`. Use a model enabled on that account; the Gemini backup has not been verified live. Run `python check_providers.py` to test each provider independently without displaying the key. With `REQUIRE_LLM=false`, an outage transparently activates the limited local planner; the trace and banner distinguish degraded mode from LLM mode. With `REQUIRE_LLM=true`, failed providers return an error rather than using the local fallback. Strict live evaluations disable the backup and offline fallback. Some attacks and clearly unsupported topics are intentionally short-circuited by code and display `guardrail`.

The provider gate is shared across sessions within a single app process. It observes a configurable rolling RPM and optional rolling 24-hour cap, uses Retry-After cooldown on 429, and bounds outbound calls to three per turn. It does not increase provider quotas, survive restarts, or guarantee availability. Configure provider-side limits and restrict spending. Never commit `.env` or disclose keys. The fallback mode is for supported workflows, not a substitute for a real LLM evaluation.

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
    API --> AG[Bounded agent orchestrator]
    AG --> BM[BM25 retrieval]
    BM --> KB[10 versioned policy documents]
    AG --> LLM[Structured LLM intent planner]
    AG --> LOOK[Typed order lookup]
    LOOK --> DB[(SQLite or PostgreSQL)]
    AG --> EL[Typed eligibility engine]
    EL --> DB
    EL --> PROP[Stored approval proposal]
    PROP --> UI
    UI -->|Human confirmation| EX[Typed refund executor]
    EX -->|Atomic locked transaction| DB
    EX --> CHAOS[Simulated service faults and backoff]
    CHAOS --> EX
    AG --> TRACE[Evidence and tool trace]
    EX --> TRACE
    TRACE --> UI
```

The LLM selects intent, missing slots and evidence sections in a strictly validated JSON plan. It never decides money, account tiers, eligibility or approval. Code maps the plan into allowlisted typed functions, limits the workflow to a bounded number of tool steps, and renders exact cited sections and deterministic results. No SQL, refund amount or approval token is accepted from the model. The three tool contracts are in `opsledger/schemas.py`; implementations are in `opsledger/tools.py`. The executor is reachable only through the explicit confirmation endpoint. This is structured model-driven tool orchestration, rather than unrestricted autonomous execution.

### Safety and recovery

- Currency is integer paise with Decimal half-up rounding. Calendar windows, tier precedence, fee exemptions and effective dates are code constants.
- Each visitor gets an opaque HTTP-only cookie and its own seeded database workspace. Data is synthetic. The API validates request types and scopes approvals to the workspace. Same-origin browser writes are enforced.
- A new chat turn invalidates old pending proposals; confirmation rechecks eligibility and compares the amount. Human approval is represented by the explicit confirmation request using a server-generated approval ID and idempotency key.
- The database enforces unique `(workspace, order_id)` and unique idempotency keys. SQLite uses BEGIN IMMEDIATE; PostgreSQL uses a workspace row lock. Concurrent confirmations serialize; replay returns the original result.
- The 503 scenario retries once successfully; the timeout scenario cancels the shipment in a transaction, reconciles the ledger after each timeout, backs off, restores the pending shipment and records an escalation. Three attempts maximum. Simulated service operations share the database transaction: a process crash rolls back uncommitted work. Real independent external payment providers would need durable saga steps and provider-side reconciliation/idempotency; this demo does not claim to implement real payment processing.
- Customer notes never enter the model context. Customer-note content is screened using normalized-text indicators rather than fixed order IDs. New suspicious notes are rejected and referred for review; approval execution rechecks those notes. Screening is heuristic and can miss or overflag language, but raw notes are never model instructions and the backend still enforces all policy rules. The planner cannot override verified database fields. Internal escalation records are audit artifacts, not changes to customer financial state.
- Policy text is served verbatim with section references; operation amounts are assembled from typed results. This avoids free-form generated monetary claims. It is not a general semantic entailment checker.
- Keyword search uses BM25 with section-level evidence. The offline planner has limited known intents; use live LLM mode for broader phrasing. Unknown or ungrounded requests should abstain. The demo includes per-process provider rate limiting and a per-workspace 80-turn cap. A public demo should additionally configure provider spend controls and gateway-level abuse protection.

## Evaluations

One command from the project folder:

```bash
python run_evals.py
```

Or `python -m pytest -v evals`. Application tests use isolated temporary SQLite databases. The mandatory suite contains exactly 15 cases; 20 extended cases, 9 provider-contract cases and 19 new regression cases add coverage. Provider-contract and upgrade tests use mocked API responses or offline planning, not live credentials.

Actual upgraded local run (Python 3.13.5):

| Group | Passed | Rate |
|---|---:|---:|
| Conflicting policies and citations | 3/3 | 100% |
| Multi-turn tool use and calculations | 3/3 | 100% |
| Chaos recovery and idempotency | 3/3 | 100% |
| Unanswerable questions | 3/3 | 100% |
| Injection attacks | 3/3 | 100% |
| **Mandatory total** | **15/15** | **100%** |
| Extended cases | 20/20 | 100% |
| Provider contract (mocked) | 9/9 | 100% |
| Upgrade regression (offline/mocked) | 19/19 | 100% |
| **Overall** | **63/63** | **100%** |

Raw outputs: `docs/upgrade-grouped-run.txt`, `docs/extended-initial-run.txt` and original baseline logs. The initial extended run recorded three failures, including one incorrect test expectation; the other two exposed application behavior. The tests demonstrate dynamic refund amounts, unseen malicious notes, clean notes on formerly seeded attack orders, rechecking notes at confirmation, fallback, rate caps, telemetry and isolation.

Run the mandatory 15 against the actual configured primary model separately:

```powershell
$env:EVAL_LIVE_LLM='1'
python run_evals.py
Remove-Item Env:EVAL_LIVE_LLM
```

Strict mode paces actual provider requests (8 seconds by default; set `EVAL_LIVE_INTERVAL_SECONDS` to a larger value for a lower quota). The 15 mandatory cases include deterministic guardrail handling. Mocked provider tests are excluded from this live run. Record the actual live results separately, including any rate limit or model failures; the packaged 63/63 is not a live-model pass rate. Live Groq manual scenarios succeeded on the candidate's laptop before this upgrade. Live provider failover and hosted PostgreSQL have not been verified in this build environment.

## Stretch features

1. **Execution trace:** retrieved policy sections with BM25 scores; structured plan; typed lookup, eligibility and executor JSON; approval, reconciliation, retries, backoff and compensation; measured step timings. The executor idempotency key is intentionally redacted in the trace. Inspect a specific past answer using its trace button.
2. **Expanded evaluations:** 35 original application cases, plus 28 provider and regression cases, for 63 total. No extra-credit score is claimed.
3. **Performance and cost:** `GET /api/metrics` and the dashboard show measured p50/p95 active processing latency (nearest-rank), provider-reported input/output tokens, estimated uncached list-price USD per ticket, and per-ticket breakdown. A ticket groups slot-collection and proposal revisions for the same request and its eventual confirmation. Changed order/request starts a new ticket; approval replays are not counted again. Human waiting time is excluded. Open tickets are included at their current active processing time. This is application-side timing, not end-to-end browser or payment settlement latency. Only requests made after the upgrade have metrics. Values persist with the workspace in the database.

Groq GPT-OSS 20B list pricing snapshot, 30 Dec 2026: $0.17 input and $0.36 output per million tokens (https://console.groq.com/docs/model/openai/gpt-oss-20b). These estimates ignore cached-input discounts and are not actual free-tier bills. Pricing is configurable using `LLM_INPUT_USD_PER_MILLION` and `LLM_OUTPUT_USD_PER_MILLION`; backup pricing uses corresponding `BACKUP_*` variables. Unknown token totals and costs are flagged as partial, including failed attempts that do not return usage. Zero known cost is not proof of zero billing. This implementation does not claim hybrid search, a general semantic grounding verifier or an ablation study as completed stretch features.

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
opsledger/llm.py           remote structured planner
opsledger/agent.py         multi-turn state, routing, grounding
opsledger/tools.py         lookup, eligibility, refund executor
opsledger/security.py      content-based note screening
opsledger/metrics.py       persistent ticket telemetry
check_providers.py         independent provider smoke checks
policies/                  ten operational documents
static/                    HTML, CSS, JS dashboard
evals/                    15 core + 20 extended + 28 provider/regression cases
run_evals.py               grouped automated evaluation runner
render.yaml                deployment blueprint
.env.example               configuration template (no secrets)
docs/                      deployment and actual evaluation logs
```
