# Step 31 - Investment Committee Report Quality

This step improves the research report so it gives a clearer conclusion before
the long-form analysis.

## External Patterns Reviewed

Reviewed current open-source financial-agent systems and report examples:

- TradingAgents: analyst reports feed a bull/bear research debate, then a trader
  proposal, then risk debate and portfolio-manager approval. Its current
  structured outputs use a 5-tier rating, executive summary, investment thesis,
  price target, and time horizon.
- AI Hedge Fund: analyst agents emit per-ticker signal, confidence, and
  reasoning; the portfolio manager compresses those signals plus deterministic
  allowed actions into final decisions with action, quantity, confidence, and
  reasoning.
- FinSight: emphasizes publication-grade report output where conclusions are
  traceable through a transparent chain of analysis and citations back to data.
- FinRobot: equity reports put the rating and key data near the front, then
  support it with financial analysis, valuation, and risk assessment.

The common pattern is not just "write a long report"; it is:

```text
evidence -> specialist analyses -> balanced conclusion -> action implication
         -> risk/counterpoint -> invalidation/watch list
```

## What Changed

Added a deterministic investment-committee summary to
`app/research/report_schema.py`:

- `structured_report.investment_committee.rating`
- `action`
- `confidence`
- `thesis`
- `evidence_ids`
- `risk_flags`
- `counterpoints`
- `invalidation_triggers`
- `next_watch`

The rating is derived from existing structured conclusions, evidence strength,
strategy signals, target weights, and risk flags. This keeps the conclusion
stable and inspectable instead of asking the LLM to invent a final stance.

Updated `app/reports/daily_report.py` so every generated report must start with
`## 0. 投委会结论卡`, before the longer research sections. The section must state:

- rating
- action implication
- confidence and evidence strength
- evidence IDs
- counterpoints and risks
- invalidation conditions
- next watch items

Updated `app/research/validation.py` to check that generated reports include:

- investment-committee conclusion card
- structured rating
- action implication
- counterpoints or risks
- evidence citations from the committee summary

## Design Boundaries

- This is still a research report, not investment advice. The prompt explicitly
  requires that action implications are described as system research conclusions
  constrained by risk and evidence gates.
- The deterministic schema owns the conclusion summary; the LLM writes the
  narrative around it.
- Long-form sections remain useful, but they now support the top-line conclusion
  instead of forcing users to infer the conclusion from many pages of analysis.

## Verification

Run:

```bash
.venv/bin/ruff check app tests
.venv/bin/pytest tests/test_research_workbench.py tests/test_daily_report_job.py
```

The tests verify that `structured_report.investment_committee` is present and
that report validation recognizes the new conclusion-card section.
