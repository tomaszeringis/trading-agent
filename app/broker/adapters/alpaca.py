from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from alpaca.common.exceptions import APIError
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, QueryOrderStatus
from alpaca.trading.enums import TimeInForce as AlpacaTIF
from alpaca.trading.requests import (
    GetOrdersRequest,
    LimitOrderRequest,
    MarketOrderRequest,
    ReplaceOrderRequest,
)

from app.broker.base import BrokerAdapter
from app.core.config import settings
from app.models.domain import (
    BrokerCapabilities,
    Fill,
    MarketClock,
    Order,
    OrderStatus,
    PortfolioSnapshot,
    Position,
    Side,
    TimeInForce,
    TradeIntent,
)


class AlpacaPaperAdapter(BrokerAdapter):
    def __init__(self):
        if self.get_capabilities().supports_live:
            raise ValueError("LIVE TRADING IS DISABLED IN THIS MVP")

        if not settings.ALPACA_API_KEY or not settings.ALPACA_SECRET_KEY:
            raise ValueError("ALPACA_API_KEY and ALPACA_SECRET_KEY must be configured")

        if not settings.ALPACA_PAPER:
            raise ValueError(
                "AlpacaPaperAdapter ONLY supports paper trading. Set ALPACA_PAPER=true"
            )

        if settings.LIVE_TRADING_ENABLED:
            raise ValueError("LIVE TRADING IS DISABLED. Set LIVE_TRADING_ENABLED=false")

        self.client = TradingClient(
            api_key=settings.ALPACA_API_KEY,
            secret_key=settings.ALPACA_SECRET_KEY,
            paper=True,  # Force paper=True even if setting was manipulated
        )

    async def get_account_snapshot(self) -> PortfolioSnapshot:
        account = self.client.get_account()
        return PortfolioSnapshot(
            timestamp=datetime.now(timezone.utc),
            total_equity=Decimal(str(account.equity)),
            cash=Decimal(str(account.cash)),
            buying_power=Decimal(str(account.buying_power)),
            positions_value=Decimal(str(account.long_market_value))
            + Decimal(str(account.short_market_value)),
            long_market_value=Decimal(str(account.long_market_value)),
            short_market_value=Decimal(str(account.short_market_value)),
            unrealized_pnl=Decimal(str(account.equity)) - Decimal(str(account.last_equity)),
            realized_pnl=Decimal("0"),  # Alpaca doesn't give cumulative realized pnl easily here
            gross_exposure=Decimal(str(account.long_market_value))
            + abs(Decimal(str(account.short_market_value))),
            net_exposure=Decimal(str(account.long_market_value))
            + Decimal(str(account.short_market_value)),
            source="alpaca",
            mode="paper",
        )

    async def get_clock(self) -> MarketClock:
        clock = self.client.get_clock()
        return MarketClock(
            timestamp=clock.timestamp,
            is_open=clock.is_open,
            next_open=clock.next_open,
            next_close=clock.next_close,
        )

    async def get_positions(self) -> List[Position]:
        alpaca_positions = self.client.get_all_positions()
        return [
            Position(
                symbol=p.symbol,
                quantity=Decimal(str(p.qty)),
                average_price=Decimal(str(p.avg_entry_price)),
                current_price=Decimal(str(p.current_price)),
                market_value=Decimal(str(p.market_value)),
                unrealized_pnl=Decimal(str(p.unrealized_pl)),
                realized_pnl=Decimal("0"),
                gross_exposure=abs(Decimal(str(p.market_value))),
                net_exposure=Decimal(str(p.market_value)),
                last_updated=datetime.now(timezone.utc),
            )
            for p in alpaca_positions
        ]

    async def get_open_orders(self) -> List[Order]:
        req = GetOrdersRequest(status=QueryOrderStatus.OPEN)
        alpaca_orders = self.client.get_orders(req)
        return [self._map_alpaca_order(o) for o in alpaca_orders]

    async def get_order_by_client_id(self, client_order_id: str) -> Optional[Order]:
        try:
            alpaca_order = self.client.get_order_by_client_id(client_order_id)
            return self._map_alpaca_order(alpaca_order)
        except APIError as e:
            if e.code == 40410000 or "not found" in str(e).lower():
                return None
            raise e

    async def get_fills(self) -> List[Fill]:
        # Implementation using Trading API orders instead of Broker API activities
        # Use a reasonable limit for recent closed orders.
        req = GetOrdersRequest(
            status=QueryOrderStatus.CLOSED,
            limit=100,
        )
        orders = self.client.get_orders(req)
        fills = []
        for o in orders:
            # Map only orders with actual filled quantity
            if o.filled_qty and float(o.filled_qty) > 0:
                # Alpaca order level 'filled_avg_price' and 'filled_at' represent the
                # aggregate execution. In PAPER MVP, we return this as a single Fill
                # representation.
                fills.append(
                    Fill(
                        id=f"fill_{o.id}",
                        order_id=str(o.id),
                        symbol=o.symbol,
                        side=Side.BUY if o.side == OrderSide.BUY else Side.SELL,
                        quantity=Decimal(str(o.filled_qty)),
                        price=Decimal(str(o.filled_avg_price))
                        if o.filled_avg_price
                        else Decimal("0"),
                        commission=Decimal("0"),
                        slippage=Decimal("0"),
                        timestamp=o.filled_at or o.updated_at or o.created_at,
                    )
                )
        return fills

    async def preview_order(self, intent: TradeIntent) -> Dict[str, Any]:
        # Alpaca doesn't have a direct "preview" for market impact,
        # but we can return basic info.
        return {"provider": "alpaca", "status": "preview_not_fully_supported"}

    async def submit_order(self, intent: TradeIntent) -> Order:
        side = OrderSide.BUY if intent.side == Side.BUY else OrderSide.SELL
        tif = self._map_tif(intent.time_in_force)

        if intent.order_type == "MARKET":
            req = MarketOrderRequest(
                symbol=intent.symbol,
                qty=float(intent.requested_quantity) if intent.requested_quantity else None,
                notional=float(intent.requested_notional) if intent.requested_notional else None,
                side=side,
                time_in_force=tif,
                client_order_id=f"coid_{intent.intent_id}",
            )
        else:
            req = LimitOrderRequest(
                symbol=intent.symbol,
                qty=float(intent.requested_quantity),
                limit_price=float(intent.limit_price),
                side=side,
                time_in_force=tif,
                client_order_id=f"coid_{intent.intent_id}",
            )

        try:
            alpaca_order = self.client.submit_order(req)
            return self._map_alpaca_order(alpaca_order)
        except APIError as e:
            # Map error to rejected order
            raise e

    async def cancel_order(self, order_id: str) -> bool:
        try:
            self.client.cancel_order_by_id(order_id)
            return True
        except APIError:
            return False

    async def replace_order(self, order_id: str, intent: TradeIntent) -> Order:
        req = ReplaceOrderRequest(
            qty=float(intent.requested_quantity) if intent.requested_quantity else None,
            limit_price=float(intent.limit_price) if intent.limit_price else None,
        )
        alpaca_order = self.client.replace_order_by_id(order_id, req)
        return self._map_alpaca_order(alpaca_order)

    def get_capabilities(self) -> BrokerCapabilities:
        return BrokerCapabilities(
            supports_fractional=True,
            supports_shorting=True,
            supports_brackets=True,
            supports_replace=True,
            streams_order_updates=True,
            supports_live=False,  # Explicitly disabled
        )

    def _map_alpaca_order(self, o) -> Order:
        return Order(
            id=str(o.id),
            client_order_id=o.client_order_id,
            intent_id=o.client_order_id.replace("coid_", ""),
            symbol=o.symbol,
            side=Side.BUY if o.side == OrderSide.BUY else Side.SELL,
            order_type=o.order_type,
            quantity=Decimal(
                str(o.qty or o.notional / o.filled_avg_price if o.filled_avg_price else 0)
            ),
            price=Decimal(str(o.filled_avg_price)) if o.filled_avg_price else None,
            status=self._map_status(o.status),
            strategy_id="unknown",  # Alpaca doesn't store this
            created_at=o.created_at,
            updated_at=o.updated_at or o.created_at,
            broker_order_id=str(o.id),
        )

    def _map_status(self, status: str) -> OrderStatus:
        mapping = {
            "new": OrderStatus.ACCEPTED,
            "partially_filled": OrderStatus.PARTIALLY_FILLED,
            "filled": OrderStatus.FILLED,
            "canceled": OrderStatus.CANCELLED,
            "expired": OrderStatus.EXPIRED,
            "rejected": OrderStatus.REJECTED,
            "pending_new": OrderStatus.SUBMITTING,
            "accepted": OrderStatus.ACCEPTED,
            "held": OrderStatus.AWAITING_APPROVAL,
        }
        return mapping.get(status, OrderStatus.CREATED)

    def _map_tif(self, tif: TimeInForce) -> AlpacaTIF:
        mapping = {
            TimeInForce.DAY: AlpacaTIF.DAY,
            TimeInForce.GTC: AlpacaTIF.GTC,
            TimeInForce.IOC: AlpacaTIF.IOC,
            TimeInForce.FOK: AlpacaTIF.FOK,
        }
        return mapping.get(tif, AlpacaTIF.DAY)
