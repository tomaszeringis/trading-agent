import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.broker.base import BrokerAdapter
from app.core.config import settings
from app.data.provider import MarketDataProvider
from app.db.models import DBOperationalEvent, DBOrder, DBRadarEvent, DBTradeIntent
from app.models.domain import OrderStatus, OrderType, Quote, Side, TradeIntent, transition_order
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.services.sizing import PositionSizer


class ExecutionService:
    def __init__(
        self,
        data_provider: MarketDataProvider,
        broker: BrokerAdapter,
        portfolio: PortfolioService,
        risk_engine: RiskEngine,
        sizer: PositionSizer,
    ):
        self.data_provider = data_provider
        self.broker = broker
        self.portfolio = portfolio
        self.risk = risk_engine
        self.sizer = sizer

    def _make_json_safe(self, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: self._make_json_safe(v) for k, v in data.items()}
        elif isinstance(data, list):
            return [self._make_json_safe(v) for v in data]
        elif isinstance(data, Decimal):
            return float(data)
        return data

    def _ensure_aware(self, dt: datetime) -> datetime:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt

    async def create_intent_from_radar(self, event_id: str, db: Session) -> TradeIntent:
        # 1. Load Event
        db_event = db.query(DBRadarEvent).filter(DBRadarEvent.id == event_id).first()
        if not db_event:
            raise ValueError(f"Radar event {event_id} not found")

        # 2. Verify expiry
        if db_event.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
            raise ValueError(f"Radar event {event_id} has expired")

        # 3. Check for existing active intent (Idempotency)
        existing = (
            db.query(DBTradeIntent)
            .filter(
                DBTradeIntent.radar_event_id == event_id,
                DBTradeIntent.status.in_(["CREATED", "AWAITING_APPROVAL", "APPROVED"]),
            )
            .first()
        )
        if existing:
            # Return existing intent as domain model
            return self._map_db_to_domain_intent(existing)

        # 4. Fetch fresh market price
        symbol = db_event.symbol
        now = datetime.now(timezone.utc)
        bars = self.data_provider.get_bars(symbol, now - timedelta(minutes=15), now)
        if not bars:
            raise ValueError(f"No fresh market data for {symbol}")

        latest_bar = bars[-1]
        price = latest_bar.close

        # Verify freshness
        if (now - latest_bar.timestamp).total_seconds() > settings.STALE_DATA_TIMEOUT_SECONDS:
            raise ValueError(f"Market data for {symbol} is stale")

        # 5. Map direction (Conservative)
        side = db_event.direction
        if side == Side.SELL:
            # Check if we have a position
            positions = self.portfolio.get_positions()
            if symbol not in positions or positions[symbol].quantity <= 0:
                raise ValueError(f"No position in {symbol} to sell (Shorting not supported)")

        # 6. Position Sizing
        portfolio_snapshot = self.portfolio.get_snapshot()
        quantity = self.sizer.calculate_quantity(symbol, price, portfolio_snapshot)
        if quantity <= 0:
            raise ValueError(f"Calculated quantity is 0 for {symbol}")

        # 7. Construct Trade Intent
        intent_id = str(uuid.uuid4())
        intent = TradeIntent(
            intent_id=intent_id,
            symbol=symbol,
            side=side,
            requested_quantity=quantity,
            order_type=OrderType.MARKET,
            strategy_id=db_event.strategy_id,
            market_data_timestamp=latest_bar.timestamp,
            expires_at=now + timedelta(seconds=settings.TRADE_INTENT_TTL_SECONDS),
            requires_human_approval=True,
            radar_event_id=event_id,
            radar_score=db_event.severity,
            features=db_event.features,
            conditions=db_event.conditions,
        )

        # 8. Run Risk Engine
        quote = self._create_quote_from_bar(latest_bar)
        pending_intents = await self._get_pending_intents()

        decision = self.risk.evaluate(
            intent=intent,
            portfolio=portfolio_snapshot,
            positions=self.portfolio.get_positions(),
            quote=quote,
            daily_order_count=0,  # Simplified
            pending_intents=pending_intents,
        )

        # 9. Persist Intent
        status = "RISK_REJECTED"
        if decision.approved:
            status = "AWAITING_APPROVAL" if decision.requires_human_approval else "APPROVED"

        db_intent = DBTradeIntent(
            id=intent.intent_id,
            symbol=intent.symbol,
            side=intent.side,
            requested_quantity=float(intent.requested_quantity),
            order_type=intent.order_type,
            strategy_id=intent.strategy_id,
            market_data_timestamp=intent.market_data_timestamp,
            expires_at=intent.expires_at,
            radar_event_id=intent.radar_event_id,
            radar_score=intent.radar_score,
            features=self._make_json_safe(intent.features),
            conditions=intent.conditions,
            risk_decision=self._make_json_safe(decision.model_dump()),
            status=status,
        )
        db.add(db_intent)
        db.commit()

        return intent

    def _log_event(
        self,
        db: Session,
        severity: str,
        event_type: str,
        message: str,
        symbol: Optional[str] = None,
        order_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ):
        event = DBOperationalEvent(
            id=str(uuid.uuid4()),
            timestamp=datetime.now(timezone.utc),
            severity=severity,
            component="Execution",
            event_type=event_type,
            symbol=symbol,
            order_id=order_id,
            message=message,
            details=details,
        )
        db.add(event)

    async def approve_intent(self, intent_id: str, db: Session) -> Dict[str, Any]:
        """
        Operator approves an intent. Performs fresh risk re-check.
        """
        db_intent = db.query(DBTradeIntent).filter(DBTradeIntent.id == intent_id).first()
        if not db_intent:
            raise ValueError(f"Intent {intent_id} not found")

        if db_intent.status not in ["AWAITING_APPROVAL", "SUBMITTING", "FAILED"]:
            raise ValueError(f"Intent {intent_id} is in status {db_intent.status}, cannot approve")

        # 1. Reload & Verify not expired
        now = datetime.now(timezone.utc)
        if db_intent.expires_at.replace(tzinfo=timezone.utc) < now:
            db_intent.status = "EXPIRED"
            db.commit()
            self._log_event(
                db,
                "WARNING",
                "INTENT_EXPIRED",
                f"Intent {intent_id} expired",
                symbol=db_intent.symbol,
            )
            raise ValueError(f"Intent {intent_id} has expired")

        # 2. Fetch fresh quote
        symbol = db_intent.symbol
        bars = self.data_provider.get_bars(symbol, now - timedelta(minutes=15), now)
        if not bars:
            raise ValueError(f"No fresh market data for {symbol}")
        latest_bar = bars[-1]

        # Freshness Check
        if (now - latest_bar.timestamp).total_seconds() > settings.STALE_DATA_TIMEOUT_SECONDS:
            self._log_event(
                db, "ERROR", "STALE_DATA", f"Market data for {symbol} is stale", symbol=symbol
            )
            raise ValueError(
                f"Market data for {symbol} is stale "
                f"({int((now - latest_bar.timestamp).total_seconds())}s old)"
            )

        quote = self._create_quote_from_bar(latest_bar)

        # 3. Re-check Kill Switch & Risk
        portfolio_snapshot = self.portfolio.get_snapshot()
        intent = self._map_db_to_domain_intent(db_intent)
        pending_intents = await self._get_pending_intents()

        decision = self.risk.evaluate(
            intent=intent,
            portfolio=portfolio_snapshot,
            positions=self.portfolio.get_positions(),
            quote=quote,
            daily_order_count=0,  # Should fetch real count if possible
            pending_intents=pending_intents,
        )

        if not decision.approved:
            db_intent.status = "RISK_REJECTED"
            db_intent.risk_decision = self._make_json_safe(decision.model_dump())
            db.commit()
            self._log_event(
                db, "WARNING", "RISK_REJECTED", f"Risk rejected intent {intent_id}", symbol=symbol
            )
            return {"status": "RISK_REJECTED", "decision": decision}

        # 4. Check for already submitted order (Idempotency / Recovery)
        client_order_id = f"coid_{intent.intent_id}"
        existing_order = await self.broker.get_order_by_client_id(client_order_id)
        if existing_order:
            self._log_event(
                db,
                "INFO",
                "ORDER_RECOVERED",
                f"Order for intent {intent_id} already exists in broker",
                order_id=existing_order.id,
            )
            # Sync to DB if missing
            db_order = db.query(DBOrder).filter(DBOrder.client_order_id == client_order_id).first()
            if not db_order:
                db_order = DBOrder(
                    id=existing_order.id,
                    client_order_id=existing_order.client_order_id,
                    intent_id=existing_order.intent_id,
                    symbol=existing_order.symbol,
                    side=existing_order.side,
                    order_type=existing_order.order_type,
                    quantity=float(existing_order.quantity),
                    price=float(existing_order.price) if existing_order.price else None,
                    status=existing_order.status,
                    strategy_id=existing_order.strategy_id,
                    created_at=existing_order.created_at,
                    updated_at=existing_order.updated_at,
                    broker_order_id=existing_order.broker_order_id,
                    risk_decision=self._make_json_safe(decision.model_dump()),
                )
                db.add(db_order)

            db_intent.status = "SUBMITTING"
            db.commit()
            return {"status": "SUCCESS", "order_id": existing_order.id, "recovered": True}

        # 5. Submit to Broker
        db_intent.status = "APPROVED"
        db.commit()

        try:
            order = await self.broker.submit_order(intent)

            # Persist Order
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
                broker_order_id=order.broker_order_id,
                risk_decision=self._make_json_safe(decision.model_dump()),
            )
            db.add(db_order)

            db_intent.status = "SUBMITTING"
            db.commit()
            self._log_event(
                db,
                "INFO",
                "ORDER_SUBMITTED",
                f"Submitted order {order.id} for intent {intent_id}",
                symbol=symbol,
                order_id=order.id,
            )

            return {"status": "SUCCESS", "order_id": order.id}
        except Exception as e:
            db_intent.status = "FAILED"
            db.commit()
            self._log_event(
                db,
                "ERROR",
                "SUBMISSION_FAILED",
                f"Broker submission failed for intent {intent_id}: {e}",
                symbol=symbol,
            )
            raise e

    async def cancel_order(self, order_id: str, db: Session) -> Dict[str, Any]:
        """
        Safe cancellation workflow.
        """
        db_order = db.query(DBOrder).filter(DBOrder.id == order_id).first()
        if not db_order:
            raise ValueError(f"Order {order_id} not found")

        # 1. Verify ownership
        if not db_order.client_order_id.startswith("coid_"):
            raise ValueError(f"Cannot cancel external order {order_id}")

        # 2. Check status
        if db_order.status in [
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
        ]:
            return {"status": "ALREADY_TERMINAL", "order_status": db_order.status}

        # 3. Request Cancel from Broker
        try:
            # We don't transition locally yet, wait for broker confirmation or reconciliation
            # but we can mark as CANCEL_PENDING to prevent double clicks
            if db_order.status != OrderStatus.CANCEL_PENDING:
                transition_order(db_order, OrderStatus.CANCEL_PENDING)
                db.commit()

            success = await self.broker.cancel_order(db_order.broker_order_id or db_order.id)
            if success:
                self._log_event(
                    db,
                    "INFO",
                    "CANCEL_REQUESTED",
                    f"Cancel requested for order {order_id}",
                    order_id=order_id,
                )
                return {"status": "CANCEL_REQUESTED"}
            else:
                self._log_event(
                    db,
                    "WARNING",
                    "CANCEL_FAILED",
                    f"Broker rejected cancel for order {order_id}",
                    order_id=order_id,
                )
                return {"status": "CANCEL_REJECTED"}
        except Exception as e:
            self._log_event(
                db,
                "ERROR",
                "CANCEL_ERROR",
                f"Error cancelling order {order_id}: {e}",
                order_id=order_id,
            )
            raise e

    def _map_db_to_domain_intent(self, db_intent: DBTradeIntent) -> TradeIntent:
        return TradeIntent(
            intent_id=db_intent.id,
            symbol=db_intent.symbol,
            side=db_intent.side,
            requested_quantity=Decimal(str(db_intent.requested_quantity))
            if db_intent.requested_quantity
            else None,
            requested_notional=Decimal(str(db_intent.requested_notional))
            if db_intent.requested_notional
            else None,
            order_type=db_intent.order_type,
            strategy_id=db_intent.strategy_id,
            market_data_timestamp=self._ensure_aware(db_intent.market_data_timestamp),
            expires_at=self._ensure_aware(db_intent.expires_at),
            radar_event_id=db_intent.radar_event_id,
            radar_score=db_intent.radar_score,
            features=db_intent.features,
            conditions=db_intent.conditions,
        )

    def _create_quote_from_bar(self, bar) -> Quote:
        return Quote(
            symbol=bar.symbol,
            timestamp=bar.timestamp,
            bid=bar.close * Decimal("0.999"),
            ask=bar.close * Decimal("1.001"),
            bid_size=Decimal("100"),
            ask_size=Decimal("100"),
            provider=bar.provider,
        )

    async def _get_pending_intents(self) -> List[TradeIntent]:
        # This is simplified. Should probably fetch from DB orders with status NOT FILLED/CANCELLED
        orders = await self.broker.get_open_orders()
        return [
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
            for o in orders
        ]
