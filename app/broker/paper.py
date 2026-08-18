import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.broker.base import BrokerAdapter
from app.models.domain import (
    BrokerCapabilities,
    Fill,
    MarketClock,
    Order,
    OrderStatus,
    PortfolioSnapshot,
    Position,
    Side,
    TradeIntent,
    transition_order,
)


class PaperBroker(BrokerAdapter):
    def __init__(
        self,
        initial_cash: Decimal = Decimal("100000.0"),
        commission_pct: Decimal = Decimal("0.001"),
        slippage_pct: Decimal = Decimal("0.0005"),
    ):
        self.cash = initial_cash
        self.commission_pct = commission_pct
        self.slippage_pct = slippage_pct
        self.orders: List[Order] = []
        self.fills: List[Fill] = []
        self.positions: Dict[str, Position] = {}
        self.intent_to_order: Dict[str, str] = {}  # intent_id -> client_order_id

    async def get_account_snapshot(self) -> PortfolioSnapshot:
        pos_value = sum(p.market_value for p in self.positions.values())
        equity = self.cash + pos_value
        unrealized_pnl = sum(p.unrealized_pnl for p in self.positions.values())
        realized_pnl = sum(p.realized_pnl for p in self.positions.values())
        gross_exposure = sum(abs(p.market_value) for p in self.positions.values())
        net_exposure = sum(p.market_value for p in self.positions.values())

        return PortfolioSnapshot(
            timestamp=datetime.now(timezone.utc),
            total_equity=equity,
            cash=self.cash,
            positions_value=pos_value,
            long_market_value=sum(
                p.market_value for p in self.positions.values() if p.market_value > 0
            ),
            short_market_value=sum(
                p.market_value for p in self.positions.values() if p.market_value < 0
            ),
            unrealized_pnl=unrealized_pnl,
            realized_pnl=realized_pnl,
            gross_exposure=gross_exposure,
            net_exposure=net_exposure,
            source="synthetic",
            mode="paper",
        )

    async def get_clock(self) -> MarketClock:
        # Synthetic clock: always open for testing purposes
        now = datetime.now(timezone.utc)
        return MarketClock(
            timestamp=now,
            is_open=True,
            next_open=now,
            next_close=now + timedelta(hours=8),
        )

    async def get_positions(self) -> List[Position]:
        return list(self.positions.values())

    async def get_open_orders(self) -> List[Order]:
        return [
            o
            for o in self.orders
            if o.status in [OrderStatus.CREATED, OrderStatus.ACCEPTED, OrderStatus.SUBMITTING]
        ]

    async def get_order_by_client_id(self, client_order_id: str) -> Optional[Order]:
        return next((o for o in self.orders if o.client_order_id == client_order_id), None)

    async def get_fills(self) -> List[Fill]:
        return self.fills

    async def preview_order(self, intent: TradeIntent) -> Dict[str, Any]:
        # Simple preview: estimate cost and commission
        price = intent.limit_price or Decimal("100.0")  # Placeholder price if not provided
        qty = intent.requested_quantity or (
            intent.requested_notional / price if intent.requested_notional else Decimal("0")
        )
        notional = qty * price
        commission = notional * self.commission_pct
        return {
            "estimated_notional": float(notional),
            "estimated_commission": float(commission),
            "total_impact": float(
                notional + commission if intent.side == Side.BUY else -notional + commission
            ),
        }

    async def submit_order(self, intent: TradeIntent) -> Order:
        # Idempotency check
        if intent.intent_id in self.intent_to_order:
            order_id = self.intent_to_order[intent.intent_id]
            return next(o for o in self.orders if o.id == order_id)

        client_order_id = f"coid_{intent.intent_id}"
        order_id = str(uuid.uuid4())

        order = Order(
            id=order_id,
            client_order_id=client_order_id,
            intent_id=intent.intent_id,
            symbol=intent.symbol,
            side=intent.side,
            order_type=intent.order_type,
            quantity=intent.requested_quantity or Decimal("0"),
            limit_price=intent.limit_price,
            stop_price=intent.stop_price,
            time_in_force=intent.time_in_force,
            status=OrderStatus.SUBMITTING,
            strategy_id=intent.strategy_id,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

        self.orders.append(order)
        self.intent_to_order[intent.intent_id] = order_id

        # Simulate immediate execution for paper trading
        await self._simulate_execution(order)

        return order

    async def _simulate_execution(self, order: Order):
        transition_order(order, OrderStatus.FILLED)

        # In a real Paper Broker, we'd wait for a price update.
        # For now, we use a placeholder or the limit price.
        executed_price = order.limit_price or Decimal("150.0")  # Dummy price

        if order.side == Side.BUY:
            executed_price *= 1 + self.slippage_pct
        else:
            executed_price *= 1 - self.slippage_pct

        commission = (order.quantity * executed_price) * self.commission_pct

        fill = Fill(
            id=str(uuid.uuid4()),
            order_id=order.id,
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            price=executed_price,
            commission=commission,
            slippage=Decimal("0"),  # Simplified
            timestamp=order.created_at,
        )

        self.fills.append(fill)
        self._update_portfolio_from_fill(fill)

    def _update_portfolio_from_fill(self, fill: Fill):
        symbol = fill.symbol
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
                last_updated=datetime.now(timezone.utc),
            )

        pos = self.positions[symbol]
        fill_cost = fill.quantity * fill.price

        if fill.side == Side.BUY:
            new_total_cost = (pos.quantity * pos.average_price) + fill_cost
            pos.quantity += fill.quantity
            pos.average_price = new_total_cost / pos.quantity
            self.cash -= fill_cost + fill.commission
        else:
            realized = fill.quantity * (fill.price - pos.average_price)
            pos.quantity -= fill.quantity
            pos.realized_pnl += realized
            self.cash += fill_cost - fill.commission

        pos.market_value = pos.quantity * fill.price
        pos.unrealized_pnl = pos.quantity * (fill.price - pos.average_price)
        pos.gross_exposure = abs(pos.market_value)
        pos.net_exposure = pos.market_value
        pos.last_updated = datetime.now(timezone.utc)

    async def cancel_order(self, order_id: str) -> bool:
        for order in self.orders:
            if order.id == order_id and order.status in [
                OrderStatus.CREATED,
                OrderStatus.ACCEPTED,
                OrderStatus.SUBMITTING,
            ]:
                transition_order(order, OrderStatus.CANCELLED)
                return True
        return False

    async def replace_order(self, order_id: str, intent: TradeIntent) -> Order:
        await self.cancel_order(order_id)
        return await self.submit_order(intent)

    def get_capabilities(self) -> BrokerCapabilities:
        return BrokerCapabilities(
            supports_fractional=True, supports_shorting=False, supports_replace=True
        )
