import datetime
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional

import pandas as pd

from app.broker.paper import PaperBroker
from app.models.domain import (
    Bar,
    Fill,
    OrderType,
    Quote,
    Side,
    TradeIntent,
)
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
        self.broker = PaperBroker(initial_cash, commission_pct, slippage_pct)
        # Disable staleness checks for backtesting
        self.risk = RiskEngine(config={"stale_data_timeout": 86400 * 365})
        self.daily_orders = 0
        self.current_date: Optional[datetime.date] = None

    async def run(self, symbol: str, bars: List[Bar], strategy: Strategy) -> Dict[str, Any]:
        results = []

        for i in range(1, len(bars)):
            # Look-ahead bias prevention: Use only data up to i-1 for signal
            historical_bars = bars[:i]
            current_bar = bars[i]

            # Construct a quote for the risk engine based on the bar we are about to trade on
            quote = Quote(
                symbol=symbol,
                timestamp=current_bar.timestamp,
                bid=current_bar.open * Decimal("0.999"),
                ask=current_bar.open * Decimal("1.001"),
                bid_size=Decimal("100"),
                ask_size=Decimal("100"),
                provider="backtest",
            )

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
                quantity = Decimal(str(round(float(quantity), 4)))

                if quantity > 0:
                    intent = TradeIntent(
                        intent_id=str(uuid.uuid4()),
                        symbol=symbol,
                        side=signal.side,
                        requested_quantity=quantity,
                        order_type=OrderType.MARKET,
                        strategy_id=strategy.strategy_id,
                        market_data_timestamp=historical_bars[-1].timestamp,
                        expires_at=current_bar.timestamp + datetime.timedelta(minutes=5),
                        signal_id=signal.signal_id,
                    )

                    # For backtesting, we skip pending intent checks or use what's in the broker
                    decision = self.risk.evaluate(
                        intent=intent,
                        portfolio=snapshot,
                        positions=self.portfolio.get_positions(),
                        quote=quote,
                        daily_order_count=self.daily_orders,
                        pending_intents=[],  # Simplified for backtest
                        current_time=current_bar.timestamp,
                    )

                    if decision.approved:
                        self.daily_orders += 1
                        # We execute at the open of the current_bar
                        # The PaperBroker simulate_execution will use the current_bar.open
                        # if we set it

                        # We need to temporarily set the price in the intent or use a limit_price
                        intent.limit_price = current_bar.open

                        await self.broker.submit_order(intent)

                        # Reconcile portfolio from broker authoritative state
                        broker_snapshot = await self.broker.get_account_snapshot()
                        self.portfolio.cash = broker_snapshot.cash
                        self.portfolio.positions = {
                            p.symbol: p for p in await self.broker.get_positions()
                        }

            # Update market prices at each bar's close
            self.portfolio.update_market_prices({symbol: current_bar.close})
            results.append(self.portfolio.get_snapshot())

        return self._calculate_metrics(results, await self.broker.get_fills())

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
