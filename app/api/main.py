import datetime
from decimal import Decimal
from typing import Annotated, Any, Dict, List

from fastapi import Depends, FastAPI
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.init_db import init_db
from app.db.models import DBOrder, DBPortfolioSnapshot
from app.db.session import get_db
from app.models.domain import Order, PortfolioSnapshot

app = FastAPI(title="Trading Agent API")


@app.on_event("startup")
def startup_event() -> None:
    init_db()


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/api/config/public")
def get_config() -> Dict[str, Any]:
    return {
        "trading_enabled": settings.TRADING_ENABLED,
        "live_trading_enabled": settings.LIVE_TRADING_ENABLED,
        "market_data_provider": settings.MARKET_DATA_PROVIDER,
    }


@app.get("/api/portfolio", response_model=PortfolioSnapshot)
def get_portfolio(db: Annotated[Session, Depends(get_db)]) -> Any:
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
        )
    return snapshot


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


# Add more endpoints as needed...
