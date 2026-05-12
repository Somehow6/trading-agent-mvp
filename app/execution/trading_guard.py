from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.repositories import SystemControlRepository
from app.db.session import session_scope

SessionFactory = Callable[[], AbstractContextManager[Session]]


@dataclass(frozen=True)
class GuardCheck:
    name: str
    passed: bool
    reason: str


@dataclass(frozen=True)
class ExecutionGuardResult:
    allowed: bool
    reason: str
    checks: list[GuardCheck]
    control: dict[str, Any]
    clock: dict[str, Any] | None = None
    account: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "checks": [asdict(check) for check in self.checks],
            "control": self.control,
            "clock": self.clock,
            "account": self.account,
        }


class TradingGuard:
    def __init__(
        self,
        *,
        broker=None,
        settings: Settings | None = None,
        session_factory: SessionFactory = session_scope,
    ):
        self.broker = broker
        self.settings = settings or get_settings()
        self.session_factory = session_factory

    def get_auto_trading_control(self) -> dict[str, Any]:
        with self.session_factory() as session:
            return SystemControlRepository(session).get_auto_trading_control(
                default_enabled=self.settings.auto_trading_enabled,
            )

    def set_auto_trading_enabled(
        self,
        *,
        enabled: bool,
        reason: str,
        updated_by: str = "dashboard",
    ) -> dict[str, Any]:
        with self.session_factory() as session:
            return SystemControlRepository(session).set_auto_trading_enabled(
                enabled=enabled,
                reason=reason,
                updated_by=updated_by,
            )

    def check_paper_execution_allowed(
        self,
        *,
        control: dict[str, Any] | None = None,
    ) -> ExecutionGuardResult:
        checks: list[GuardCheck] = []
        control = control or self.get_auto_trading_control()
        clock: dict[str, Any] | None = None
        account_payload: dict[str, Any] | None = None

        trading_mode_ok = self.settings.trading_mode == "paper_auto"
        checks.append(
            GuardCheck(
                name="trading_mode",
                passed=trading_mode_ok,
                reason=(
                    "TRADING_MODE=paper_auto"
                    if trading_mode_ok
                    else f"当前模式是 {self.settings.trading_mode}，不会自动下单。"
                ),
            )
        )

        control_enabled = bool(control.get("enabled", self.settings.auto_trading_enabled))
        checks.append(
            GuardCheck(
                name="kill_switch",
                passed=control_enabled,
                reason=(
                    "自动下单开关已开启" if control_enabled else "自动下单已被 Kill Switch 暂停。"
                ),
            )
        )

        if self.settings.require_market_open_for_paper_execution:
            try:
                clock = self.broker.get_clock() if self.broker is not None else None
                market_open = bool(clock and clock.get("is_open"))
                next_open = clock.get("next_open") if clock else None
                checks.append(
                    GuardCheck(
                        name="market_clock",
                        passed=market_open,
                        reason=(
                            "Alpaca market clock 显示美股已开盘。"
                            if market_open
                            else f"美股当前未开盘；下次开盘：{next_open or '未知'}。"
                        ),
                    )
                )
            except Exception as exc:
                checks.append(
                    GuardCheck(
                        name="market_clock",
                        passed=False,
                        reason=f"无法读取 Alpaca market clock：{exc}",
                    )
                )
        else:
            checks.append(
                GuardCheck(
                    name="market_clock",
                    passed=True,
                    reason="已关闭开盘时段校验。",
                )
            )

        try:
            account = self.broker.get_account_summary() if self.broker is not None else None
            if account is None:
                checks.append(
                    GuardCheck(
                        name="account_status",
                        passed=True,
                        reason="未配置 broker，跳过账户阻断检查。",
                    )
                )
            else:
                account_payload = {
                    "status": account.status,
                    "trading_blocked": account.trading_blocked,
                    "account_blocked": account.account_blocked,
                    "transfers_blocked": account.transfers_blocked,
                }
                account_ok = not account.trading_blocked and not account.account_blocked
                checks.append(
                    GuardCheck(
                        name="account_status",
                        passed=account_ok,
                        reason="账户允许交易" if account_ok else "Alpaca 账户被限制交易。",
                    )
                )
        except AttributeError:
            checks.append(
                GuardCheck(
                    name="account_status",
                    passed=True,
                    reason="测试 broker 未实现账户状态，已跳过。",
                )
            )
        except Exception as exc:
            checks.append(
                GuardCheck(
                    name="account_status",
                    passed=False,
                    reason=f"无法读取 Alpaca 账户状态：{exc}",
                )
            )

        failed = [check for check in checks if not check.passed]
        allowed = not failed
        reason = "允许提交 Alpaca Paper 订单。" if allowed else failed[0].reason
        return ExecutionGuardResult(
            allowed=allowed,
            reason=reason,
            checks=checks,
            control=control,
            clock=clock,
            account=account_payload,
        )
