import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import List

from app.broker.base import Broker
from app.models.domain import Fill, Order, OrderStatus, Side


class PaperBroker(Broker):
    def __init__(
        self, commission_pct: Decimal = Decimal("0.001"), slippage_pct: Decimal = Decimal("0.0005")
    ):
        self.commission_pct = commission_pct
        self.slippage_pct = slippage_pct
        self.orders: List[Order] = []
        self.fills: List[Fill] = []

    def submit_order(self, order: Order) -> Order:
        # Simple simulation: Fill immediately if it was accepted by risk
        if order.status == OrderStatus.ACCEPTED:
            order.status = OrderStatus.FILLED

            # Simulate slippage
            executed_price = order.price or Decimal("0")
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
                slippage=executed_price - (order.price or Decimal("0"))
                if order.side == Side.BUY
                else (order.price or Decimal("0")) - executed_price,
                timestamp=datetime.now(timezone.utc),
            )
            self.fills.append(fill)

        self.orders.append(order)
        return order

    def cancel_order(self, order_id: str) -> bool:
        for order in self.orders:
            if order.id == order_id and order.status in [OrderStatus.CREATED, OrderStatus.ACCEPTED]:
                order.status = OrderStatus.CANCELLED
                return True
        return False

    def get_orders(self) -> List[Order]:
        return self.orders

    def get_fills(self) -> List[Fill]:
        return self.fills
