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
        self.initial_equity = initial_cash
        self.max_equity = initial_cash

    def update_with_fill(self, fill: Fill) -> None:
        symbol = fill.symbol
        now = datetime.now(timezone.utc)
        if symbol not in self.positions:
            self.positions[symbol] = Position(
                symbol=symbol,
                quantity=Decimal("0"),
                average_price=Decimal("0"),
                current_price=fill.price,
                market_value=Decimal("0"),
                unrealized_pnl=Decimal("0"),
                realized_pnl=Decimal("0"),
                gross_exposure=Decimal("0"),
                net_exposure=Decimal("0"),
                last_updated=now,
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
            pnl = (fill.price - pos.average_price) * fill.quantity
            self.realized_pnl += pnl
            pos.realized_pnl += pnl
            pos.quantity -= fill.quantity
            self.cash += fill.quantity * fill.price

            if pos.quantity == 0:
                pos.average_price = Decimal("0")

        self.update_market_prices({symbol: fill.price})

    def update_market_prices(self, prices: Dict[str, Decimal]) -> None:
        now = datetime.now(timezone.utc)
        for symbol, price in prices.items():
            if symbol in self.positions:
                pos = self.positions[symbol]
                pos.current_price = price
                pos.market_value = pos.quantity * price
                pos.gross_exposure = abs(pos.market_value)
                pos.net_exposure = pos.market_value
                pos.last_updated = now
                if pos.quantity != 0:
                    pos.unrealized_pnl = (price - pos.average_price) * pos.quantity
                else:
                    pos.unrealized_pnl = Decimal("0")

    def get_snapshot(self) -> PortfolioSnapshot:
        positions_value = sum(pos.market_value for pos in self.positions.values())
        unrealized_pnl = sum(pos.unrealized_pnl for pos in self.positions.values())
        gross_exposure = sum(pos.gross_exposure for pos in self.positions.values())
        net_exposure = sum(pos.net_exposure for pos in self.positions.values())
        total_equity = self.cash + positions_value

        self.max_equity = max(self.max_equity, total_equity)
        drawdown = (
            (self.max_equity - total_equity) / self.max_equity
            if self.max_equity > 0
            else Decimal("0")
        )

        snapshot = PortfolioSnapshot(
            timestamp=datetime.now(timezone.utc),
            total_equity=total_equity,
            cash=self.cash,
            positions_value=positions_value,
            unrealized_pnl=unrealized_pnl,
            realized_pnl=self.realized_pnl,
            gross_exposure=gross_exposure,
            net_exposure=net_exposure,
            drawdown=drawdown,
            daily_pnl=total_equity - self.initial_equity,  # Simplified daily P&L
        )
        self.snapshots.append(snapshot)
        return snapshot

    def get_positions(self) -> List[Position]:
        return list(self.positions.values())
