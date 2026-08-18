from decimal import Decimal
from typing import Optional

from app.core.config import settings
from app.models.domain import PortfolioSnapshot


class PositionSizer:
    def calculate_quantity(
        self,
        symbol: str,
        price: Decimal,
        portfolio: PortfolioSnapshot,
        notional_override: Optional[Decimal] = None,
    ) -> Decimal:
        """
        Calculates the quantity for a trade based on settings or override.
        Clamps to MAX_SINGLE_TRADE_NOTIONAL.
        Returns 0 if below MIN_ORDER_NOTIONAL.
        """
        if price <= 0:
            return Decimal("0")

        # 1. Base notional
        if notional_override:
            notional = notional_override
        else:
            equity = portfolio.total_equity
            notional = equity * Decimal(str(settings.DEFAULT_POSITION_SIZE_PCT))

        # 2. Clamp to max allowed single trade notional
        notional = min(notional, settings.MAX_SINGLE_TRADE_NOTIONAL)

        # 3. Check minimum
        if notional < settings.MIN_ORDER_NOTIONAL:
            return Decimal("0")

        # 4. Calculate quantity
        # For simplicity in this MVP, we use Decimal division.
        # Real-world might need to handle lot sizes/increment from Instrument.
        quantity = notional / price

        # Round down to 4 decimal places for Alpaca/fractional support
        return quantity.quantize(Decimal("0.0001"))
