from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime

from alpaca.trading.enums import QueryOrderStatus

from app.config.settings import get_settings
from app.execution.alpaca_broker import AlpacaBroker, normalize_alpaca_base_url


def build_client_order_id(symbol: str, side: str) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    return f"smoke-{symbol.lower()}-{side}-{stamp}"


def print_section(title: str, payload: object) -> None:
    print(f"\n== {title} ==")
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Alpaca Paper Trading smoke test.")
    parser.add_argument("--symbol", default="QQQ", help="Test order symbol. Default: QQQ.")
    parser.add_argument("--side", choices=["buy", "sell"], default="buy")
    parser.add_argument("--qty", type=float, default=1.0)
    parser.add_argument("--limit-price", type=float, default=None)
    parser.add_argument(
        "--submit-test-order",
        action="store_true",
        help="Submit a paper DAY limit order. Requires --limit-price.",
    )
    parser.add_argument(
        "--cancel-after-submit",
        action="store_true",
        help="Cancel the submitted test order immediately.",
    )
    parser.add_argument("--recent-order-limit", type=int, default=10)
    parser.add_argument("--calendar-days", type=int, default=5)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    try:
        broker = AlpacaBroker.from_settings()
    except ValueError as exc:
        raise SystemExit(f"Configuration error: {exc}") from None
    base_url = normalize_alpaca_base_url(settings.alpaca_base_url)

    print_section(
        "connection",
        {
            "paper": True,
            "base_url": base_url,
            "submit_test_order": args.submit_test_order,
        },
    )
    print_section("account", broker.get_account_summary().__dict__)
    print_section("clock", broker.get_clock())
    print_section("calendar", broker.get_calendar(days=args.calendar_days))
    print_section("positions", broker.get_positions_summary())
    print_section(
        "recent_orders",
        broker.list_recent_orders(status=QueryOrderStatus.ALL, limit=args.recent_order_limit),
    )

    if not args.submit_test_order:
        return

    if args.limit_price is None:
        raise SystemExit("--submit-test-order requires --limit-price.")

    client_order_id = build_client_order_id(args.symbol, args.side)
    order = broker.submit_limit_order(
        symbol=args.symbol,
        side=args.side,
        qty=args.qty,
        limit_price=args.limit_price,
        client_order_id=client_order_id,
    )
    print_section("submitted_order", order)

    if args.cancel_after_submit:
        broker.cancel_order_by_id(str(order["id"]))
        print_section(
            "canceled_order",
            {
                "id": order["id"],
                "client_order_id": client_order_id,
            },
        )


if __name__ == "__main__":
    main()
