from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.models.domain import OrderIntent, PortfolioSnapshot, Position, RiskDecision, Side


class RiskEngine:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.max_position_pct = Decimal(
            str(self.config.get("max_position_pct", settings.MAX_POSITION_PCT))
        )
        self.max_gross_exposure_pct = Decimal(
            str(self.config.get("max_gross_exposure_pct", settings.MAX_GROSS_EXPOSURE_PCT))
        )
        self.max_daily_loss_pct = Decimal(
            str(self.config.get("max_daily_loss_pct", settings.MAX_DAILY_LOSS_PCT))
        )
        self.max_orders_per_day = self.config.get("max_orders_per_day", settings.MAX_ORDERS_PER_DAY)
        self.trading_enabled = settings.TRADING_ENABLED
        self.live_trading_enabled = settings.LIVE_TRADING_ENABLED

    def evaluate(
        self,
        intent: OrderIntent,
        portfolio: PortfolioSnapshot,
        positions: List[Position],
        daily_order_count: int = 0,
    ) -> RiskDecision:
        if not self.trading_enabled:
            return RiskDecision(
                approved=False,
                reason_code="TRADING_DISABLED",
                message="Global trading kill switch is ON",
            )

        if self.live_trading_enabled:
            # SAFETY FIRST: Even if someone toggles this, we don't have a live broker yet.
            return RiskDecision(
                approved=False,
                reason_code="LIVE_TRADING_BLOCKED",
                message="Live trading is not supported in this MVP",
            )

        if intent.quantity <= 0:
            return RiskDecision(
                approved=False,
                reason_code="INVALID_QUANTITY",
                message="Order quantity must be positive",
            )

        if daily_order_count >= self.max_orders_per_day:
            return RiskDecision(
                approved=False,
                reason_code="MAX_ORDERS_EXCEEDED",
                message=f"Daily order limit of {self.max_orders_per_day} reached",
            )

        # Check notional value
        if not intent.price:
            return RiskDecision(
                approved=False,
                reason_code="MISSING_PRICE",
                message="Order intent must have a price for risk evaluation",
            )

        order_notional = intent.quantity * intent.price

        # Max position size check
        equity = portfolio.total_equity
        if order_notional > equity * self.max_position_pct:
            limit = equity * self.max_position_pct
            return RiskDecision(
                approved=False,
                reason_code="MAX_POSITION_EXCEEDED",
                message=f"Order notional {order_notional} exceeds max position limit of {limit}",
            )

        # Max gross exposure check
        current_exposure = portfolio.gross_exposure
        if intent.side == Side.BUY:
            new_exposure = current_exposure + order_notional
        else:
            # Assuming sell reduces exposure for long-only
            new_exposure = max(Decimal("0"), current_exposure - order_notional)

        if new_exposure > equity * self.max_gross_exposure_pct:
            limit = equity * self.max_gross_exposure_pct
            return RiskDecision(
                approved=False,
                reason_code="MAX_EXPOSURE_EXCEEDED",
                message=f"New gross exposure {new_exposure} exceeds limit of {limit}",
            )

        # Buying power check
        if intent.side == Side.BUY and order_notional > portfolio.cash:
            return RiskDecision(
                approved=False,
                reason_code="INSUFFICIENT_FUNDS",
                message=f"Insufficient cash: {portfolio.cash} < {order_notional}",
            )

        # Selling power check (long-only)
        if intent.side == Side.SELL:
            current_pos = next((p for p in positions if p.symbol == intent.symbol), None)
            qty_available = current_pos.quantity if current_pos else Decimal("0")
            if qty_available < intent.quantity:
                return RiskDecision(
                    approved=False,
                    reason_code="INSUFFICIENT_POSITION",
                    message=(
                        f"Insufficient position for {intent.symbol}: "
                        f"{qty_available} < {intent.quantity}"
                    ),
                )

        return RiskDecision(approved=True, message="Order approved by risk engine")
