from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, QueryOrderStatus, TimeInForce
from alpaca.trading.requests import GetCalendarRequest, GetOrdersRequest, LimitOrderRequest
from pydantic import SecretStr

from app.config.settings import Settings, get_settings

PAPER_BASE_URL = "https://paper-api.alpaca.markets"
PLACEHOLDER_VALUES = {"", "xxx", "your_api_key", "your_secret_key"}


@dataclass(frozen=True)
class AccountSummary:
    account_id: str
    status: str
    currency: str
    equity: float
    cash: float
    buying_power: float
    portfolio_value: float
    pattern_day_trader: bool
    trading_blocked: bool
    transfers_blocked: bool
    account_blocked: bool


def secret_value(value: SecretStr | None) -> str | None:
    return value.get_secret_value() if value is not None else None


def normalize_alpaca_base_url(value: str | None) -> str:
    if not value:
        return PAPER_BASE_URL
    normalized = value.strip().rstrip("/")
    if normalized.endswith("/v2"):
        normalized = normalized.removesuffix("/v2")
    return normalized


def validate_alpaca_credentials(api_key: str | None, secret_key: str | None) -> None:
    if not api_key or not secret_key:
        raise ValueError("ALPACA_API_KEY and ALPACA_SECRET_KEY must be set.")
    if api_key.strip().lower() in PLACEHOLDER_VALUES:
        raise ValueError("ALPACA_API_KEY is still a placeholder. Copy the paper key from Alpaca.")
    if secret_key.strip().lower() in PLACEHOLDER_VALUES:
        raise ValueError(
            "ALPACA_SECRET_KEY is still a placeholder. Copy the paper secret from Alpaca."
        )
    if api_key.startswith("http"):
        raise ValueError("ALPACA_API_KEY looks like a URL. Use the key from Alpaca dashboard.")


class AlpacaBroker:
    def __init__(
        self,
        api_key: str,
        secret_key: str,
        paper: bool = True,
        base_url: str | None = None,
    ):
        url_override = normalize_alpaca_base_url(base_url) if base_url else None
        self.client = TradingClient(
            api_key=api_key,
            secret_key=secret_key,
            paper=paper,
            url_override=url_override,
        )

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> AlpacaBroker:
        settings = settings or get_settings()
        api_key = secret_value(settings.alpaca_api_key)
        secret_key = secret_value(settings.alpaca_secret_key)
        validate_alpaca_credentials(api_key, secret_key)
        return cls(
            api_key=api_key,
            secret_key=secret_key,
            paper=True,
            base_url=settings.alpaca_base_url,
        )

    def get_account_summary(self) -> AccountSummary:
        account = self.client.get_account()
        return AccountSummary(
            account_id=str(account.id),
            status=str(account.status),
            currency=str(account.currency),
            equity=float(account.equity),
            cash=float(account.cash),
            buying_power=float(account.buying_power),
            portfolio_value=float(account.portfolio_value),
            pattern_day_trader=bool(account.pattern_day_trader),
            trading_blocked=bool(account.trading_blocked),
            transfers_blocked=bool(account.transfers_blocked),
            account_blocked=bool(account.account_blocked),
        )

    def get_clock(self) -> dict[str, Any]:
        clock = self.client.get_clock()
        return clock.model_dump(mode="json")

    def get_calendar(self, days: int = 5) -> list[dict[str, Any]]:
        start = datetime.now(UTC).date()
        end = start + timedelta(days=days)
        request = GetCalendarRequest(start=start, end=end)
        return [item.model_dump(mode="json") for item in self.client.get_calendar(request)]

    def get_positions_summary(self) -> list[dict[str, Any]]:
        positions = self.client.get_all_positions()
        return [
            {
                "symbol": position.symbol,
                "qty": float(position.qty),
                "market_value": float(position.market_value),
                "cost_basis": float(getattr(position, "cost_basis", 0.0)),
                "unrealized_pl": float(position.unrealized_pl),
                "current_price": float(position.current_price),
                "raw_json": position.model_dump(mode="json"),
            }
            for position in positions
        ]

    def get_positions_value(self) -> dict[str, float]:
        return {
            position["symbol"]: float(position["market_value"])
            for position in self.get_positions_summary()
        }

    def list_recent_orders(
        self,
        status: QueryOrderStatus = QueryOrderStatus.ALL,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        request = GetOrdersRequest(status=status, limit=limit, nested=False)
        return [order.model_dump(mode="json") for order in self.client.get_orders(request)]

    def submit_limit_order(
        self,
        symbol: str,
        side: str,
        qty: float,
        limit_price: float,
        client_order_id: str,
    ) -> dict[str, Any]:
        request = LimitOrderRequest(
            symbol=symbol.upper(),
            qty=qty,
            side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
            time_in_force=TimeInForce.DAY,
            limit_price=limit_price,
            client_order_id=client_order_id,
        )
        order = self.client.submit_order(order_data=request)
        return order.model_dump(mode="json")

    def get_order_by_client_order_id(self, client_order_id: str) -> dict[str, Any] | None:
        try:
            order = self.client.get_order_by_client_id(client_order_id)
        except Exception:
            return None
        return order.model_dump(mode="json")

    def get_order_by_id(self, order_id: str) -> dict[str, Any] | None:
        try:
            order = self.client.get_order_by_id(order_id)
        except Exception:
            return None
        return order.model_dump(mode="json")

    def cancel_order_by_id(self, order_id: str) -> None:
        self.client.cancel_order_by_id(order_id)
