# Step 30 - Backtest Workspace

This step adds a separate historical backtest workspace that reuses the research
stack through an explicit interface, while keeping the user experience and stored
results independent from the live research dashboard.

## Product Shape

- Research remains the main `/` workspace for current news analysis, reports,
  conclusions, trading controls, evidence, and live/paper workflow state.
- Backtest is a parallel `/backtests` workspace for historical experiments,
  point-in-time replay, metrics, simulated orders, quality checks, and report
  review.
- The research dashboard only adds a navigation link to `/backtests`; it does
  not embed backtest tables or controls into the main report-reading surface.

This keeps the two modes clear for users: research answers "what do we think
now?", while backtest answers "how would this process have behaved on this
historical timeline?".

## Architecture Boundary

The shared contract is `app/research/interfaces.py`:

- `ResearchCycleInput`: point-in-time context, including `as_of`, watchlist,
  market snapshot, news, fundamentals, catalysts, and source audit.
- `ResearchCycleOutput`: normalized summary, events, signals, targets,
  technical analysis, structured report payload, validation, and metadata.
- `ResearchCycleRunner`: protocol implemented by any live or historical runner.

`app/backtest/engine.py` depends on the protocol, not on `DailyReportJob`,
`ResearchSignalJob`, or web dashboard state. The default implementation is
`DeterministicBacktestResearchRunner`, which reuses existing research modules:

- `build_technical_analysis`
- `build_structured_report_payload`
- `validate_research_result`
- `SpyTrendStrategy`

The default runner is deterministic by design. A future LLM historical research
runner can implement the same protocol as long as its retrieval layer obeys the
same `as_of` data rules.

## Point-in-Time Rules

`HistoricalDataPortal` enforces the replay boundary:

- Market bars: only bars with `ts <= as_of` are visible.
- News: only items with `published_at <= as_of` and inside the configured
  lookback window are visible.
- Execution: orders are filled by `SimulatedBroker`, with commission and
  slippage assumptions. No Alpaca calls are made.
- Persistence: backtest outputs are written to `backtest_experiments` and
  `backtest_steps`. Live `daily_reports`, `strategy_runs`, and `orders` are not
  polluted by simulated results.

The research validation function keeps its default live-news threshold, but the
backtest runner passes an explicit `min_news_items=0` because sparse historical
news windows are expected and should be treated as a replay data condition, not
as a live research failure.

## Storage

New tables:

- `backtest_experiments`: experiment metadata, date range, watchlist, metrics,
  report, quality gate, parameters, and status.
- `backtest_steps`: one simulated decision point per `as_of`, including research
  input/output snapshots, signals, simulated orders, positions, equity, and
  step return.

The migration is `alembic/versions/0007_backtest_workspace.py`.

## UI

Routes:

- `GET /backtests`: backtest experiment homepage.
- `GET /api/backtests`: JSON state for the homepage.
- `POST /backtests/run`: run a user-configured backtest experiment.
- `POST /backtests/run_demo`: compatibility endpoint for the deterministic demo;
  the homepage uses the parameterized `/backtests/run` form.
- `GET /backtests/{experiment_id}`: experiment detail page.
- `GET /api/backtests/{experiment_id}`: experiment detail JSON.
- `GET /backtests/{experiment_id}.md`: raw Markdown report.

The homepage shows experiment count, completed count, latest return, latest
quality status, a grouped parameter form, and an experiment table. The form
separates basic parameters, trading assumptions, and risk constraints. It
supports date range, watchlist, initial cash, benchmark, news lookback,
commission, slippage, order minimum, single-order cap, per-symbol cap, gross
exposure cap, and optional sample-history seeding. The detail page shows metrics,
quality checks, data policy, the exact parameter snapshot, report Markdown, and
a decision timeline.

## Quality Gate

`validate_backtest_report` checks:

- Point-in-time disclosure
- Simulated execution isolation
- Metrics table with drawdown and Sharpe
- Commission and slippage assumptions
- Decision samples
- Non-empty steps
- Final equity
- No failed research replay validation

The current expectation label is `institutional_backtest_report_baseline`.

## Real Verification

Full local verification:

```bash
.venv/bin/ruff check app tests
.venv/bin/pytest
.venv/bin/python -m compileall app tests
```

End-to-end disposable SQLite replay:

```bash
DATABASE_URL=sqlite+pysqlite:////private/tmp/trading_agent_backtest_e2e.sqlite \
  .venv/bin/python -c "from app.db.models import Base; from app.db.session import engine; Base.metadata.create_all(engine)"

DATABASE_URL=sqlite+pysqlite:////private/tmp/trading_agent_backtest_e2e.sqlite \
  .venv/bin/python -m app.scripts.backtest_smoke_test \
  --seed-demo-data \
  --name e2e-backtest \
  --start-date 2026-01-05 \
  --end-date 2026-01-16
```

Observed result from the demo replay:

- Status: finished
- Steps: 10
- Final equity: `$102,768.44`
- Total return: `2.77%`
- Max drawdown: `-0.02%`
- Sharpe: `11.119174`
- Trades: 6
- Rejected orders: 0
- Quality: pass

UI smoke test:

```bash
DATABASE_URL=sqlite+pysqlite:////private/tmp/trading_agent_backtest_e2e.sqlite \
  .venv/bin/python -m app.scripts.web_app --host 127.0.0.1 --port 8013

curl -sS http://127.0.0.1:8013/api/backtests
curl -sS http://127.0.0.1:8013/api/backtests/1
curl -sS http://127.0.0.1:8013/backtests/1
```

The rendered detail page includes the quality pass checks, the
`Point-in-Time` section, and the decision timeline.

## Future Work

- Add benchmark-relative metrics such as alpha, beta, information ratio, and
  benchmark drawdown comparison.
- Add parameter-sweep experiments with stable experiment grouping.
- Add a historical LLM runner behind `ResearchCycleRunner`, with retrieval
  tests proving it cannot access documents after `as_of`.
- Add equity curve and drawdown charts to the backtest detail page.
