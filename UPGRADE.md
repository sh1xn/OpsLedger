# OpsLedger 1.1 upgrade

## Existing Windows installation

1. Stop Uvicorn with Ctrl+C. Back up your existing OpsLedger directory (including your private `.env` and `opsledger.db`) locally.
2. Extract the upgrade overlay ZIP. Copy its contents **into the existing OpsLedger folder** containing `app.py`, accepting replacement of the listed source files. The overlay deliberately contains no `.env`, database, virtual environment, or README, so your private settings, records and personal notes are preserved. The updated README is delivered as `README_UPGRADE_REFERENCE.md`; merge the new sections into your README, retaining your own post-mortem and actual results. The original README template remains in the full ZIP.
3. Keep your existing Groq `.env` lines and change `REQUIRE_LLM=false` for the public demo. Append optional settings below (do not duplicate an existing line):

```dotenv
LLM_RPM=8
LLM_DAILY_CAP=0
LLM_TIMEOUT_SECONDS=12
BACKUP_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
BACKUP_LLM_MODEL=
BACKUP_LLM_API_KEY=
BACKUP_LLM_RPM=4
BACKUP_LLM_DAILY_CAP=0
```

Set backup model/key only if you intend to use that provider, and verify it separately. Set a rolling daily cap below the actual remaining provider quota if desired. The defaults are not a guarantee of the provider's limits. No dependencies were added. The new ticket_metrics table is created automatically; existing data is preserved. Metrics start at the first request after the upgrade.

4. Open the terminal inside the project, activate the existing venv if needed, then run `python run_evals.py`. Run `python check_providers.py` separately to check real API connectivity.
5. Restart: `python -m uvicorn app:create_app --factory --reload --port 8000`. Open http://127.0.0.1:8000 and use Ctrl+F5 to refresh static files. Click New demo if you want fresh synthetic orders; it creates a separate workspace rather than deleting existing records.
6. Send a normal policy question, run both Chaos presets with confirmation, and scroll to Performance & usage. Inspect source chips, trace timings and per-ticket metrics. See the README for a strict live core eval run.

## Scope and known limits

The original rules, policies, typed tools, approval and idempotency checks remain. The primary Groq connection is unchanged in shape (strict schema); fallback is optional and visibly labelled. The default local fallback handles only supported workflows. Note-content detection is heuristic; isolation and backend enforcement remain the real security boundary. Estimated cost is not a bill. This update does not claim live backup, live eval, or hosted database verification. Keep the candidate-written post-mortem personal and publish actual results.
