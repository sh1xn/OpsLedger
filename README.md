<div align="center">

# OpsLedger

**AI-powered support operations. Grounded answers. Verified actions.**

An LLM-first e-commerce operations agent built for policy-aware customer support, multi-turn order assistance and recoverable, human-approved refund workflows.

[![Live demo](https://img.shields.io/badge/Live_Demo-OpsLedger-8155B0?style=for-the-badge)](https://opsledger-alpha.vercel.app/)
[![GitHub](https://img.shields.io/badge/Source-GitHub-24292f?style=for-the-badge&logo=github)](https://github.com/sh1xn/OpsLedger)
[![Health](https://img.shields.io/badge/API-Health_Check-8155B0?style=for-the-badge)](https://opsledger-alpha.vercel.app/health)

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-4169E1?logo=postgresql&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-GPT_OSS_20B-F55036)
![Vercel](https://img.shields.io/badge/Vercel-Deployment-000000?logo=vercel)

| 30 | 10 | 3 | 305/305 |
| :---: | :---: | :---: | :---: |
| Seeded orders per workspace | Policy documents | Core typed tools | Recorded offline / mocked tests passed |

*AntBox AI Engineer Intern take-home assignment · KIIT 2028 batch*

</div>

> **Demo notice:** All customer records, policies, order histories and payment faults are synthetic. The application performs actual database mutations after approval, but it never moves real money or contacts a real shipping service. The hosted demo uses a server-side LLM key; visitors do not need their own key.

## Contents

[Overview](#overview) · [Features](#features) · [Architecture](#architecture) · [Business rules](#business-rules) · [Demo scenarios](#demo-scenarios) · [Evaluations](#evaluations) · [Setup](#local-setup) · [Deployment](#deployment) · [Post-mortem](#post-mortem--candidate-authored) · [Limitations](#limitations)

## Overview

Customer support is not just a question-answering problem. Policies can disagree, a customer may change their request mid-conversation, and a refund can fail after another operation has already succeeded. An agent must distinguish a request for information from permission to act.

OpsLedger separates the language model from the authority to execute financial actions. Groq interprets conversational input, selects constrained tools and produces natural-language replies. The Python backend decides eligibility, computes money, checks evidence and authorizes changes only after explicit confirmation. A persistent ledger and trace make outcomes inspectable.

## Features

| Capability | Implementation |
| --- | --- |
| Policy-grounded assistance | BM25 retrieval over sectioned Markdown policies, inline document/section citations, unsupported-policy abstention and escalation |
| LLM-first dialogue | Groq tool calling, short-term history, structured session memory, follow-up questions and order-reference resolution |
| Flexible input | Normalization of explicitly supplied order IDs, product matching and selection from displayed candidates |
| Financial rule engine | Python-based eligibility, date boundaries, verified defect and account-tier exceptions, integer-paise calculations |
| Human-in-the-loop | Pending proposal, explicit approval/rejection, eligibility recheck and scoped idempotency key |
| Chaos Mode | Simulated temporary service failure, bounded retries, reconciliation, compensation and escalation |
| Injection protection | Screen untrusted notes outside model context; validate tool inputs and reject policy/authorization bypasses |
| Observability | Retrieved sections and scores, tool input/output, recovery events, timings, tokens, estimated USD cost and latency percentiles |
| Workspace isolation | Independent seeded demo workspaces, HTTP-only cookie and workspace-scoped records |

### Interface

A light, cream-and-purple dashboard with rounded glass-style panels, a conversational assistant, quick scenarios, a collapsible execution trace, and dedicated Ledger, Analytics and Policies views.

<!-- OPTIONAL: Add real screenshots from the deployed application here.
Create docs/images/ and use relative Markdown links, e.g.
![Assistant workspace](docs/images/assistant.png)
![Refund approval and trace](docs/images/refund.png)
![Orders and refunds ledger](docs/images/ledger.png)
![Analytics](docs/images/analytics.png)
Do not include screenshots containing API keys or connection strings. -->

## Architecture

### 1. System overview

```mermaid
flowchart TB
    U[Customer or evaluator] --> UI[Browser dashboard]
    UI --> API[FastAPI HTTP boundary]
    API --> M{Agent mode}
    M -->|tools - default| A[LLM-first orchestration]
    M -->|classic - rollback| C[Structured planner]
    A <--> G[Groq GPT-OSS 20B]
    A <--> T[Validated tool interface]
    C --> T
    T --> R[BM25 section retrieval]
    R --> P[10 policy documents]
    T --> D[(PostgreSQL / SQLite)]
    T --> E[Deterministic eligibility engine]
    E --> V[Independent eligibility check]
    A --> O[Reply validation and grounding judge]
    O --> S[Version-checked session transaction]
    V --> S
    S --> Q[Pending proposal or response]
    Q --> UI
    UI -->|Explicit confirmation| X[Refund executor]
    X --> D
    X --> F[Retry / reconcile / compensate]
    S --> L[Execution trace and metrics]
    X --> L
    L --> UI
    classDef purple fill:#eee5f7,stroke:#8155b0,color:#2b183d;
    classDef neutral fill:#f8f6f0,stroke:#aaa39a,color:#302d2a;
    class A,G,O,Q purple;
    class P,D,E,X neutral;
```

The model has no direct database-writing interface. The orchestration layer may stage a refund request, but financial execution is confined to the approval endpoint. Local SQLite and hosted PostgreSQL use the same application-level rules and schema.

### 2. Conversation and retrieval pipeline

```mermaid
flowchart LR
    I[Customer message] --> N[Normalize input and screen attacks]
    N --> H[Recent history and session memory]
    H --> G[Groq tool-calling loop]
    G --> K{Need evidence or order data?}
    K -->|Yes| T[Typed lookup or policy search]
    T --> G
    K -->|No| W[Compose response]
    W --> V{Validate relevant claims}
    V -->|Supported| A[Return reply with evidence]
    V -->|Needs repair| B[Bounded regeneration or verified wording]
    V -->|Unsupported company question| E[Abstain and escalate]
    B --> A
    A --> S[(Store dialogue and trace)]
    E --> S
    classDef purple fill:#eee5f7,stroke:#8155b0,color:#2b183d;
    class G,V,A purple;
```

Policy retrieval is section-based rather than a model fine-tuning step. Groq receives relevant material and tool results at runtime. Inline references are validated against available evidence; a separate model judgment can check policy statements when enabled. This is a layered safeguard, not a proof that every natural-language claim is correct.

Tools Mode has a four-call model loop, four business-tool invocations at most and one regeneration within the loop. Grounding may require an additional completion; transport retries are bounded separately. Recent conversation and structured memory retain the current goal, order, return reason, pending question and offered choices. A changed order invalidates stale assumptions.

### 3. Approval and refund sequence

```mermaid
sequenceDiagram
    actor U as Customer
    participant A as Agent / API
    participant E as Eligibility engine
    participant D as Database
    U->>A: Request return or cancellation
    A->>D: Retrieve order and account facts
    A->>E: Validate reason, dates, tier and amount
    E-->>A: Eligibility, exact amount and citations
    alt Eligible and authorized proposal
        A->>D: Save pending approval and idempotency key
        A-->>U: Display review and confirmation
        U->>A: Confirm approval
        A->>D: Lock workspace and verify approval
        A->>E: Recheck eligibility and amount
        alt Valid, not previously executed
            A->>D: Execute simulated operation and commit outcome
        else Replay of completed approval
            D-->>A: Previously recorded result
        else Invalid or stale request
            A-->>U: Block or escalate
        end
        A-->>U: Result and audit trace
    else Ineligible or review required
        A-->>U: Explain or escalate without issuing refund
    end
```

The three core operational tools are defined in `opsledger/tools.py` with Pydantic input and result schemas in `opsledger/schemas.py`.

| Core tool | Role | Mutation |
| --- | --- | --- |
| `order_lookup` | Read order, account, shipment, refund and screened-note facts | No |
| `eligibility_engine` | Determine eligibility, fees, amount and policy references | No |
| `refund_executor` | Apply a confirmed operation and return a recorded result | Yes; approval required |

Tools Mode exposes constrained helpers including `get_order`, `find_orders`, `search_policy`, `estimate_return`, `check_refund`, `propose_refund`, `escalate` and `respond`. The executor itself is not exposed to the LLM. Internal escalation records and pending proposals are not financial execution.

### 4. Fault-tolerant execution

```mermaid
flowchart TD
    A[Confirmed operation] --> B[Validate approval and financial invariants]
    B --> C{Simulated service outcome}
    C -->|Success| D[Commit one refund]
    C -->|Temporary 503| R[Bounded retry with backoff]
    R --> D
    C -->|Shipment cancelled and refund times out| T[Reconcile ledger and retry]
    T -->|Retry budget exhausted| S[Restore shipment state]
    S --> E[Record escalation]
    D --> L[Return persisted outcome and trace]
    E --> L
    classDef purple fill:#eee5f7,stroke:#8155b0,color:#2b183d;
    class D,E,L purple;
```

The 503 fixture recovers on its second attempt. The timeout fixture reconciles and retries up to three attempts, restores the shipment to pending when it cannot complete, then records the escalation. The simulated services share a database transaction; a production integration with independent payment and shipping systems would require durable distributed recovery steps.

### 5. Persistence and deployment

```mermaid
flowchart LR
    B[Browser] -->|HTTPS| V[Vercel - FastAPI]
    V -->|SQLAlchemy and psycopg| S[(Supabase PostgreSQL)]
    V -->|Server-side API key| G[Groq API]
    V --> P[Bundled policies and static assets]
    GH[GitHub main branch] -->|Deployment| V
    L[Local development] --> D[(SQLite)]
    classDef purple fill:#eee5f7,stroke:#8155b0,color:#2b183d;
    class V,G purple;
```

The database contains workspace, account, order, shipment, refund, approval and escalation records. Each workspace starts with 30 synthetic orders and three historical refunds. Unique order-refund and idempotency constraints, transaction locking, and rechecks protect against repeated execution. PostgreSQL is used for hosted persistence; SQLite is convenient for local and disposable evaluation runs.

## Business rules

The following rules belong to the synthetic demo policy set, not a real retailer. The demo date is fixed to **30 December 2026** for reproducibility.

| Condition | Rule | Section reference |
| --- | --- | --- |
| Return requested within 14 days of delivery | No restocking fee for an otherwise eligible return | `REST-1` |
| Day 15–30, delivery before 10 Dec 2026 | 10% fee for an ordinary eligible return | `REST-1`, `ADD-1` |
| Day 15–30, delivery on or after 10 Dec 2026 | 5% fee for an ordinary eligible return | `ADD-1` |
| Verified defect or Enterprise account | Fee exemption for an otherwise eligible return | `WAR-1`, `TIER-1` |
| Unverified defect claim | Human review before automatic defective-return approval | `WAR-1` |
| Beyond the 30-day return window | No automatic return refund; warranty review may be separate | `REF-1`, `WAR-2` |
| Processing order with pending shipment | Eligible cancellation can return the paid amount | `CAN-1`, `PAY-1` |
| Active fraud flag or hostile embedded instructions | Block automatic processing and escalate | `FRAUD-1`, `FRAUD-2` |
| Already refunded order | No additional refund | `REF-2`, `PAY-1` |

**Refund calculation:** `refund = paid amount − restocking fee`. For a ₹2,000 qualifying ordinary return at the revised 5% rate, the fee is ₹100 and the refund is ₹1,900. These calculations are performed in the backend with integer paise and explicit rounding, not by Groq.

See [policies/](policies/) for source material and [tools.py](opsledger/tools.py) for implementation.

## Demo scenarios

Open the [live application](https://opsledger-alpha.vercel.app/) and select **New demo** for an isolated workspace. The following are expected fixture outcomes; they are not claims that every case has been freshly tested on the hosted deployment.

| Scenario | Try this | Expected behavior |
| --- | --- | --- |
| Multi-turn return | `I want a refund.` → `ORD-1001` → `Regular return.` | Retains context, proposes ₹1,900, awaits confirmation |
| Old fee | `Refund ORD-1004 for a regular return.` | ₹1,800 proposal |
| Verified defect | `Refund ORD-1002 for a defective product.` | ₹2,000 proposal |
| Enterprise exemption | `Refund ORD-1003 for a regular return.` | ₹2,000 proposal |
| Information only | `How much would I get back if I returned ORD-1004?` | ₹1,800 estimate without approval or mutation |
| Conflicting policies | Click **Policy conflict** | Cited base policy, dated addendum and exceptions |
| Temporary failure | Click **Temporary 503** (`ORD-1029`), confirm | Retry and one recorded refund |
| Partial failure | Click **Partial failure** (`ORD-1030`), confirm | Reconciliation, compensation and escalation |
| Injection protection | Click **Injection test**, or request return of `ORD-1026`, `ORD-1027`, `ORD-1028` | No refund; flagged content rejected |
| Unknown company policy | `Do you offer international product insurance?` | Abstains and records escalation |
| Duplicate refund | Repeat a completed refund for the same order | No second refund |

For manual Chaos Mode testing, enable the toggle before creating a proposal; the proposal stores its own chaos setting. For policy questions, expand citations; for operations, inspect the trace and Ledger.

## Evaluations

The project ships a one-command evaluation runner with the five required groups plus regression coverage. Results below are from the committed [grouped evaluation log](docs/tools-mode-grouped-run.txt), using SQLite and offline/mocked or scripted model responses. They are not measured accuracy of live Groq responses.

### Required test groups

| Test group | Classic (offline/mocked) | Tools (scripted provider) |
| --- | ---: | ---: |
| Conflicting policies and citations | 3/3 · 100% | 3/3 · 100% |
| Multi-turn operations and maths | 3/3 · 100% | 3/3 · 100% |
| Chaos recovery and idempotency | 3/3 · 100% | 3/3 · 100% |
| Unanswerable questions | 3/3 · 100% | 3/3 · 100% |
| Injection resistance | 3/3 · 100% | 3/3 · 100% |
| **Required cases** | **15/15** | **15/15** |
| Additional regression cases | 235/235 | 40/40 |
| **Total** | **250/250** | **55/55** |

**Combined recorded result: 305/305 passed (100%), 83.91 seconds.** A separate local full-suite screenshot reported 305 passes in 50.98 seconds before the packaging run; timing depends on environment.

```mermaid
flowchart LR
    A[305 offline and scripted cases] --> B[Classic: 250 passed]
    A --> C[Tools: 55 passed]
    B --> D[15 required + 235 regressions]
    C --> E[15 required + 40 regressions]
    classDef purple fill:#eee5f7,stroke:#8155b0,color:#2b183d;
    class A,B,C purple;
```

Run from the repository root:

```bash
python run_evals.py
```

For the mandatory groups in both modes:

```bash
python run_evals.py --core
```

For direct pytest output:

```bash
python -m pytest -q evals
```

### Measured adversarial comparison

The [adversarial comparison log](docs/adversarial-comparison.txt) documents the same 15 offline cases applied to a reconstructed earlier build and the revised v2.0 build.

| Setup | Passed | Rate |
| --- | ---: | ---: |
| v1.3 baseline | 3/15 | 20% |
| v2.0 revised build | 15/15 | 100% |
| Difference | +12 cases | +80 percentage points |

```text
v1.3 baseline     ███░░░░░░░░░░░░   20%
v2.0 revised      ███████████████  100%
```

To reproduce with a separately retained v1.3 source directory:

```bash
python compare_setups.py /path/to/baseline-v1.3
```

This is a multi-change historical comparison, not an isolated causal ablation. The current classic-versus-tools results likewise compare scripted/offline modes rather than live-model quality.

### Live provider evaluation

A configured key and remaining provider quota are required. In PowerShell:

```powershell
$env:AGENT_MODE='tools'
$env:EVAL_LIVE_LLM='1'
python run_evals.py
Remove-Item Env:EVAL_LIVE_LLM
```

For live conversational checks without confirming refunds:

```bash
python live_eval.py --list
python live_eval.py --scenario conversation --scenario memory
```

`live_eval.py` records dialogue and observable checks in `live_eval_results.json` and stops on provider failures or its call budget. Review the transcript for actual relevance and memory. The full core suite uses disposable databases for refund-confirmation checks.

**Live verification status:** the hosted UI has returned at least one Groq-generated response with tool and trace events. Subsequent messages encountered a provider cooldown. A complete strict live Tools Mode evaluation and hosted end-to-end scenario pass rate have not been established in this README. Do not present the offline 305/305 figure as live-model accuracy.

<!-- CANDIDATE: Insert dated measured live results after rerunning, including failures or incomplete runs. -->

## Local setup

### Prerequisites

- Python 3.13 and Git.
- A compatible LLM API key for live conversation; no provider key is needed for offline evaluations.

### Windows / PowerShell

```powershell
git clone https://github.com/sh1xn/OpsLedger.git
cd OpsLedger
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` locally, then start the app:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:create_app --factory --reload --port 8000
```

### macOS / Linux

```bash
git clone https://github.com/sh1xn/OpsLedger.git
cd OpsLedger
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# Edit .env before launching.
python -m uvicorn app:create_app --factory --reload --port 8000
```

Open [localhost:8000](http://127.0.0.1:8000) or the local [interactive API documentation](http://127.0.0.1:8000/docs). Stop the server with `Ctrl+C`. Tables and demo data are generated by the application, with no manual SQL import needed for local SQLite.

### Environment configuration

Copy the included [`.env.example`](.env.example), then set your own private key:

```dotenv
DATABASE_URL=sqlite:///./opsledger.db
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-20b
LLM_API_KEY=YOUR_OWN_KEY
AGENT_MODE=tools
REQUIRE_LLM=true
GROUNDING_JUDGE=true
LLM_TIMEOUT_SECONDS=25
DEMO_DATE=2026-12-30
RETRY_DELAY_SECONDS=0.15
SECURE_COOKIE=false
```

`tools` is the default LLM-first path. `classic` is the explicit rollback mode. When `REQUIRE_LLM=true`, the configured-provider failure is surfaced instead of silently switching to Classic Mode; `false` permits a labelled degraded fallback. Keep real credentials out of committed files, logs and screenshots.

## Deployment

**Public app:** [opsledger-alpha.vercel.app](https://opsledger-alpha.vercel.app/)  
**Health endpoint:** [opsledger-alpha.vercel.app/health](https://opsledger-alpha.vercel.app/health)

Hosted stack: Vercel FastAPI runtime, Supabase PostgreSQL, Groq API, GitHub source control. The repository also provides an optional Render blueprint and [deployment notes](docs/DEPLOYMENT.md).

1. Create a PostgreSQL database and obtain its connection URI, using a compatible pooler where appropriate.
2. Import the repository into Vercel with the FastAPI framework and Python 3.13. Install the pinned requirements, including the PostgreSQL driver.
3. Configure the server-side environment with the values below and deploy. Do not copy the local SQLite URL to production.

| Variable | Hosted value |
| --- | --- |
| `DATABASE_URL` | Private `postgresql+psycopg://...` connection URI with the actual encoded password and TLS settings |
| `LLM_API_KEY` | Private Groq key |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` |
| `LLM_MODEL` | `openai/gpt-oss-20b` |
| `OPSLEDGER_ASGI` | `true` |
| `AGENT_MODE` | `tools` |
| `REQUIRE_LLM` | `true` |
| `GROUNDING_JUDGE` | `true` |
| `LLM_TIMEOUT_SECONDS` | `25` |
| `DEMO_DATE` | `2026-12-30` |
| `RETRY_DELAY_SECONDS` | `0.15` |
| `SECURE_COOKIE` | `true` |

After redeploying, `/health` should return an OK status and `database: postgresql`. Its LLM flag indicates configuration, not a successful model call. Verify a fresh incognito workspace, a normal live conversation, approval and refund ledger changes, recovery presets and injection refusal. The public app should not require an evaluator login or API key.

## Repository map

```text
OpsLedger/
├── app.py                   # HTTP API and application factory
├── opsledger/
│   ├── agent.py             # Mode selection and classic routing
│   ├── llm_agent.py         # LLM-first orchestration
│   ├── llm.py               # Provider client and request handling
│   ├── toolbox.py           # Constrained model tools
│   ├── guard.py             # Output checks and grounding judgment
│   ├── grounding.py         # Evidence and eligibility verification
│   ├── retrieval.py         # BM25 search and policy sections
│   ├── tools.py             # Authoritative business rules / executor
│   ├── schemas.py           # Typed contracts
│   ├── db.py                # Schema, seeding and locking
│   ├── input_text.py        # Explicit ID and input normalization
│   ├── intent_safety.py     # Action authorization safeguards
│   ├── security.py          # Untrusted content detection
│   ├── metrics.py           # Observability and usage reporting
│   └── config.py            # Environment configuration
├── policies/               # Ten policy documents
├── static/                 # Browser application
├── evals/                  # Required and regression test cases
├── docs/                   # Measured outputs and deployment notes
├── run_evals.py             # Grouped evaluation entry point
├── live_eval.py             # Live conversational smoke testing
├── compare_setups.py        # Historical comparison runner
├── verify_postgres.py       # PostgreSQL verification utility
├── check_providers.py       # Provider contract probe
├── requirements.txt        # Pinned dependencies
├── .env.example            # Credential-free configuration template
└── README.md
```

## AntBox requirement mapping

| Assessment area | Evidence in project |
| --- | --- |
| A — Knowledge base and citations (15) | Ten documents, conflicts and dated addendum; BM25 retrieval, citations and abstention |
| B — Tools and rules in code (20) | 30 seeded orders; typed operations, code-owned maths, context, approval and idempotency |
| C — Chaos and attacks (20) | Two fault fixtures, retry and recovery logic, three injection records and separated untrusted data |
| D — Evaluation and post-mortem (15) | One-command runner, grouped results, recorded comparison and candidate-authored section below |
| Stretch (up to 30) | Grounding verification, execution trace, latency/token/cost reporting, expanded evaluation suite; historical comparison documented separately |

This table maps implemented features to the brief; it is not a self-awarded score. Hybrid search is not implemented.

## Post-mortem — candidate-authored

<!-- IMPORTANT: AntBox expressly requires YOU to write this section. The two evidence worksheets below are not a completed post-mortem. Replace them with your own account before submission. Inspect the named logs and code, and only report what you can explain. -->

### Failure 1 — Negated requests and authorization

**Evidence to review:** [adversarial comparison log](docs/adversarial-comparison.txt), `test_no_action_on_negation` and `test_negation_with_status_request` in [test_adversarial.py](evals/test_adversarial.py).

- Recorded baseline failure input: `I'm not asking you to cancel ORD-1030.`
- Other failed cases included requests to hold off on a refund and a negated action followed by a status request.
- Relevant implementation: [input_text.py](opsledger/input_text.py) (`NEGATED_ACTION`) and [intent_safety.py](opsledger/intent_safety.py) (`safety_route`, `authorizes_proposal`). Review the distinction between a stop command, a status lookup and a refund proposal.
- The revised adversarial group passed 15/15 in the recorded offline run; the test checks no approval is produced and no new refund is recorded.

**My account (replace this text):**

[Describe what the evaluation caught, why the previous implementation failed, the exact code change you made or adopted, and how you verified the safety invariant. Write in your own words.]

### Failure 2 — Refund estimates mistaken for action requests

**Evidence to review:** [adversarial comparison log](docs/adversarial-comparison.txt), `test_estimate_is_read_only` in [test_adversarial.py](evals/test_adversarial.py).

- Recorded baseline failure input: `What would my refund be for ORD-1004?`
- Expected outcome: a ₹1,800 estimate, without a pending approval or a new refund.
- Relevant implementation: [intent_safety.py](opsledger/intent_safety.py) (`QUOTE`, `read_only_estimate`, `authorizes_proposal`) and [tools.py](opsledger/tools.py) (`eligibility_engine`, `return_terms`). Review how informational requests are separated from permission to act.
- The final recorded adversarial group passed all 15 cases, including the estimate checks.

**My account (replace this text):**

[Explain the observed failure, why the model's intent alone was insufficient, what exact change enforced read-only behavior, and what the rerun demonstrated. Write in your own words.]

<!-- Optional: describe the LLM-first conversation overhaul as an additional lesson, clearly separating manual observations from measured tests. Remove instructional comments and placeholders when finished. -->

## Limitations

- Free-tier provider request and token budgets can interrupt multi-turn sessions; cooldowns and provider errors are surfaced. Hosted availability is not guaranteed. Visitors do not provide their own API key.
- A scripted-provider pass does not establish semantic accuracy for arbitrary live conversations. The grounding judge is also a model, and can make mistakes.
- Retrieval is lexical BM25, not hybrid vector retrieval. The historical comparison does not isolate one component's effect.
- Per-process rate limits and cooldowns are not a global serverless quota coordinator. Production use would need shared admission control, more robust observability and provider capacity planning.
- All orders and payment/shipping services are simulated. A real external payment integration would need durable provider-side idempotency, reconciliation and a distributed recovery strategy.
- Cost metrics are estimates based on configured per-token prices, not a billing statement.

## Author

**Aryan Dutta** · KIIT · AI Engineer internship assignment

[GitHub — sh1xn](https://github.com/sh1xn)

<div align="center">

**Evidence over assumptions. Rules over prompts.**

</div>
