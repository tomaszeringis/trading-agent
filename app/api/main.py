import datetime
from decimal import Decimal
from typing import Annotated, Any, Dict, List

from fastapi import Depends, FastAPI
from sqlalchemy.orm import Session

from app.api import radar, system, trading
from app.broker.paper import PaperBroker
from app.core.config import settings
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.init_db import init_db
from app.db.models import DBOrder, DBPortfolioSnapshot, DBSignal, DBTradeIntent
from app.db.session import get_db
from app.models.domain import (
    Order,
    PortfolioSnapshot,
    Position,
    Signal,
    TradeIntent,
)
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.services.agent import TradingAgent
from app.services.reconciliation import ReconciliationService
from app.strategies.rsi import RSIStrategy
from app.strategies.sma import SMAStrategy

app = FastAPI(title="Trading Agent API")
app.include_router(radar.router)
app.include_router(trading.router)
app.include_router(system.router)


@app.on_event("startup")
def startup_event() -> None:
    init_db()


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "environment": "paper",
        "broker": settings.BROKER_PROVIDER,
        "market_data": {"provider": settings.MARKET_DATA_PROVIDER, "status": "ok"},
        "risk": {"kill_switch": not settings.TRADING_ENABLED},
        "model": {
            "provider": settings.MODEL_PROVIDER,
            "status": "disabled" if settings.MODEL_PROVIDER == "none" else "enabled",
        },
    }


@app.get("/api/config/public")
def get_config() -> Dict[str, Any]:
    return {
        "trading_enabled": settings.TRADING_ENABLED,
        "live_trading_enabled": settings.LIVE_TRADING_ENABLED,
        "market_data_provider": settings.MARKET_DATA_PROVIDER,
    }


@app.get("/api/portfolio", response_model=PortfolioSnapshot)
async def get_portfolio(db: Annotated[Session, Depends(get_db)]) -> Any:
    # Attempt to fetch authoritative broker state if configured
    try:
        if settings.BROKER_PROVIDER == "alpaca":
            from app.broker.adapters.alpaca import AlpacaPaperAdapter

            broker = AlpacaPaperAdapter()
            return await broker.get_account_snapshot()
    except Exception:
        # Fallback to local DB if broker unavailable
        pass

    snapshot = db.query(DBPortfolioSnapshot).order_by(DBPortfolioSnapshot.timestamp.desc()).first()
    if not snapshot:
        return PortfolioSnapshot(
            timestamp=datetime.datetime.now(datetime.timezone.utc),
            total_equity=settings.DEFAULT_INITIAL_CASH,
            cash=settings.DEFAULT_INITIAL_CASH,
            positions_value=Decimal("0"),
            unrealized_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
            gross_exposure=Decimal("0"),
            net_exposure=Decimal("0"),
            drawdown=Decimal("0"),
            daily_pnl=Decimal("0"),
            source="local",
            mode="paper",
        )
    return snapshot


@app.get("/api/portfolio/positions", response_model=List[Position])
async def get_positions() -> List[Position]:
    try:
        if settings.BROKER_PROVIDER == "alpaca":
            from app.broker.adapters.alpaca import AlpacaPaperAdapter

            broker = AlpacaPaperAdapter()
            return await broker.get_positions()
    except Exception:
        pass
    return []


@app.get("/api/orders", response_model=List[Order])
def get_orders(db: Annotated[Session, Depends(get_db)]) -> List[DBOrder]:
    orders = db.query(DBOrder).order_by(DBOrder.created_at.desc()).all()
    return list(orders)


@app.get("/api/strategies")
def get_strategies() -> List[Dict[str, Any]]:
    return [
        {"id": "sma_crossover", "name": "SMA Crossover", "params": ["fast_window", "slow_window"]},
        {
            "id": "rsi_mean_reversion",
            "name": "RSI Mean Reversion",
            "params": ["window", "overbought", "oversold"],
        },
    ]


@app.get("/api/signals", response_model=List[Signal])
def get_signals(db: Annotated[Session, Depends(get_db)]) -> List[DBSignal]:
    signals = db.query(DBSignal).order_by(DBSignal.timestamp.desc()).limit(100).all()
    return list(signals)


@app.get("/api/intents", response_model=List[TradeIntent])
def get_intents(db: Annotated[Session, Depends(get_db)]) -> List[DBTradeIntent]:
    intents = (
        db.query(DBTradeIntent)
        .order_by(DBTradeIntent.market_data_timestamp.desc())
        .limit(100)
        .all()
    )
    return list(intents)


@app.post("/api/agent/run-once")
async def run_agent(symbol: str, strategy_id: str, db: Annotated[Session, Depends(get_db)]):
    # This is a simplified instantiation for the API.
    # In a real app, these would be long-lived services or injected via dependencies.
    provider = SyntheticMarketDataProvider()
    broker = PaperBroker(initial_cash=settings.DEFAULT_INITIAL_CASH)

    # Load state from DB into broker if needed, or use a persistent broker service
    # For now, we simulate a fresh broker but this should be improved

    portfolio = PortfolioService(initial_cash=settings.DEFAULT_INITIAL_CASH)
    risk = RiskEngine()

    agent = TradingAgent(provider, broker, portfolio, risk)

    if strategy_id == "sma_crossover":
        strategy = SMAStrategy(strategy_id)
    elif strategy_id == "rsi_mean_reversion":
        strategy = RSIStrategy(strategy_id)
    else:
        return {"status": "error", "message": "Unknown strategy"}

    result = await agent.run_once(symbol, strategy, db)
    return result


@app.post("/api/trading/kill")
def kill_trading():
    settings.TRADING_ENABLED = False
    return {"status": "ok", "trading_enabled": False}


@app.post("/api/trading/resume")
def resume_trading():
    settings.TRADING_ENABLED = True
    return {"status": "ok", "trading_enabled": True}


@app.post("/api/reconciliation/run")
async def run_reconciliation(db: Annotated[Session, Depends(get_db)]):
    broker = PaperBroker(initial_cash=settings.DEFAULT_INITIAL_CASH)
    service = ReconciliationService(broker, db)
    result = await service.reconcile()
    return result
