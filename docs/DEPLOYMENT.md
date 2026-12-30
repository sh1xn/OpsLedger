# Deployment and submission checklist

The local application works with SQLite. For a durable public demo use Render with a PostgreSQL database (e.g. a dedicated Supabase project). No evaluator account or key is required. These steps are instructions, not a claim that a cloud deployment already exists.

## 1. Push to GitHub

Create a new public, empty repository named `opsledger`. In the extracted project folder terminal:

```powershell
git init
git rev-parse --show-toplevel
# Confirm this is the standalone OpsLedger folder, not your parent coding repo.
git add .
git status --short
git commit -m "Build OpsLedger support operations agent"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/opsledger.git
git push -u origin main
```

Keep `api doc.txt`, the assignment PDF, credentials, local evaluation transcripts and backup folders out of the public repository. Check that `.env`, `.venv` and `opsledger.db` do not appear in GitHub. `.env.example` should be visible. Add your candidate-written README post-mortem and measured evaluation results. If your repository already exists, use its actual remote instead of re-adding origin.

## 2. Persistent database

Create a dedicated PostgreSQL project in Supabase (or another hosted PostgreSQL service). In Supabase, use **Connect → Session pooler** (port 5432) for an IPv4-compatible connection. Copy the PostgreSQL connection URI. Replace the password placeholder with the actual database password, percent-encoding special URI characters. Append `?sslmode=require` if the URI has no query string, or `&sslmode=require` otherwise. Use this as `DATABASE_URL` on the server only. This is not the Supabase public API URL or anon key.

Example shape (not real credentials):

```text
postgresql://postgres.PROJECT_REF:PASSWORD@POOLER_HOST:5432/postgres?sslmode=require
```

SQLAlchemy normalizes `postgresql://` to the psycopg driver automatically. The backend creates tables at startup. Use a dedicated project, not the database of another app. Disable the Supabase Data API if it is not needed (this project only uses the database connection), or restrict API access by enabling RLS and revoking anon/authenticated access for all generated tables. The app's privileged server database user still performs its own workspace scoping. Never expose privileged DB credentials. Example SQL to run in the dedicated project after startup if Data API remains enabled:

```sql
ALTER TABLE public.workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shipments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.refunds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.escalations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ticket_metrics ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.workspaces, public.accounts, public.orders,
  public.shipments, public.refunds, public.approvals, public.escalations, public.ticket_metrics
  FROM anon, authenticated;
```

Official docs: https://supabase.com/docs/guides/database/connecting-to-postgres

## 3. Create the Render Web Service

Open https://dashboard.render.com/ → New → Web Service → connect the GitHub repository. Select Python runtime and the branch `main`.

- Build command: `pip install -r requirements-postgres.txt`
- Start command: `uvicorn app:create_app --factory --host 0.0.0.0 --port $PORT`
- Health check path: `/health`
- Python version: `3.13.5` (environment variable `PYTHON_VERSION`)

In Environment variables, set:

| Key | Value |
|---|---|
| `DATABASE_URL` | private PostgreSQL connection string |
| `LLM_API_KEY` | your server-side provider API key |
| `LLM_BASE_URL` | your provider endpoint, e.g. `https://api.groq.com/openai/v1` |
| `LLM_MODEL` | openai/gpt-oss-20b |
| `REQUIRE_LLM` | `true` (explicit provider errors, no classic fallback) |
| `LLM_RPM` | `8` or lower than your actual quota |
| `BACKUP_LLM_API_KEY`, `BACKUP_LLM_MODEL`, `BACKUP_LLM_BASE_URL` | Optional, independently verified secondary provider |
| `LLM_DAILY_CAP`, `BACKUP_LLM_DAILY_CAP` | Optional rolling 24-hour per-process request caps |
| `AGENT_MODE` | `tools` (default LLM-first path; `classic` for explicit rollback) |
| `GROUNDING_JUDGE` | `true` |
| `SECURE_COOKIE` | `true` |
| `DEMO_DATE` | `2026-12-30` |

Verify provider access with `python check_providers.py`. The in-process request limiter is shared among workspaces but resets on restart and is not a distributed quota or a complete abuse prevention system. Set provider-side spending and usage controls you can afford. Deploy, check logs, then visit the public service URL and `/health`. If using a paid Render persistent disk instead of external PostgreSQL, set `DATABASE_URL=sqlite:////var/data/opsledger.db` and mount a disk at `/var/data` (one instance). Do not expect free local SQLite to survive restarts. Free instances may sleep and take time to wake.

Official Render guide: https://render.com/docs/deploy-fastapi
Free-tier persistence limitations: https://render.com/docs/free

## 4. Smoke test before submitting

- Open live URL in a private/incognito window; no login or evaluator key should be needed.
- Verify `/health` reports `llm_configured: true`; send a normal query and inspect the trace for `engine: tools` and `mode: llm`.
- Run every quick scenario in a fresh workspace, including confirmation on both chaos scenarios.
- Confirm the ledger updates and the timeout escalation appears; test refund replay by asking for the same order again.
- Confirm multi-turn chat works after a page refresh, and a second browser gets an independent demo ledger.
- Run `python run_evals.py` locally and the live provider version described in README. Keep genuine results.
- Check the public repository has no secrets, pinned dependencies, ten policy documents, and the candidate-written post-mortem.
- Paste the public GitHub repository URL and public app URL into the AntBox form using the KIIT email before 12 PM IST on 31 December 2026.

## v2.0 additional verification

Before switching the application to PostgreSQL, install `requirements-postgres.txt` and run `python verify_postgres.py` with the dedicated database URI at the hidden prompt. This checks an isolated temporary schema and drops it afterwards. No real PostgreSQL check was run by the packaging environment. Use `python check_providers.py --failover` if both providers are configured; then re-run the strict live 15 cases. After deployment, `python verify_deployment.py https://YOUR-SERVICE.onrender.com` tests the actual public app in its own new workspace without an API key. Set `PUBLIC_WRITE_RPM`, `SESSION_CREATE_RPM`, `WORKSPACE_CHAT_RPM` only if you need to tune the process-local defaults (180, 30, 20). See `docs/RELIABILITY_UPDATE.md` for limitations. Do not expose keys, DB credentials or an existing personal README backup. Keep your own post-mortem.
