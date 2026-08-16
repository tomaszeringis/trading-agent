import datetime

from sqlalchemy import JSON, Column, DateTime, Float, String
from sqlalchemy import Enum as SQLEnum

from app.db.session import Base
from app.models.domain import OrderStatus, OrderType, Side


class DBOrder(Base):
    __tablename__ = "orders"
    id = Column(String, primary_key=True, index=True)
    symbol = Column(String, index=True)
    side = Column(SQLEnum(Side))
    order_type = Column(SQLEnum(OrderType))
    quantity = Column(Float)
    price = Column(Float, nullable=True)
    status = Column(SQLEnum(OrderStatus))
    strategy_id = Column(String)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    risk_decision = Column(JSON, nullable=True)


class DBFill(Base):
    __tablename__ = "fills"
    id = Column(String, primary_key=True, index=True)
    order_id = Column(String, index=True)
    symbol = Column(String, index=True)
    side = Column(SQLEnum(Side))
    quantity = Column(Float)
    price = Column(Float)
    commission = Column(Float)
    slippage = Column(Float)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)


class DBPortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"
    id = Column(
        String, primary_key=True, default=lambda: str(datetime.datetime.utcnow().timestamp())
    )
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)
    total_equity = Column(Float)
    cash = Column(Float)
    positions_value = Column(Float)
    unrealized_pnl = Column(Float)
    realized_pnl = Column(Float)
    gross_exposure = Column(Float)


class DBBacktestRun(Base):
    __tablename__ = "backtest_runs"
    id = Column(String, primary_key=True, index=True)
    symbol = Column(String)
    strategy_id = Column(String)
    parameters = Column(JSON)
    metrics = Column(JSON)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
