from app.risk.risk_engine import RiskEngine
from app.strategy.portfolio import PortfolioEngine
from app.strategy.spy_trend import TargetPosition


def test_portfolio_builds_buy_proposal_from_target() -> None:
    proposals = PortfolioEngine(min_order_notional=100).build_order_proposals(
        strategy_name="spy_trend_v1",
        targets=[
            TargetPosition(
                symbol="QQQ",
                target_weight=0.4,
                signal="target_long",
                confidence=1.0,
                reason="test",
            )
        ],
        account_equity=100_000,
        current_positions={},
        prices={"QQQ": 500.0},
    )

    assert len(proposals) == 1
    assert proposals[0].side == "buy"
    assert proposals[0].notional == 40_000
    assert proposals[0].qty == 80
    assert proposals[0].limit_price == 497.5


def test_portfolio_skips_small_diff() -> None:
    proposals = PortfolioEngine(min_order_notional=100).build_order_proposals(
        strategy_name="spy_trend_v1",
        targets=[
            TargetPosition(
                symbol="QQQ",
                target_weight=0.001,
                signal="target_long",
                confidence=1.0,
                reason="test",
            )
        ],
        account_equity=50_000,
        current_positions={},
        prices={"QQQ": 500.0},
    )

    assert proposals == []


def test_portfolio_uses_whole_share_qty_for_limit_orders() -> None:
    proposals = PortfolioEngine(min_order_notional=100).build_order_proposals(
        strategy_name="spy_trend_v1",
        targets=[
            TargetPosition(
                symbol="QQQ",
                target_weight=0.4,
                signal="target_long",
                confidence=1.0,
                reason="test",
            )
        ],
        account_equity=100_000,
        current_positions={},
        prices={"QQQ": 674.1},
    )

    assert proposals[0].qty == 59
    assert proposals[0].notional == 39771.9


def test_risk_rejects_order_over_single_order_limit() -> None:
    proposal = PortfolioEngine().build_order_proposals(
        strategy_name="spy_trend_v1",
        targets=[
            TargetPosition(
                symbol="QQQ",
                target_weight=0.4,
                signal="target_long",
                confidence=1.0,
                reason="test",
            )
        ],
        account_equity=100_000,
        current_positions={},
        prices={"QQQ": 500.0},
    )[0]
    result = RiskEngine(
        max_single_order_notional=1_000,
        max_symbol_weight=0.8,
        min_order_notional=100,
    ).check_order(proposal, account_equity=100_000, current_positions={})

    assert not result.approved
    assert "max_single_order_notional" in result.rules_triggered


def test_risk_approves_order_within_limits() -> None:
    proposal = PortfolioEngine().build_order_proposals(
        strategy_name="spy_trend_v1",
        targets=[
            TargetPosition(
                symbol="QQQ",
                target_weight=0.01,
                signal="target_long",
                confidence=1.0,
                reason="test",
            )
        ],
        account_equity=100_000,
        current_positions={},
        prices={"QQQ": 500.0},
    )[0]
    result = RiskEngine(
        max_single_order_notional=5_000,
        max_symbol_weight=0.8,
        min_order_notional=100,
    ).check_order(proposal, account_equity=100_000, current_positions={})

    assert result.approved
    assert result.adjusted_notional == 1000
