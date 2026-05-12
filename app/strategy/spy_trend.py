from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TargetPosition:
    symbol: str
    target_weight: float
    signal: str
    confidence: float
    reason: str
    metadata_json: dict[str, Any] = field(default_factory=dict)

    def to_signal_record(self, cycle_id: str, strategy_name: str, ts: str) -> dict[str, Any]:
        return {
            "cycle_id": cycle_id,
            "strategy_name": strategy_name,
            "symbol": self.symbol,
            "ts": ts,
            "signal": self.signal,
            "target_weight": self.target_weight,
            "confidence": self.confidence,
            "metadata_json": {
                "reason": self.reason,
                **self.metadata_json,
            },
        }


RISK_REDUCTION_KEYWORDS = (
    "high_volatility",
    "macro_shock",
    "low_confidence",
    "macro uncertainty",
    "inflation",
    "rate",
    "regulation",
    "liquidity",
)


class SpyTrendStrategy:
    name = "spy_trend_v1"

    def generate_targets(
        self,
        market_snapshot: dict,
        llm_events: list[dict],
    ) -> list[TargetPosition]:
        spy = market_snapshot.get("SPY")
        if not spy:
            return []

        spy_above_ma200 = float(spy["last_close"]) > float(spy["ma_200"])
        base_weight = 0.8 if spy_above_ma200 else 0.0
        reason = (
            "SPY is above MA200; risk-on regime."
            if spy_above_ma200
            else "SPY is below MA200; risk-off regime."
        )

        risk_flags = self._collect_risk_flags(llm_events)
        risk_reduction_applied = False
        if base_weight > 0 and self._should_reduce_exposure(risk_flags, llm_events):
            base_weight *= 0.5
            risk_reduction_applied = True
            reason += " Research risk flags detected; reduce exposure."

        signal = "target_long" if base_weight > 0 else "target_cash"
        return [
            TargetPosition(
                symbol="QQQ",
                target_weight=round(base_weight, 4),
                signal=signal,
                confidence=1.0,
                reason=reason,
                metadata_json={
                    "spy_last_close": float(spy["last_close"]),
                    "spy_ma_200": float(spy["ma_200"]),
                    "risk_flags": risk_flags,
                    "risk_reduction_applied": risk_reduction_applied,
                },
            )
        ]

    @staticmethod
    def _collect_risk_flags(llm_events: list[dict]) -> list[str]:
        flags: list[str] = []
        for event in llm_events:
            if event.get("symbol") not in {"SPY", "QQQ", None}:
                continue
            flags.extend(str(flag) for flag in event.get("risk_flags", []))
        return sorted(set(flags))

    @staticmethod
    def _should_reduce_exposure(risk_flags: list[str], llm_events: list[dict]) -> bool:
        joined_flags = " ".join(flag.lower() for flag in risk_flags)
        has_risk_flag = any(keyword in joined_flags for keyword in RISK_REDUCTION_KEYWORDS)
        has_bearish_event = any(
            event.get("symbol") in {"SPY", "QQQ", None}
            and event.get("direction") == "bearish"
            and float(event.get("confidence", 0.0)) >= 0.5
            for event in llm_events
        )
        return has_risk_flag or has_bearish_event
