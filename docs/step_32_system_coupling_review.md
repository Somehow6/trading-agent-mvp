# Step 32 - System Coupling Review

This review focused on whether the current research, report, web, execution,
and backtest modules have clear boundaries, and fixed the issues that created
avoidable coupling.

## Review Findings

### Clean Boundaries

- Research-to-report flow remains cycle-centric. `cycle_id` ties strategy runs,
  news, documents, events, signals, reports, costs, and traces together without
  forcing one module to know every downstream table.
- Backtest is separated from the live research homepage. It depends on
  `ResearchCycleRunner` through `app/research/interfaces.py`, writes to
  `backtest_*` tables, and uses simulated execution.
- Report generation separates structured conclusion assembly
  (`app/research/report_schema.py`), report rendering
  (`app/reports/daily_report.py`), and validation
  (`app/research/validation.py`).

### Issues Fixed

- `app/web/dashboard.py` mixed page state, route handlers, and job orchestration.
  It directly imported the research, report, proposal, execution,
  reconciliation, document, and evaluation jobs. This made the dashboard layer
  responsible for business execution details.
- `DailyReportJob.run()` intentionally rebuilt the structured report before and
  after context validation, but the inline sequence looked like accidental
  duplication.

## Refactor

### Dashboard Action Boundary

Added `app/web/job_actions.py`.

It now owns:

- dashboard action labels and legacy aliases
- action canonicalization
- background job run creation
- rerun creation
- reliable job execution
- dashboard-triggered job dispatch
- auto-trading control mutation

`app/web/dashboard.py` now keeps routing and presenter-state responsibilities,
while importing only the dashboard action boundary instead of every job class.

### Report Context Preparation

`DailyReportJob` now uses:

- `_prepare_pre_generation_context()`
- `_attach_generated_report_context()`

The first helper makes the two-pass structure explicit: build a structured
report, validate the context, then rebuild so the investment committee card can
include evidence gaps and validation warnings before the LLM or fallback report
is generated.

## Remaining Watch Items

- `app/web/dashboard.py` is still large because it contains presenter-state
  assembly for many sections. The current next clean split would be a
  `dashboard_state.py` presenter module, but that is larger and should be done
  when the next UI feature touches dashboard state.
- `app/db/repositories.py` is large but still follows a consistent repository
  pattern. Split it only when repository groups start changing independently.
- Dashboard broker/account health still reads execution-layer services for
  status display. That coupling is acceptable for now because it is read-only
  presentation state, not business mutation.

## Verification

Run after the refactor:

```bash
.venv/bin/ruff check app tests
.venv/bin/pytest
.venv/bin/python -m compileall app tests
```
