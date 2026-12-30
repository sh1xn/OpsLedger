# v2.4 — Model-authored conversation, separate from business decisions

## Root cause
v2.3 allowed only refund, lookup, policy, unknown, clarify and attack in its
planner schema. A greeting such as “hi there” could become `unknown` and the
backend would create an escalation before applying the generated reply.
The general reply filter also rejected ordinary language and numbers.

## Design
- The primary Groq request includes recent conversation history and an explicit
  `conversation` intent. Its `general` reply is rendered as natural text, not
  mapped to a stock answer. No operational tools or approval creation are
  reachable from this route. A weak lexical slot match does not override a
  clearly non-business model intent.
- The backend distinguishes a conversational reply from a request for actual
  company facts, order data, or a financial operation. Existing explicit
  business/attack/negation gates and policy/eligibility verification still run.
- Ordinary dialogue with a missing/invalid or repeated generic reply can make
  one further model-planning call using a dedicated conversation prompt with
  no retrieved documents or product catalogue. Each provider-planning call
  retains its bounded request/retry budget and rate limits. If usable prose
  still cannot be generated, strict mode reports an error rather than pretending
  to answer; it does not escalate ordinary chat merely because drafting failed.
- The fallback conversation prompt also distinguishes unsupported substantive
  company questions. If both calls classify an otherwise ambiguous message as
  an unsupported business query, normal abstention/escalation is retained.
- Product lookup does not hijack an explicitly conversational message simply
  because its text contains a catalogue word. Pending task slots are preserved
  during ordinary dialogue. New messages still invalidate pending approvals
  as in earlier versions.
- Conversational text validation is narrower than v2.3: ordinary words, numbers,
  questions and useful transitions are allowed. Actual order references,
  unverified company claims, transaction promises and credential requests are
  constrained. These checks are heuristic, not a universal fact checker.
- Verified policy, lookup and refund facts remain backend-generated. Natural
  introductions/clarifying questions may be model-authored, but they cannot
  replace canonical financial results. This is intentional for the assignment.
- The trace and token/cost accounting include successful conversation retries.
  The glass UI and its API contract are unchanged.

## Installation
Copy the upgrade contents into the existing OpsLedger v2.3 project root. Do not
replace `.env`, `opsledger.db`, the `static/` folder or your personal README.
For live testing, configure `REQUIRE_LLM=true` and `LLM_TIMEOUT_SECONDS=25` in
`.env`. This exposes provider failures instead of silently switching to local
planning for ordinary conversation. Provider quotas still apply.

```powershell
python run_evals.py
python verify_conversation.py
```

The interactive verifier takes arbitrary input and displays actual provider
responses and their trace status, using an isolated database. It never approves
transactions. The automated regression suite is offline/mocked, not evidence of
live Groq answer quality. Run the existing strict live core suite separately.

No model training or fine-tuning was performed. General chat uses pretrained
model capability, while business facts remain evidence-bound. As with any LLM,
classification and general factual errors remain possible; the new route is not
a guarantee of universal understanding or correctness.
