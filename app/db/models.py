import datetime
from typing import Any, Dict, Optional

from sqlalchemy import JSON, DateTime, Float, String
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.domain import OrderStatus, OrderType, Side


class DBOrder(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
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
    risk_decision: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)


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
