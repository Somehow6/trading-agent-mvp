from app.strategy.spy_trend import SpyTrendStrategy


def test_spy_above_ma200_targets_long_qqq() -> None:
    targets = SpyTrendStrategy().generate_targets(
        market_snapshot={"SPY": {"last_close": 500.0, "ma_200": 400.0}},
        llm_events=[],
    )

    assert targets[0].symbol == "QQQ"
    assert targets[0].target_weight == 0.8
    assert targets[0].signal == "target_long"


def test_spy_below_ma200_targets_cash() -> None:
    targets = SpyTrendStrategy().generate_targets(
        market_snapshot={"SPY": {"last_close": 300.0, "ma_200": 400.0}},
        llm_events=[{"symbol": "SPY", "direction": "bullish", "confidence": 1.0}],
    )

    assert targets[0].target_weight == 0.0
    assert targets[0].signal == "target_cash"


def test_risk_flags_reduce_exposure_only_when_base_weight_is_positive() -> None:
    strategy = SpyTrendStrategy()

    risk_on_targets = strategy.generate_targets(
        market_snapshot={"SPY": {"last_close": 500.0, "ma_200": 400.0}},
        llm_events=[
            {
                "symbol": "QQQ",
                "direction": "neutral",
                "confidence": 0.4,
                "risk_flags": ["macro uncertainty"],
            }
        ],
    )
    risk_off_targets = strategy.generate_targets(
        market_snapshot={"SPY": {"last_close": 300.0, "ma_200": 400.0}},
        llm_events=[
            {
                "symbol": "QQQ",
                "direction": "neutral",
                "confidence": 0.4,
                "risk_flags": ["macro uncertainty"],
            }
        ],
    )

    assert risk_on_targets[0].target_weight == 0.4
    assert risk_off_targets[0].target_weight == 0.0


def test_missing_spy_snapshot_returns_no_targets() -> None:
    assert SpyTrendStrategy().generate_targets({}, []) == []
