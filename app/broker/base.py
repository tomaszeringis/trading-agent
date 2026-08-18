from typing import Any, Dict, List, Optional, Protocol, runtime_checkable

from app.models.domain import (
    BrokerCapabilities,
    Fill,
    MarketClock,
    Order,
    PortfolioSnapshot,
    Position,
    TradeIntent,
)


@runtime_checkable
class BrokerAdapter(Protocol):
    async def get_account_snapshot(self) -> PortfolioSnapshot:
        """Return the current account state (cash, equity, etc.)"""
        ...

    async def get_clock(self) -> MarketClock:
        """Return the current market clock"""
        ...

    async def get_positions(self) -> List[Position]:
        """Return all open positions"""
        ...

    async def get_open_orders(self) -> List[Order]:
        """Return all currently open/pending orders"""
        ...

    async def get_order_by_client_id(self, client_order_id: str) -> Optional[Order]:
        """Lookup an order by its client-provided unique ID"""
        ...

    async def get_fills(self) -> List[Fill]:
        """Return all fills/executions"""
        ...

    async def preview_order(self, intent: TradeIntent) -> Dict[str, Any]:
        """Preview an order without submitting it (fees, buying power impact, etc.)"""
        ...

    async def submit_order(self, intent: TradeIntent) -> Order:
        """Submit a new order to the broker"""
        ...

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel an existing order"""
        ...

    async def replace_order(self, order_id: str, intent: TradeIntent) -> Order:
        """Replace an existing order with a new one"""
        ...

    def get_capabilities(self) -> BrokerCapabilities:
        """Return the capabilities of this broker adapter"""
        ...
