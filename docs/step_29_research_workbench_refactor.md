# Step 29 - Research Workbench Refactor

This step turns the research/reporting loop into a clearer workbench architecture.

## What Changed

- Added research workbench tables for trace entries, thesis logs, coverage workspaces,
  fundamental snapshots, catalyst events, evaluation runs, and estimated usage/cost.
- Added deterministic research modules under `app/research/`:
  validation, structured report schema, technical analysis, thesis memory, evaluation,
  model catalog, usage estimates, trace buffering, and report workflow registry.
- Added provider adapters for fundamentals and catalyst calendars under `app/data/`.
  The default mode is mock, with FMP adapters available behind settings.
- Extended `ResearchSignalJob` to persist technical/fundamental/catalyst context,
  trace records, validation output, model catalog, and estimated usage.
- Extended `DailyReportJob` to build a structured conclusion payload, validate context
  and generated Markdown, save thesis memory, and expose report workflows.
- Added `EvaluationJob` and a dashboard action for stored-signal evaluation.
- Strengthened deterministic risk checks with cash, gross exposure, volatility, and
  correlated-exposure constraints.
- Added dashboard workbench panels for structured conclusions, validation, thesis
  memory, fundamentals/catalysts, trace, evaluation, and usage. Reports can now be
  exported as Markdown or HTML.

## Architecture Boundary

The orchestration jobs now call small deterministic services instead of embedding
research logic directly:

- `app/jobs/*`: schedules and persists workflow results.
- `app/research/*`: pure transformations, validation, memory, and evaluation logic.
- `app/data/*_provider.py`: external/provider-facing adapters.
- `app/db/models.py` and repositories: storage contracts.
- `app/web/dashboard.py` and templates: presentation and user actions only.

`cycle_id` remains the audit spine tying research runs, evidence, signals, reports,
trace entries, costs, catalysts, fundamentals, and thesis memory together.

## Settings

New settings:

- `FUNDAMENTALS_PROVIDER_MODE`: `mock`, `fmp`, or `disabled`.
- `CATALYST_PROVIDER_MODE`: `mock`, `fmp`, or `disabled`.
- `MODEL_FALLBACK_CHAIN`: comma-separated model fallback list.
- `REPORT_WORKFLOWS_ENABLED`: enables workflow registry exposure in report context.
- `THESIS_REVIEW_DAYS`: default review interval for saved thesis logs.
- `EVALUATION_BENCHMARK_SYMBOL`: benchmark fallback for evaluation.
- `MAX_PORTFOLIO_GROSS_EXPOSURE`, `HIGH_VOLATILITY_CUTOFF`,
  `HIGH_CORRELATION_CUTOFF`: deterministic risk constraints.

## Verification

Run:

```bash
.venv/bin/ruff check app tests
.venv/bin/pytest
```

For local UI QA with a disposable SQLite DB:

```bash
.venv/bin/python -c "from app.db.models import Base; from sqlalchemy import create_engine; engine=create_engine('sqlite+pysqlite:////private/tmp/trading_agent_workbench_ui.sqlite', future=True); Base.metadata.create_all(engine)"
DATABASE_URL=sqlite+pysqlite:////private/tmp/trading_agent_workbench_ui.sqlite .venv/bin/python -m app.scripts.web_app --host 127.0.0.1 --port 8012
```
