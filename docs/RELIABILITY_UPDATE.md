# OpsLedger v2.0 — reliability and safety upgrade

## Install over v1.3

1. Stop Uvicorn (Ctrl+C). Back up the project privately, including the SQLite DB and `.env` if desired. Never share that backup.
2. Extract the upgrade archive and copy the extracted contents into the project directory that contains `app.py`, `opsledger/`, `evals/`, and `.env`. Merge directories and replace files when prompted. The archive contains no `.env`, database, virtual environment, or `README.md` replacement. `README_V2_REFERENCE.md` is a reference; merge its relevant sections into your own README and keep your personal post-mortem.
3. From the project directory with the existing virtual environment active, run `python run_evals.py` (128 expected). No extra local dependencies for SQLite are required.
4. Run `python check_providers.py` to check both configured providers. With two distinct provider endpoints configured, run `python check_providers.py --failover` to simulate a primary 503 and send a REAL request to the backup. This is not a live outage; it tests the actual backup connection. A blank backup is optional. Keep Groq as the primary and leave `REQUIRE_LLM=false` for transparent degraded operation.
5. Run the strict live mandatory evaluations after the upgrade:

```powershell
$env:EVAL_LIVE_LLM='1'
python run_evals.py
Remove-Item Env:EVAL_LIVE_LLM
```

The suite retains guardrails and disables backup/offline fallback for remote-planned requests. Default live pacing is 8 seconds between calls; increase `EVAL_LIVE_INTERVAL_SECONDS` if your provider quota requires it. Record the actual result, not the expected result.

6. Run `python -m uvicorn app:create_app --factory --reload --port 8000`; open http://127.0.0.1:8000 and hard-refresh (Ctrl+F5). Existing messages and refunds are preserved; use New demo or an independent incognito session for fresh order states.

## What's changed

- Explicit negated actions cannot prepare a refund; combined stop-and-status requests perform a read-only lookup. Courtesy messages no longer create unnecessary escalations. Explicit estimates use authoritative order data and are clearly marked read-only; repeated order IDs do not turn them into approvals. Known unsupported concepts such as shipping-charge refunds are escalated rather than answered with unrelated shipping rules. Ambiguous actions require clarification. Multiple-order requests still require one order at a time. These checks are deliberately conservative, not a universal NLU system.
- `grounding.py` independently checks the approved claim/citation pair, policy-source version digest, and hypothetical numeric output. `grounding_manifest.json` is a fixed reviewed registry for the supplied ten documents, not generated at runtime. Numeric output is tied to parsed amounts, tier and candidate dates; the date-role parser remains heuristic. Arbitrary generated prose with a valid citation is blocked. A document update requires reviewing the code constants, composer and registry together. This is a constrained verifier, not a general semantic entailment system.
- Before an approval and again under the transaction lock, independent arithmetic checks compare typed eligibility, refund amounts, fees, date window and citation sets against authoritative order data. The normal deterministic engine remains the source of truth. A mismatch prevents execution. If policy source versions change, proposals and pending confirmations are blocked rather than using stale rules. Source digests verify the loaded policy set, not a live external policy feed.
- Public HTTP boundary caps write admission per process, request body size (32 KiB), workspace creation and per-workspace chat frequency. API responses are no-store; browser writes require same origin. Configure `PUBLIC_WRITE_RPM=180`, `SESSION_CREATE_RPM=30`, and `WORKSPACE_CHAT_RPM=20` if needed; defaults apply without changing `.env`. Zero disables that corresponding limit. These are per-process controls, not distributed DDoS protection, and do not survive restarts. Use one server worker for the demo, provider-side usage caps and gateway protection as appropriate.
- Existing Groq/backup planner, metrics, note screening, approval flow, Chaos Mode, UI design and seed data remain in place. Trace includes grounding and financial invariant status/timing.

## Measured results (local, offline/mocked)

- Reconstructed v1.3: 93/93 original tests.
- Same new 15-case adversarial evaluation: v1.3 3/15; v2.0 15/15 (+80 percentage points). This is a multi-change version comparison, not an isolated causal ablation or a generalization guarantee. The test cases are also regression cases used to guide the fix, not a blinded independent evaluation.
- Final v2.0: 128/128 tests. See `docs/reliability-grouped-run.txt`, `docs/adversarial-comparison.txt`, `docs/v1.3-baseline-run.txt`.
- Reproduce the comparison with `python compare_setups.py PATH_TO_CLEAN_V1_3_FOLDER`. Reconstruct v1.3 using the v1.1 complete ZIP and v1.2/v1.3 upgrade ZIPs in order. The script copies only source into a temporary directory. Expect the baseline to fail some cases; that is the comparison, not a script failure.

## Cloud readiness (not verified in build environment)

- PostgreSQL driver and a live PostgreSQL instance were unavailable here. Install pinned driver with `python -m pip install -r requirements-postgres.txt`. Run `python verify_postgres.py` with a dedicated PostgreSQL connection URI (the prompt is hidden; or set `EVAL_POSTGRES_URL`). This creates a random isolated verification schema, tests concurrent idempotency, compensation, seed data, workspace isolation and persistence after app restart, then drops ONLY that temporary schema. Use a dedicated project with schema-create permission and session-mode connection, not another application's database. If cleanup fails, the temporary schema name is printed for manual removal. Do not publish your connection URI.
- See `docs/DEPLOYMENT.md` to set up Supabase and Render, using the actual live provider keys only as environment variables. Existing SQLite records are not migrated; the new PostgreSQL workspaces seed themselves.
- After deployment run `python verify_deployment.py https://YOUR-SERVICE.onrender.com` for a paced smoke test without an evaluator API key. This creates isolated synthetic demo records and calls the real deployed agent; quotas apply. Confirm UI manually in an incognito browser as well.
- The previous live 15/15 result was for v1.1 on the candidate's laptop, not v2.0. Run fresh live evaluations before claiming results. No full security guarantee, live PostgreSQL result, or full live-provider failover result is claimed.
- Keep the candidate-written post-mortem and do not publish secrets, local DBs or private logs. The PDF explicitly asks for a personal post-mortem.
