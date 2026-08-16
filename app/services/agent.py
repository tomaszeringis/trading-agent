import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict

from app.broker.base import Broker
from app.core.config import settings
from app.data.provider import MarketDataProvider
from app.models.domain import Order, OrderIntent, OrderStatus, OrderType, Side
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.strategies.base import Strategy


class TradingAgent:
    def __init__(
        self,
        data_provider: MarketDataProvider,
        broker: Broker,
        portfolio: PortfolioService,
        risk_engine: RiskEngine,
    ):
        self.data_provider = data_provider
        self.broker = broker
        self.portfolio = portfolio
        self.risk = risk_engine
        self.daily_orders = 0
        self.current_date = datetime.now(timezone.utc).date()

    def run_once(self, symbol: str, strategy: Strategy) -> Dict[str, Any]:
        # Reset daily orders if new day
        now = datetime.now(timezone.utc)
        if self.current_date != now.date():
            self.current_date = now.date()
            self.daily_orders = 0

        # 1. Fetch latest data
        # In a real app, we'd fetch enough bars for the indicators
        default_start = now - datetime(2020, 1, 1, tzinfo=timezone.utc)
        lookback = strategy.parameters.get("lookback", default_start)
        bars = self.data_provider.get_bars(symbol, now - lookback, now)

        if not bars:
            return {"status": "error", "message": "No market data available"}

        # 2. Strategy generation
        signal = strategy.generate_signal(bars)

        result = {
            "timestamp": now,
            "symbol": symbol,
            "signal": signal.side,
            "price": bars[-1].close,
            "decision": None,
            "order": None,
        }

        if signal.side == Side.HOLD:
            return result

        # 3. Position sizing (10% of equity)
        snapshot = self.portfolio.get_snapshot()
        target_notional = snapshot.total_equity * Decimal(str(settings.MAX_POSITION_PCT))
        quantity = target_notional / bars[-1].close
        quantity = Decimal(str(round(float(quantity), 2)))

        if quantity <= 0:
            return result

        # 4. Construct Order Intent
        intent = OrderIntent(
            symbol=symbol,
            side=signal.side,
            order_type=OrderType.MARKET,
            quantity=quantity,
            price=bars[-1].close,
            strategy_id=strategy.strategy_id,
        )

        # 5. Risk Evaluation
        decision = self.risk.evaluate(
            intent, snapshot, self.portfolio.get_positions(), self.daily_orders
        )
        result["decision"] = decision

        # 6. Broker Submission
        order = Order(
            id=str(uuid.uuid4()),
            symbol=symbol,
            side=intent.side,
            order_type=intent.order_type,
            quantity=intent.quantity,
            price=intent.price,
            status=OrderStatus.ACCEPTED if decision.approved else OrderStatus.REJECTED,
            strategy_id=intent.strategy_id,
            created_at=now,
            risk_decision=decision,
        )

        if decision.approved:
            self.daily_orders += 1
            self.broker.submit_order(order)

            # 7. Update Portfolio with Fills
            for fill in self.broker.get_fills():
                if fill.order_id == order.id:
                    self.portfolio.update_with_fill(fill)

            result["order"] = order

        # Update current market price in portfolio
        self.portfolio.update_market_prices({symbol: bars[-1].close})

        return result
