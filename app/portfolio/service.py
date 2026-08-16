from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List

from app.models.domain import Fill, PortfolioSnapshot, Position, Side


class PortfolioService:
    def __init__(self, initial_cash: Decimal):
        self.cash = initial_cash
        self.positions: Dict[str, Position] = {}
        self.realized_pnl = Decimal("0")
        self.snapshots: List[PortfolioSnapshot] = []

    def update_with_fill(self, fill: Fill) -> None:
        symbol = fill.symbol
        if symbol not in self.positions:
            self.positions[symbol] = Position(
                symbol=symbol,
                quantity=Decimal("0"),
                average_price=Decimal("0"),
                current_price=fill.price,
                unrealized_pnl=Decimal("0"),
                realized_pnl=Decimal("0"),
                market_value=Decimal("0"),
            )

        pos = self.positions[symbol]

        # Deduct commission
        self.cash -= fill.commission

        if fill.side == Side.BUY:
            # Update average entry price and quantity
            new_total_cost = (pos.quantity * pos.average_price) + (fill.quantity * fill.price)
            pos.quantity += fill.quantity
            if pos.quantity > 0:
                pos.average_price = new_total_cost / pos.quantity
            self.cash -= fill.quantity * fill.price
        else:
            # Update quantity and realize P&L
            # P&L = (Sell Price - Average Buy Price) * Quantity
            pnl = (fill.price - pos.average_price) * fill.quantity
            self.realized_pnl += pnl
            pos.realized_pnl += pnl
            pos.quantity -= fill.quantity
            self.cash += fill.quantity * fill.price

            if pos.quantity == 0:
                pos.average_price = Decimal("0")

        self.update_market_prices({symbol: fill.price})

    def update_market_prices(self, prices: Dict[str, Decimal]) -> None:
        for symbol, price in prices.items():
            if symbol in self.positions:
                pos = self.positions[symbol]
                pos.current_price = price
                pos.market_value = pos.quantity * price
                if pos.quantity > 0:
                    pos.unrealized_pnl = (price - pos.average_price) * pos.quantity
                else:
                    pos.unrealized_pnl = Decimal("0")

    def get_snapshot(self) -> PortfolioSnapshot:
        positions_value = sum(pos.market_value for pos in self.positions.values())
        unrealized_pnl = sum(pos.unrealized_pnl for pos in self.positions.values())
        gross_exposure = sum(abs(pos.market_value) for pos in self.positions.values())
        total_equity = self.cash + positions_value

        snapshot = PortfolioSnapshot(
            timestamp=datetime.now(timezone.utc),
            total_equity=total_equity,
            cash=self.cash,
            positions_value=Decimal(str(positions_value)),
            unrealized_pnl=Decimal(str(unrealized_pnl)),
            realized_pnl=self.realized_pnl,
            gross_exposure=Decimal(str(gross_exposure)),
        )
        self.snapshots.append(snapshot)
        return snapshot

    def get_positions(self) -> List[Position]:
        return list(self.positions.values())
