from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class TimeInForce(str, Enum):
    DAY = "DAY"
    GTC = "GTC"
    IOC = "IOC"
    FOK = "FOK"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderTransitionError(Exception):
    """Raised when an invalid order status transition is attempted."""

    pass


class OrderStatus(str, Enum):
    CREATED = "CREATED"
    RISK_REJECTED = "RISK_REJECTED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    SUBMITTING = "SUBMITTING"
    ACCEPTED = "ACCEPTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCEL_PENDING = "CANCEL_PENDING"
    CANCELLED = "CANCELLED"
    REPLACE_PENDING = "REPLACE_PENDING"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"


VALID_TRANSITIONS: Dict[OrderStatus, List[OrderStatus]] = {
    OrderStatus.CREATED: [
        OrderStatus.RISK_REJECTED,
        OrderStatus.AWAITING_APPROVAL,
        OrderStatus.SUBMITTING,
    ],
    OrderStatus.AWAITING_APPROVAL: [
        OrderStatus.APPROVED,
        OrderStatus.REJECTED,
        OrderStatus.CANCELLED,
    ],
    OrderStatus.APPROVED: [OrderStatus.SUBMITTING, OrderStatus.CANCELLED],
    OrderStatus.SUBMITTING: [
        OrderStatus.ACCEPTED,
        OrderStatus.REJECTED,
        OrderStatus.FILLED,  # Some brokers might fill immediately
        OrderStatus.PARTIALLY_FILLED,
    ],
    OrderStatus.ACCEPTED: [
        OrderStatus.PARTIALLY_FILLED,
        OrderStatus.FILLED,
        OrderStatus.CANCEL_PENDING,
        OrderStatus.REPLACE_PENDING,
        OrderStatus.REJECTED,
        OrderStatus.EXPIRED,
    ],
    OrderStatus.PARTIALLY_FILLED: [
        OrderStatus.PARTIALLY_FILLED,
        OrderStatus.FILLED,
        OrderStatus.CANCEL_PENDING,
        OrderStatus.REJECTED,
        OrderStatus.EXPIRED,
    ],
    OrderStatus.CANCEL_PENDING: [OrderStatus.CANCELLED, OrderStatus.ACCEPTED],
    OrderStatus.REPLACE_PENDING: [OrderStatus.ACCEPTED, OrderStatus.REJECTED],
}


def transition_order(order: Any, new_status: OrderStatus, reason: Optional[str] = None) -> None:
    """
    Validates and applies a status transition to an order.
    The 'order' can be a domain Order or a DBOrder.
    """
    current_status = order.status
    if isinstance(current_status, str):
        current_status = OrderStatus(current_status)

    if current_status == new_status:
        return

    # Any status can transition to RECONCILIATION_REQUIRED
    if new_status == OrderStatus.RECONCILIATION_REQUIRED:
        order.status = new_status
        if reason and hasattr(order, "rejection_reason"):
            order.rejection_reason = reason
        order.updated_at = datetime.now(timezone.utc)
        return

    allowed = VALID_TRANSITIONS.get(current_status, [])
    if new_status not in allowed:
        raise OrderTransitionError(f"Invalid transition from {current_status} to {new_status}")

    order.status = new_status
    if reason and hasattr(order, "rejection_reason"):
        order.rejection_reason = reason
    order.updated_at = datetime.now(timezone.utc)


class Instrument(BaseModel):
    symbol: str
    name: Optional[str] = None
    asset_class: str = "equity"
    exchange: Optional[str] = None
    currency: str = "USD"
    min_quantity: Decimal = Decimal("0")
    price_step: Decimal = Decimal("0.01")
    is_tradable: bool = True


class Bar(BaseModel):
    symbol: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    provider: Optional[str] = None
    feed: Optional[str] = None


class Quote(BaseModel):
    symbol: str
    timestamp: datetime
    bid: Decimal
    ask: Decimal
    bid_size: Decimal
    ask_size: Decimal
    provider: Optional[str] = None
    feed: Optional[str] = None


class MarketClock(BaseModel):
    timestamp: datetime
    is_open: bool
    next_open: datetime
    next_close: datetime


class SignalEvidence(BaseModel):
    features: Dict[str, Any] = {}
    conditions: List[str] = []
    reasoning: Optional[str] = None


class Signal(BaseModel):
    signal_id: str
    symbol: str
    side: Side
    direction: str  # e.g., "long", "short", "neutral"
    strength: float = 1.0
    confidence: Optional[float] = None
    timestamp: datetime
    expires_at: Optional[datetime] = None
    strategy_id: str
    evidence: Optional[SignalEvidence] = None
    metadata: Dict[str, Any] = {}


class TradeIntent(BaseModel):
    intent_id: str
    symbol: str
    side: Side
    requested_quantity: Optional[Decimal] = None
    requested_notional: Optional[Decimal] = None
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[Decimal] = None
    stop_price: Optional[Decimal] = None
    time_in_force: TimeInForce = TimeInForce.DAY
    strategy_id: str
    confidence: Optional[float] = None
    thesis: Optional[str] = None
    market_data_timestamp: datetime
    expires_at: datetime
    requires_human_approval: bool = False
    signal_id: Optional[str] = None
    radar_event_id: Optional[str] = None
    radar_score: Optional[float] = None
    features: Optional[Dict[str, Any]] = None
    conditions: Optional[List[str]] = None
    model_id: Optional[str] = None
    prompt_version: Optional[str] = None


