"""Historical simulation workspace.

Backtests are intentionally separate from live research runs. They reuse the
research cycle interface and deterministic strategy/risk services, but persist
their own experiments and steps so simulated artifacts do not pollute live
daily reports, live orders, or current research state.
"""
