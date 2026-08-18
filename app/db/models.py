import datetime
from typing import Any, Dict, Optional

from sqlalchemy import JSON, DateTime, Float, Integer, String
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.domain import OrderStatus, OrderType, Side


class DBSignal(Base):
    __tablename__ = "signals"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String, index=True)
    side: Mapped[Side] = mapped_column(SQLEnum(Side))
    direction: Mapped[str] = mapped_column(String)
    strength: Mapped[float] = mapped_column(Float)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    timestamp: Mapped[datetime.datetime] = mapped_column(DateTime)
    strategy_id: Mapped[str] = mapped_column(String)
    evidence: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)


class DBTradeIntent(Base):
    __tablename__ = "trade_intents"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String, index=True)
    side: Mapped[Side] = mapped_column(SQLEnum(Side))
    requested_quantity: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    requested_notional: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    order_type: Mapped[OrderType] = mapped_column(SQLEnum(OrderType))
    strategy_id: Mapped[str] = mapped_column(String)
    market_data_timestamp: Mapped[datetime.datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime)
    signal_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    radar_event_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    radar_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    features: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    conditions: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    risk_decision: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String, default="CREATED")


class DBOrder(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    client_order_id: Mapped[str] = mapped_column(String, unique=True, index=True)
    intent_id: Mapped[str] = mapped_column(String, index=True)
    symbol: Mapped[str] = mapped_column(String, index=True)
    side: Mapped[Side] = mapped_column(SQLEnum(Side))
    order_type: Mapped[OrderType] = mapped_column(SQLEnum(OrderType))
    quantity: Mapped[float] = mapped_column(Float)
    price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[OrderStatus] = mapped_column(SQLEnum(OrderStatus))
    strategy_id: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    risk_decision: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    broker_order_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class DBFill(Base):
    __tablename__ = "fills"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    order_id: Mapped[str] = mapped_column(String, index=True)
    symbol: Mapped[str] = mapped_column(String, index=True)
    side: Mapped[Side] = mapped_column(SQLEnum(Side))
    quantity: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    commission: Mapped[float] = mapped_column(Float)
    slippage: Mapped[float] = mapped_column(Float)
    timestamp: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )


class DBPortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"
    id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        default=lambda: str(datetime.datetime.now(datetime.timezone.utc).timestamp()),
    )
    timestamp: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    total_equity: Mapped[float] = mapped_column(Float)
    cash: Mapped[float] = mapped_column(Float)
    positions_value: Mapped[float] = mapped_column(Float)
    unrealized_pnl: Mapped[float] = mapped_column(Float)
    realized_pnl: Mapped[float] = mapped_column(Float)
    gross_exposure: Mapped[float] = mapped_column(Float)
    net_exposure: Mapped[float] = mapped_column(Float)
    drawdown: Mapped[float] = mapped_column(Float, default=0.0)
    daily_pnl: Mapped[float] = mapped_column(Float, default=0.0)


class DBBacktestRun(Base):
    __tablename__ = "backtest_runs"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String)
    strategy_id: Mapped[str] = mapped_column(String)
    parameters: Mapped[Dict[str, Any]] = mapped_column(JSON)
    metrics: Mapped[Dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )


class DBRadarEvent(Base):
    __tablename__ = "radar_events"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String, index=True)
    signal_type: Mapped[str] = mapped_column(String, index=True)
    direction: Mapped[Side] = mapped_column(SQLEnum(Side))
    severity: Mapped[float] = mapped_column(Float)
    event_time: Mapped[datetime.datetime] = mapped_column(DateTime, index=True)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime)
    features: Mapped[Dict[str, Any]] = mapped_column(JSON)
    conditions: Mapped[Dict[str, Any]] = mapped_column(JSON)  # Store as list in JSON
    provider: Mapped[str] = mapped_column(String)
    feed: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    strategy_id: Mapped[str] = mapped_column(String)
    ai_analysis: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )


class DBRadarScan(Base):
    __tablename__ = "radar_scans"
    id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        default=lambda: str(datetime.datetime.now(datetime.timezone.utc).timestamp()),
    )
    started_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    symbols_scanned: Mapped[int] = mapped_column(Integer, default=0)
    signals_generated: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)


class DBShadowTrade(Base):
    __tablename__ = "shadow_trades"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    radar_event_id: Mapped[str] = mapped_column(String, index=True)
    symbol: Mapped[str] = mapped_column(String, index=True)
    direction: Mapped[Side] = mapped_column(SQLEnum(Side))
    strategy_id: Mapped[str] = mapped_column(String)
    radar_score: Mapped[float] = mapped_column(Float)
    signal_time: Mapped[datetime.datetime] = mapped_column(DateTime)
    entry_time: Mapped[datetime.datetime] = mapped_column(DateTime)
    entry_price: Mapped[float] = mapped_column(Float)
    hypothetical_quantity: Mapped[float] = mapped_column(Float)
    hypothetical_notional: Mapped[float] = mapped_column(Float)
    risk_approved: Mapped[bool] = mapped_column(Integer)  # SQLite boolean as int
    status: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )


class DBShadowTradeOutcome(Base):
    __tablename__ = "shadow_trade_outcomes"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    shadow_trade_id: Mapped[str] = mapped_column(String, index=True)
    horizon_minutes: Mapped[int] = mapped_column(Integer)
    evaluation_time: Mapped[datetime.datetime] = mapped_column(DateTime)
    market_price: Mapped[float] = mapped_column(Float)
    return_pct: Mapped[float] = mapped_column(Float)
    mfe_pct: Mapped[float] = mapped_column(Float)
    mae_pct: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )


class DBOperationalEvent(Base):
    __tablename__ = "operational_events"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    timestamp: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc), index=True
    )
    severity: Mapped[str] = mapped_column(String)  # INFO, WARNING, ERROR, CRITICAL
    component: Mapped[str] = mapped_column(String)
    event_type: Mapped[str] = mapped_column(String)
    symbol: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    order_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    message: Mapped[str] = mapped_column(String)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    resolved: Mapped[bool] = mapped_column(Integer, default=0)


class DBWorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    worker_name: Mapped[str] = mapped_column(String, primary_key=True)
    last_heartbeat_at: Mapped[datetime.datetime] = mapped_column(DateTime)
    last_success_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String)  # OK, DEGRADED, ERROR
