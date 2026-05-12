# Step 33 - Engineering Investment Committee

This step turns the dashboard from a report-reading surface into a closed-loop
decision system while preserving the research report as an explainer layer.

## Objective

The system should make the control loop explicit:

1. Research
2. Conclusion
3. Position
4. Backtest
5. Live performance
6. Feedback improvement

The research report remains available, but it is no longer the primary home page
surface. It opens from the home page as a report dialog.

## Boundary

New module:

- `app/committee/closed_loop.py`

This module builds an engineering investment committee state from existing
artifacts:

- `DailyReport.raw_json` for structured research and the investment committee
  card
- `Signal` for target position
- `OrderRecord`, `PositionSnapshot`, and `AccountSnapshot` for execution and
  live performance
- `MarketBar` for post-signal price feedback
- `BacktestExperiment` for historical experiment constraints

The module does not import web templates or route code. The dashboard only
renders the returned state.

When a daily report is saved, the current loop is persisted into
`DailyReport.raw_json["engineering_committee_loop"]`. The next report context
loads that prior feedback as `previous_committee_feedback`, so the improvement
items can influence the next research/report cycle instead of living only as a
dashboard display.

## Dashboard Shape

The home page now leads with the decision system:

- rating
- target weight
- confidence
- evidence gate
- risk gate
- loop score
- stage-by-stage control loop
- position, backtest, live performance summary
- feedback improvements

The full Markdown research report is retained as a modal dialog opened by the
`打开研究报告` button. Historical report selection remains available from the
same committee section.

## Feedback Rules

The first deterministic feedback rules are intentionally conservative:

- missing evidence IDs block upgrades and create a feedback action
- report or risk warnings become next-round review items
- missing backtest coverage asks for a parameterized backtest
- negative backtest return asks for parameter scan or lower target weight
- missing account/position/market feedback asks for live data backfill
- rejected/canceled orders trigger execution-size review

This keeps the closed loop honest without requiring the LLM to invent feedback.

## Verification

Run:

```bash
.venv/bin/ruff check app tests
.venv/bin/pytest
.venv/bin/python -m compileall app tests
```
