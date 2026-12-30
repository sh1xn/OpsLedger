# Completion of the interrupted LLM-first upgrade

The uploaded project already contained the complete Tools Mode backend and its 55 new scripted-provider tests. No changes were needed to that implementation to finish the offline verification. This package completes the remaining runner, live verification, configuration templates and documentation work from the approved plan.

## Replacement files

- `run_evals.py`: includes all 305 existing cases; `--core` compares 15 Classic and 15 scripted Tools cases. `EVAL_LIVE_LLM=1` still runs the existing strict live core fixture in Tools Mode.
- `live_eval.py`: new strict primary-provider conversational smoke script; temporary database, no confirmation endpoint calls, bounded request budget, paced requests, transcript and observable checks.
- `.env.example`, `render.yaml`: document/default to Tools Mode, strict provider error reporting and grounding judge. The user's real `.env` remains untouched.
- `README.md`, `DEPLOYMENT.md`, `docs/DEPLOYMENT.md`: reflect the actual architecture and evaluation results, deployment settings and limitations. The candidate must write their own post-mortem.
- `.gitignore`: exclude private assignment PDF, credential note, local live reports and backup directories from public Git commits.
- `docs/tools-mode-*-run.txt`, `docs/tools-mode-core-comparison.txt`: measured offline logs.

The original backend modules, app.py, existing evaluation assertions, policies, frontend files and dependencies are byte-for-byte unchanged. No new dependencies. No credentials or existing database are included. The source ZIP contained a real `.env`; it was excluded from extraction and not read or used. Rotate any exposed keys.

## Install on Windows

Stop the server. Back up the project. Extract this replacement archive into the existing `OpsLedger` directory that contains app.py, merging the docs directory and replacing only matching files. Do not replace your entire project folder or delete the local database. Keep your actual `.env`; set AGENT_MODE=tools, REQUIRE_LLM=true and GROUNDING_JUDGE=true manually, retaining your provider and database settings.

Run `python run_evals.py`. Use `python live_eval.py --scenario conversation --scenario memory` for a small real-model check when quota is available. Use `python live_eval.py --list` to list scenarios. The transcript is local and should be reviewed for response relevance. Run the strict live core suite separately if quota allows, using the commands in README. Resume the website with `python -m uvicorn app:create_app --factory --reload --port 8000`.

## Verification and limitations

- Original unmodified source: 305/305 offline/mocked, 90.23 seconds.
- Updated grouped runner: 305/305 offline/mocked, 83.91 seconds.
- Core comparison: 15/15 Classic and 15/15 scripted Tools, 30/30 total.
- New live script harness smoke: four turns with a scripted provider passed all observable checks. This is not a live result.
- Live Groq, real PostgreSQL, actual deployment and public access are unverified here. No API requests were made using the user's key. Free-tier limits can interrupt real testing. Existing backend limitations remain; no claim of perfect conversational understanding or guaranteed uptime is made.
- Write your own AntBox post-mortem based on actual failures and fixes before submission. The README placeholder remains deliberately untouched.
