import datetime
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional

import pandas as pd

from app.broker.paper import PaperBroker
from app.models.domain import Bar, Fill, Order, OrderIntent, OrderStatus, OrderType, Side
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.strategies.base import Strategy


class BacktestEngine:
    def __init__(
        self,
        initial_cash: Decimal = Decimal("100000.0"),
        commission_pct: Decimal = Decimal("0.001"),
        slippage_pct: Decimal = Decimal("0.0005"),
    ):
        self.initial_cash = initial_cash
        self.portfolio = PortfolioService(initial_cash)
        self.broker = PaperBroker(commission_pct, slippage_pct)
        self.risk = RiskEngine()
        self.daily_orders = 0
        self.current_date: Optional[datetime.date] = None

    def run(self, symbol: str, bars: List[Bar], strategy: Strategy) -> Dict[str, Any]:
        results = []

        for i in range(1, len(bars)):
            # Look-ahead bias prevention: Use only data up to i-1 for signal
            historical_bars = bars[:i]
            current_bar = bars[i]

            # Reset daily order count if date changes
            if self.current_date != current_bar.timestamp.date():
                self.current_date = current_bar.timestamp.date()
                self.daily_orders = 0

            signal = strategy.generate_signal(historical_bars)

            if signal.side != Side.HOLD:
                # Simple position sizing: 10% of equity
                snapshot = self.portfolio.get_snapshot()
                target_notional = snapshot.total_equity * Decimal("0.1")
                quantity = target_notional / current_bar.open
                quantity = Decimal(str(round(float(quantity), 2)))

                if quantity > 0:
                    intent = OrderIntent(
                        symbol=symbol,
                        side=signal.side,
                        order_type=OrderType.MARKET,
                        quantity=quantity,
                        price=current_bar.open,  # Execute at next bar's open
                        strategy_id=strategy.strategy_id,
                    )

                    decision = self.risk.evaluate(
                        intent, snapshot, self.portfolio.get_positions(), self.daily_orders
                    )

                    order = Order(
                        id=str(uuid.uuid4()),
                        symbol=symbol,
                        side=intent.side,
                        order_type=intent.order_type,
                        quantity=intent.quantity,
                        price=intent.price,
                        status=OrderStatus.ACCEPTED if decision.approved else OrderStatus.REJECTED,
                        strategy_id=intent.strategy_id,
                        created_at=current_bar.timestamp,
                        risk_decision=decision,
                    )

                    if decision.approved:
                        self.daily_orders += 1
                        self.broker.submit_order(order)

                        # Process fills
                        for fill in self.broker.get_fills():
                            if fill.order_id == order.id:
                                self.portfolio.update_with_fill(fill)

            # Update market prices at each bar
            self.portfolio.update_market_prices({symbol: current_bar.close})
            results.append(self.portfolio.get_snapshot())

        return self._calculate_metrics(results, self.broker.get_fills())

    def _calculate_metrics(self, snapshots: List[Any], fills: List[Fill]) -> Dict[str, Any]:
        if not snapshots:
            return {}

        df = pd.DataFrame([s.model_dump() for s in snapshots])
        df["returns"] = df["total_equity"].pct_change()

        total_return = (df["total_equity"].iloc[-1] - self.initial_cash) / self.initial_cash

        # Max Drawdown
        rolling_max = df["total_equity"].cummax()
        drawdown = (df["total_equity"] - rolling_max) / rolling_max
        max_drawdown = drawdown.min()

        return {
            "initial_cash": self.initial_cash,
            "final_equity": df["total_equity"].iloc[-1],
            "total_return": float(total_return),
            "max_drawdown": float(max_drawdown),
            "number_of_trades": len(fills),
            "equity_curve": df[["timestamp", "total_equity"]].to_dict(orient="records"),
            "fills": [f.model_dump() for f in fills],
        }
