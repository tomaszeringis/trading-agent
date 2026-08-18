import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.broker.base import BrokerAdapter
from app.db.models import DBFill, DBOperationalEvent, DBOrder
from app.models.domain import OrderStatus, ReconciliationResult, transition_order
from app.portfolio.service import PortfolioService


class ReconciliationService:
    def __init__(
        self, broker: BrokerAdapter, db: Session, portfolio: Optional[PortfolioService] = None
    ):
        self.broker = broker
        self.db = db
        self.portfolio = portfolio

    def _log_event(
        self,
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
            component="Reconciliation",
            event_type=event_type,
            symbol=symbol,
            order_id=order_id,
            message=message,
            details=details,
        )
        self.db.add(event)

    async def reconcile(self) -> ReconciliationResult:
        checked_at = datetime.now(timezone.utc)
        order_mismatches = []
        position_mismatches = []
        cash_mismatch = None

        # 1. Reconcile Orders
        # Get open/non-terminal orders from DB
        db_orders = (
            self.db.query(DBOrder)
            .filter(
                DBOrder.status.in_(
                    [
                        OrderStatus.CREATED,
                        OrderStatus.SUBMITTING,
                        OrderStatus.ACCEPTED,
                        OrderStatus.PARTIALLY_FILLED,
                        OrderStatus.CANCEL_PENDING,
                        OrderStatus.REPLACE_PENDING,
                        OrderStatus.RECONCILIATION_REQUIRED,
                    ]
                )
            )
            .all()
        )

        # Get open orders from Broker
        broker_orders = await self.broker.get_open_orders()
        broker_orders_map = {o.client_order_id: o for o in broker_orders}

        for db_order in db_orders:
            broker_order = broker_orders_map.get(db_order.client_order_id)
            if not broker_order:
                # Not in open orders, check if it was closed/filled/rejected
                broker_order = await self.broker.get_order_by_client_id(db_order.client_order_id)

            if not broker_order:
                # Genuinely missing in broker
                order_mismatches.append(
                    {
                        "client_order_id": db_order.client_order_id,
                        "db_status": db_order.status,
                        "broker_status": None,
                        "issue": "Missing in broker",
                    }
                )
                if db_order.status != OrderStatus.RECONCILIATION_REQUIRED:
                    transition_order(
                        db_order, OrderStatus.RECONCILIATION_REQUIRED, reason="Missing in broker"
                    )
                    self._log_event(
                        "WARNING",
                        "ORDER_MISSING",
                        f"Order {db_order.id} missing in broker",
                        symbol=db_order.symbol,
                        order_id=db_order.id,
                    )
            elif db_order.status != broker_order.status:
                order_mismatches.append(
                    {
                        "client_order_id": db_order.client_order_id,
                        "db_status": db_order.status,
                        "broker_status": broker_order.status,
                        "issue": "Status mismatch",
                    }
                )
                # Update DB if broker status is more advanced or just different
                try:
                    transition_order(db_order, broker_order.status)
                    db_order.broker_order_id = broker_order.id
                    db_order.updated_at = datetime.now(timezone.utc)
                except Exception as e:
                    transition_order(db_order, OrderStatus.RECONCILIATION_REQUIRED, reason=str(e))
                    self._log_event(
                        "ERROR",
                        "INVALID_TRANSITION",
                        f"Failed to transition order {db_order.id} to {broker_order.status}: {e}",
                        order_id=db_order.id,
                    )

        # 2. Reconcile Fills (Sync)
        fills = await self.broker.get_fills()
        for fill in fills:
            # Idempotency check: use the stable fill ID
            existing_fill = self.db.query(DBFill).filter(DBFill.id == fill.id).first()
            if not existing_fill:
                # New fill!
                db_fill = DBFill(
                    id=fill.id,
                    order_id=fill.order_id,
                    symbol=fill.symbol,
                    side=fill.side,
                    quantity=float(fill.quantity),
                    price=float(fill.price),
                    commission=float(fill.commission),
                    slippage=float(fill.slippage),
                    timestamp=fill.timestamp,
                )
                self.db.add(db_fill)

                # Update portfolio if provided
                if self.portfolio:
                    self.portfolio.update_with_fill(fill)

                self._log_event(
                    "INFO",
                    "FILL_SYNCED",
                    f"Synced fill {fill.id} for order {fill.order_id}",
                    symbol=fill.symbol,
                    order_id=fill.order_id,
                )

        # 3. Reconcile Positions
        broker_positions = await self.broker.get_positions()
        broker_pos_map = {p.symbol: p for p in broker_positions}

        if self.portfolio:
            local_positions = self.portfolio.positions
            all_symbols = set(local_positions.keys()) | set(broker_pos_map.keys())

            for symbol in all_symbols:
                local_pos = local_positions.get(symbol)
                broker_pos = broker_pos_map.get(symbol)

                l_qty = local_pos.quantity if local_pos else Decimal("0")
                b_qty = broker_pos.quantity if broker_pos else Decimal("0")

                if l_qty != b_qty:
                    position_mismatches.append(
                        {
                            "symbol": symbol,
                            "local_qty": float(l_qty),
                            "broker_qty": float(b_qty),
                            "diff": float(b_qty - l_qty),
                        }
                    )
                    self._log_event(
                        "WARNING",
                        "POSITION_MISMATCH",
                        f"Position mismatch for {symbol}: local={l_qty}, broker={b_qty}",
                        symbol=symbol,
                    )

        # 4. Reconcile Cash
        broker_snapshot = await self.broker.get_account_snapshot()
        if self.portfolio:
            if self.portfolio.cash != broker_snapshot.cash:
                cash_mismatch = {
                    "local_cash": float(self.portfolio.cash),
                    "broker_cash": float(broker_snapshot.cash),
                    "diff": float(broker_snapshot.cash - self.portfolio.cash),
                }
                self._log_event(
                    "WARNING",
                    "CASH_MISMATCH",
                    f"Cash mismatch: local={self.portfolio.cash}, broker={broker_snapshot.cash}",
                )

        self.db.commit()

        ok = len(order_mismatches) == 0 and len(position_mismatches) == 0 and cash_mismatch is None

        return ReconciliationResult(
            ok=ok,
            order_mismatches=order_mismatches,
            position_mismatches=position_mismatches,
            cash_mismatch=cash_mismatch,
            checked_at=checked_at,
        )
