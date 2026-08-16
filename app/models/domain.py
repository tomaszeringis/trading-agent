from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(str, Enum):
    CREATED = "CREATED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"


class Bar(BaseModel):
    symbol: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class Signal(BaseModel):
    symbol: str
    side: Side
    strength: float = 1.0
    price: Optional[Decimal] = None
    timestamp: datetime


class OrderIntent(BaseModel):
    symbol: str
    side: Side
    order_type: OrderType = OrderType.MARKET
    quantity: Decimal
    price: Optional[Decimal] = None
    strategy_id: str


class RiskDecision(BaseModel):
    approved: bool
    reason_code: Optional[str] = None
    message: Optional[str] = None
    metrics: Dict[str, Any] = {}


class Order(BaseModel):
    id: str
    symbol: str
    side: Side
    order_type: OrderType
    quantity: Decimal
    price: Optional[Decimal] = None
    status: OrderStatus
    strategy_id: str
    created_at: datetime
    risk_decision: Optional[RiskDecision] = None


class Fill(BaseModel):
    id: str
    order_id: str
    symbol: str
    side: Side
    quantity: Decimal
    price: Decimal
    commission: Decimal
    slippage: Decimal
    timestamp: datetime


class Position(BaseModel):
    symbol: str
    quantity: Decimal
    average_price: Decimal
    current_price: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    market_value: Decimal


class PortfolioSnapshot(BaseModel):
    timestamp: datetime
    total_equity: Decimal
    cash: Decimal
    positions_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    gross_exposure: Decimal


class Trade(BaseModel):
    id: str
    symbol: str
    entry_fill_id: str
    exit_fill_id: Optional[str] = None
    quantity: Decimal
    entry_price: Decimal
    exit_price: Optional[Decimal] = None
    pnl: Decimal = Decimal("0")
    is_closed: bool = False