class RiskDecision(BaseModel):
    approved: bool
    reason_codes: List[str] = []
    message: Optional[str] = None
    approved_quantity: Optional[Decimal] = None
    metrics: Dict[str, Any] = {}
    requires_human_approval: bool = False


class Order(BaseModel):
    id: str
    client_order_id: str
    intent_id: str
    symbol: str
    side: Side
    order_type: OrderType
    quantity: Decimal
    price: Optional[Decimal] = None
    limit_price: Optional[Decimal] = None
    stop_price: Optional[Decimal] = None
    time_in_force: TimeInForce = TimeInForce.DAY
    status: OrderStatus
    strategy_id: str
    created_at: datetime
    updated_at: datetime
    risk_decision: Optional[RiskDecision] = None
    broker_order_id: Optional[str] = None
    rejection_reason: Optional[str] = None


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
    market_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    gross_exposure: Decimal
    net_exposure: Decimal
    last_updated: datetime


class PortfolioSnapshot(BaseModel):
    timestamp: datetime
    total_equity: Decimal
    cash: Decimal
    buying_power: Optional[Decimal] = None
    positions_value: Decimal
    long_market_value: Optional[Decimal] = None
    short_market_value: Optional[Decimal] = None
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    gross_exposure: Decimal
    net_exposure: Decimal
    drawdown: Decimal = Decimal("0")
    daily_pnl: Decimal = Decimal("0")
    source: Optional[str] = None
    mode: Optional[str] = None


class BacktestRun(BaseModel):
    id: str
    symbol: str
    strategy_id: str
    parameters: Dict[str, Any]
    metrics: Dict[str, Any]
    created_at: datetime


class StrategyRun(BaseModel):
    id: str
    strategy_id: str
    parameters: Dict[str, Any]
    started_at: datetime
    finished_at: Optional[datetime] = None
    status: str
    logs: List[str] = []


class BrokerCapabilities(BaseModel):
    supports_fractional: bool = False
    supports_shorting: bool = False
    supports_brackets: bool = False
    supports_trailing_stop: bool = False
    supports_replace: bool = False
    supports_extended_hours: bool = False
    streams_order_updates: bool = False
    supports_live: bool = False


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


class ReconciliationResult(BaseModel):
    ok: bool
    order_mismatches: List[Dict[str, Any]] = []
    position_mismatches: List[Dict[str, Any]] = []
    cash_mismatch: Optional[Dict[str, Any]] = None
    checked_at: datetime


class WatchlistSymbol(BaseModel):
    symbol: str
    enabled: bool = True
    display_name: Optional[str] = None
    tags: List[str] = []
    created_at: datetime = datetime.now(timezone.utc)
    updated_at: datetime = datetime.now(timezone.utc)


class RadarSnapshot(BaseModel):
    symbol: str
    timestamp: datetime
    last_price: Decimal
    bid: Optional[Decimal] = None
    ask: Optional[Decimal] = None
    spread_bps: Optional[Decimal] = None
    volume: Decimal
    relative_volume: Optional[Decimal] = None
    change_pct: Decimal
    sma_fast: Optional[Decimal] = None
    sma_slow: Optional[Decimal] = None
    rsi: Optional[Decimal] = None
    atr: Optional[Decimal] = None
    vwap: Optional[Decimal] = None
    bollinger_upper: Optional[Decimal] = None
    bollinger_lower: Optional[Decimal] = None
    signal_count: int = 0
    strongest_signal: Optional[str] = None
    provider: str
    feed: Optional[str] = None
    data_age_seconds: float


class RadarEvent(BaseModel):
    event_id: str
    symbol: str
    signal_type: str
    direction: Side
    severity: float  # 0-100
    event_time: datetime
    expires_at: datetime
    features: Dict[str, Any]
    conditions: List[str]
    provider: str
    feed: Optional[str] = None
    strategy_id: str
    ai_analysis: Optional[Dict[str, Any]] = None


class ShadowTrade(BaseModel):
    id: str
    radar_event_id: str
    symbol: str
    direction: Side
    strategy_id: str
    radar_score: float
    signal_time: datetime
    entry_time: datetime
    entry_price: Decimal
    hypothetical_quantity: Decimal
    hypothetical_notional: Decimal
    risk_approved: bool
    status: str  # e.g., "active", "closed"
    created_at: datetime = datetime.now(timezone.utc)


class ShadowTradeOutcome(BaseModel):
    id: str
    shadow_trade_id: str
    horizon_minutes: int
    evaluation_time: datetime
    market_price: Decimal
    return_pct: Decimal
    mfe_pct: Decimal
    mae_pct: Decimal
    created_at: datetime = datetime.now(timezone.utc)


class OperationalEvent(BaseModel):
    id: str
    timestamp: datetime
    severity: str
    component: str
    event_type: str
    symbol: Optional[str] = None
    order_id: Optional[str] = None
    message: str
    details: Optional[Dict[str, Any]] = None
    resolved: bool = False


class WorkerHeartbeat(BaseModel):
    worker_name: str
    last_heartbeat_at: datetime
    last_success_at: Optional[datetime] = None
    last_error: Optional[str] = None
    status: str
