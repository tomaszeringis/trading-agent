import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.broker.base import BrokerAdapter
from app.core.config import settings
from app.data.provider import MarketDataProvider
from app.db.models import DBOrder, DBPortfolioSnapshot, DBSignal, DBTradeIntent
from app.models.domain import (
    OrderType,
    Quote,
    Side,
    TradeIntent,
)
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.strategies.base import Strategy


class TradingAgent:
    def __init__(
        self,
        data_provider: MarketDataProvider,
        broker: BrokerAdapter,
        portfolio: PortfolioService,
        risk_engine: RiskEngine,
    ):
        self.data_provider = data_provider
        self.broker = broker
        self.portfolio = portfolio
        self.risk = risk_engine
        self.daily_orders = 0
        self.current_date = datetime.now(timezone.utc).date()

    async def run_once(
        self, symbol: str, strategy: Strategy, db: Optional[Session] = None
    ) -> Dict[str, Any]:
        # Reset daily orders if new day
        now = datetime.now(timezone.utc)
        if self.current_date != now.date():
            self.current_date = now.date()
            self.daily_orders = 0

        # 1. Fetch latest data
        lookback = strategy.parameters.get("lookback_days", 5)
        bars = self.data_provider.get_bars(symbol, now - timedelta(days=lookback), now)

        if not bars:
            return {"status": "error", "message": "No market data available"}

        latest_bar = bars[-1]
        quote = Quote(
            symbol=symbol,
            timestamp=latest_bar.timestamp,
            bid=latest_bar.close * Decimal("0.999"),
            ask=latest_bar.close * Decimal("1.001"),
            bid_size=Decimal("100"),
            ask_size=Decimal("100"),
            provider="synthetic",
        )

        # 2. Strategy generation -> Signal
        signal = strategy.generate_signal(bars)

        # Persist Signal
        if db:
            db_signal = DBSignal(
                id=signal.signal_id,
                symbol=signal.symbol,
                side=signal.side,
                direction=signal.direction,
                strength=signal.strength,
                confidence=signal.confidence,
                timestamp=signal.timestamp,
                strategy_id=signal.strategy_id,
                evidence=signal.evidence.dict() if signal.evidence else None,
            )
            db.add(db_signal)
            db.commit()

        result = {
            "timestamp": now,
            "symbol": symbol,
            "signal": signal,
            "intent": None,
            "decision": None,
            "order": None,
        }

        if signal.side == Side.HOLD:
            return result

        # 3. Construct Trade Intent
        intent_id = str(uuid.uuid4())

        # Simple position sizing: target 10% of equity
        snapshot = self.portfolio.get_snapshot()
        target_notional = snapshot.total_equity * Decimal(str(settings.MAX_POSITION_PCT))
        quantity = target_notional / latest_bar.close
        quantity = Decimal(str(round(float(quantity), 4)))

        intent = TradeIntent(
            intent_id=intent_id,
            symbol=symbol,
            side=signal.side,
            requested_quantity=quantity,
            order_type=OrderType.MARKET,
            strategy_id=strategy.strategy_id,
            market_data_timestamp=latest_bar.timestamp,
            expires_at=now + timedelta(minutes=5),
            signal_id=signal.signal_id,
        )
        result["intent"] = intent

        # 4. Risk Evaluation
        pending_orders = await self.broker.get_open_orders()
        pending_intents = [
            TradeIntent(
                intent_id=o.intent_id,
                symbol=o.symbol,
                side=o.side,
                requested_quantity=o.quantity,
                order_type=o.order_type,
                strategy_id=o.strategy_id,
                market_data_timestamp=o.created_at,
                expires_at=o.created_at + timedelta(minutes=5),
            )
            for o in pending_orders
        ]

        decision = self.risk.evaluate(
            intent=intent,
            portfolio=snapshot,
            positions=self.portfolio.get_positions(),
            quote=quote,
            daily_order_count=self.daily_orders,
            pending_intents=pending_intents,
        )
        result["decision"] = decision

        # Persist Trade Intent
        if db:
            if decision.approved:
                status = (
                    "AWAITING_HUMAN_APPROVAL" if decision.requires_human_approval else "APPROVED"
                )
            else:
                status = "RISK_REJECTED"

            db_intent = DBTradeIntent(
                id=intent.intent_id,
                symbol=intent.symbol,
                side=intent.side,
                requested_quantity=(
                    float(intent.requested_quantity) if intent.requested_quantity else None
                ),
                requested_notional=(
                    float(intent.requested_notional) if intent.requested_notional else None
                ),
                order_type=intent.order_type,
                strategy_id=intent.strategy_id,
                market_data_timestamp=intent.market_data_timestamp,
                expires_at=intent.expires_at,
                signal_id=intent.signal_id,
                risk_decision=decision.model_dump(),
                status=status,
            )
            db.add(db_intent)
            db.commit()

        # 5. Broker Submission
        # In this PAPER MVP, we only submit if approved by risk AND no human approval is required.
        # Human approval flow happens out-of-band (e.g., via dashboard).
        if decision.approved and not decision.requires_human_approval:
            order = await self.broker.submit_order(intent)
            self.daily_orders += 1
            result["order"] = order

            # Persist Order
            if db:
                db_order = DBOrder(
                    id=order.id,
                    client_order_id=order.client_order_id,
                    intent_id=order.intent_id,
                    symbol=order.symbol,
                    side=order.side,
                    order_type=order.order_type,
                    quantity=float(order.quantity),
                    price=float(order.price) if order.price else None,
                    status=order.status,
                    strategy_id=order.strategy_id,
                    created_at=order.created_at,
                    updated_at=order.updated_at,
                    risk_decision=decision.model_dump(),
                )
                db.add(db_order)
                db.commit()

            # 6. Update Portfolio (Authoritative Broker State)
            # In a real app, this might happen via Webhook/Streaming.
            # For run_once, we reconcile after submission.
            broker_snapshot = await self.broker.get_account_snapshot()
            self.portfolio.cash = broker_snapshot.cash

            broker_positions = await self.broker.get_positions()
            self.portfolio.positions = {p.symbol: p for p in broker_positions}

            # Persist Snapshot
            if db:
                db_snapshot = DBPortfolioSnapshot(
                    timestamp=broker_snapshot.timestamp,
                    total_equity=float(broker_snapshot.total_equity),
                    cash=float(broker_snapshot.cash),
                    positions_value=float(broker_snapshot.positions_value),
                    unrealized_pnl=float(broker_snapshot.unrealized_pnl),
                    realized_pnl=float(broker_snapshot.realized_pnl),
                    gross_exposure=float(broker_snapshot.gross_exposure),
                    net_exposure=float(broker_snapshot.net_exposure),
                    drawdown=float(broker_snapshot.drawdown),
                    daily_pnl=float(broker_snapshot.daily_pnl),
                )
                db.add(db_snapshot)
                db.commit()

        return result
