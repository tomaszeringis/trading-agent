from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set

from app.core.config import settings
from app.models.domain import (
    PortfolioSnapshot,
    Position,
    Quote,
    RiskDecision,
    Side,
    TradeIntent,
)


class RiskEngine:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self._load_config()
        self.processed_intent_ids: Set[str] = set()

    def _load_config(self) -> None:
        self.max_position_pct = Decimal(
            str(self.config.get("max_position_pct", settings.MAX_POSITION_PCT))
        )
        self.max_position_notional = Decimal(
            str(self.config.get("max_position_notional", settings.MAX_POSITION_NOTIONAL))
        )
        self.max_gross_exposure_pct = Decimal(
            str(self.config.get("max_gross_exposure_pct", settings.MAX_GROSS_EXPOSURE_PCT))
        )
        self.max_net_exposure_pct = Decimal(
            str(self.config.get("max_net_exposure_pct", settings.MAX_NET_EXPOSURE_PCT))
        )
        self.max_daily_loss_pct = Decimal(
            str(self.config.get("max_daily_loss_pct", settings.MAX_DAILY_LOSS_PCT))
        )
        self.max_drawdown_pct = Decimal(
            str(self.config.get("max_drawdown_pct", settings.MAX_DRAWDOWN_PCT))
        )
        self.max_orders_per_day = int(
            self.config.get("max_orders_per_day", settings.MAX_ORDERS_PER_DAY)
        )
        self.allowed_symbols = set(self.config.get("allowed_symbols", settings.ALLOWED_SYMBOLS))
        self.stale_data_timeout = int(
            self.config.get("stale_data_timeout", settings.STALE_DATA_TIMEOUT_SECONDS)
        )
        self.max_spread_pct = Decimal(
            str(self.config.get("max_spread_pct", settings.MAX_SPREAD_PCT))
        )

        self.trading_enabled = settings.TRADING_ENABLED
        self.live_trading_enabled = settings.LIVE_TRADING_ENABLED

    def evaluate(
        self,
        intent: TradeIntent,
        portfolio: PortfolioSnapshot,
        positions: List[Position],
        quote: Optional[Quote] = None,
        daily_order_count: int = 0,
        pending_intents: List[TradeIntent] = None,
        current_time: Optional[datetime] = None,
    ) -> RiskDecision:
        reason_codes = []
        pending_intents = pending_intents or []
        now = current_time or datetime.now(timezone.utc)

        # 1. Global Kill Switch
        if not self.trading_enabled:
            return RiskDecision(
                approved=False,
                reason_codes=["TRADING_DISABLED"],
                message="Global trading kill switch is ON",
            )

        if self.live_trading_enabled:
            return RiskDecision(
                approved=False,
                reason_codes=["LIVE_TRADING_BLOCKED"],
                message="Live trading is not supported",
            )

        # 2. Duplicate Intent Prevention
        if intent.intent_id in self.processed_intent_ids:
            return RiskDecision(
                approved=False,
                reason_codes=["DUPLICATE_INTENT"],
                message=f"Intent {intent.intent_id} already processed",
            )

        # 3. Symbol Universe
        if intent.symbol not in self.allowed_symbols:
            reason_codes.append("SYMBOL_NOT_ALLOWED")

        # 4. Invalid Quantity
        qty = intent.requested_quantity or Decimal("0")
        if qty <= 0 and not intent.requested_notional:
            reason_codes.append("INVALID_QUANTITY")

        # 5. Stale Intent/Data
        if intent.expires_at < now:
            reason_codes.append("INTENT_EXPIRED")

        if (now - intent.market_data_timestamp).total_seconds() > self.stale_data_timeout:
            reason_codes.append("STALE_MARKET_DATA")

        # 6. Quote Checks (if available)
        price = Decimal("0")
        if quote:
            if (now - quote.timestamp).total_seconds() > self.stale_data_timeout:
                reason_codes.append("STALE_QUOTE")

            spread = (quote.ask - quote.bid) / quote.bid if quote.bid > 0 else Decimal("0")
            if spread > self.max_spread_pct:
                reason_codes.append("EXCESSIVE_SPREAD")

            price = (quote.ask + quote.bid) / 2
        elif intent.limit_price:
            price = intent.limit_price

        if price <= 0:
            reason_codes.append("MISSING_PRICE")
            return RiskDecision(
                approved=False,
                reason_codes=reason_codes,
                message="Risk evaluation requires valid price",
            )

        # 7. Order Notional & Quantity Calculation
        if not qty and intent.requested_notional:
            qty = intent.requested_notional / price

        order_notional = qty * price

        # 8. Daily Limits
        if daily_order_count >= self.max_orders_per_day:
            reason_codes.append("MAX_ORDERS_EXCEEDED")

        if portfolio.daily_pnl < -(portfolio.total_equity * self.max_daily_loss_pct):
            reason_codes.append("MAX_DAILY_LOSS_EXCEEDED")

        if portfolio.drawdown > self.max_drawdown_pct:
            reason_codes.append("MAX_DRAWDOWN_EXCEEDED")

        # 9. Position & Exposure Limits
        equity = portfolio.total_equity
        if equity <= 0:
            return RiskDecision(
                approved=False,
                reason_codes=["ZERO_EQUITY"],
                message="Portfolio equity is zero or negative",
            )

        # Max Position Size
        if order_notional > equity * self.max_position_pct:
            reason_codes.append("MAX_POSITION_PCT_EXCEEDED")

        if order_notional > self.max_position_notional:
            reason_codes.append("MAX_POSITION_NOTIONAL_EXCEEDED")

        # Max Exposure
        current_gross = portfolio.gross_exposure
        current_net = portfolio.net_exposure

        if intent.side == Side.BUY:
            new_gross = current_gross + order_notional
            new_net = current_net + order_notional
        else:
            new_gross = max(Decimal("0"), current_gross - order_notional)
            new_net = current_net - order_notional

        if new_gross > equity * self.max_gross_exposure_pct:
            reason_codes.append("MAX_GROSS_EXPOSURE_EXCEEDED")

        if abs(new_net) > equity * self.max_net_exposure_pct:
            reason_codes.append("MAX_NET_EXPOSURE_EXCEEDED")

        # 10. Buying Power
        if intent.side == Side.BUY and order_notional > portfolio.cash:
            reason_codes.append("INSUFFICIENT_BUYING_POWER")

        # 11. Selling Power (assuming long-only MVP)
        if intent.side == Side.SELL:
            current_pos = next((p for p in positions if p.symbol == intent.symbol), None)
            qty_available = current_pos.quantity if current_pos else Decimal("0")

            # Subtract pending sell orders for the same symbol
            pending_sell_qty = sum(
                i.requested_quantity
                for i in pending_intents
                if i.symbol == intent.symbol and i.side == Side.SELL
            )
            qty_available -= pending_sell_qty

            if qty_available < qty:
                reason_codes.append("INSUFFICIENT_POSITION")

        # Final Decision
        approved = len(reason_codes) == 0
        message = (
            "Order approved by risk engine"
            if approved
            else f"Risk rejection: {', '.join(reason_codes)}"
        )

        decision = RiskDecision(
            approved=approved,
            reason_codes=reason_codes,
            message=message,
            approved_quantity=qty if approved else Decimal("0"),
            metrics={
                "order_notional": float(order_notional),
                "new_gross_exposure": float(new_gross),
                "new_net_exposure": float(new_net),
                "daily_order_count": daily_order_count,
            },
            requires_human_approval=intent.requires_human_approval,
        )

        if approved:
            self.processed_intent_ids.add(intent.intent_id)

        return decision
