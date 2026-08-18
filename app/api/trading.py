from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.broker.adapters.alpaca import AlpacaPaperAdapter
from app.broker.paper import PaperBroker
from app.core.config import settings
from app.data.alpaca import AlpacaMarketDataProvider
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.models import DBOrder, DBShadowTrade, DBShadowTradeOutcome, DBTradeIntent
from app.db.session import get_db
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.services.execution import ExecutionService
from app.services.shadow import ShadowService
from app.services.sizing import PositionSizer

router = APIRouter(prefix="/api/trading", tags=["trading"])


async def get_execution_service(db: Annotated[Session, Depends(get_db)]) -> ExecutionService:
    if settings.MARKET_DATA_PROVIDER == "alpaca":
        data_provider = AlpacaMarketDataProvider()
    else:
        data_provider = SyntheticMarketDataProvider()

    if settings.BROKER_PROVIDER == "alpaca":
        broker = AlpacaPaperAdapter()
    else:
        broker = PaperBroker()

    portfolio = PortfolioService(initial_cash=settings.DEFAULT_INITIAL_CASH)
    # Populate portfolio from broker for risk check
    broker_snapshot = await broker.get_account_snapshot()
    portfolio.cash = broker_snapshot.cash
    broker_positions = await broker.get_positions()
    portfolio.positions = {p.symbol: p for p in broker_positions}

    risk_engine = RiskEngine()
    sizer = PositionSizer()

    return ExecutionService(data_provider, broker, portfolio, risk_engine, sizer)


def get_shadow_service() -> ShadowService:
    if settings.MARKET_DATA_PROVIDER == "alpaca":
        provider = AlpacaMarketDataProvider()
    else:
        provider = SyntheticMarketDataProvider()
    return ShadowService(provider)


@router.post("/events/{event_id}/trade-intent")
async def create_trade_intent(
    event_id: str,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ExecutionService, Depends(get_execution_service)],
):
    try:
        intent = await service.create_intent_from_radar(event_id, db)
        return intent
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/intents/{intent_id}/approve")
async def approve_trade_intent(
    intent_id: str,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ExecutionService, Depends(get_execution_service)],
):
    try:
        result = await service.approve_intent(intent_id, db)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/intents")
def get_intents(db: Annotated[Session, Depends(get_db)], limit: int = 50):
    return db.query(DBTradeIntent).order_by(DBTradeIntent.expires_at.desc()).limit(limit).all()


@router.get("/shadow/trades")
def get_shadow_trades(db: Annotated[Session, Depends(get_db)], limit: int = 50):
    return db.query(DBShadowTrade).order_by(DBShadowTrade.created_at.desc()).limit(limit).all()


@router.get("/shadow/performance")
def get_shadow_performance(db: Annotated[Session, Depends(get_db)]):
    outcomes = db.query(DBShadowTradeOutcome).all()
    return outcomes


@router.post("/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ExecutionService, Depends(get_execution_service)],
):
    try:
        result = await service.cancel_order(order_id, db)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/journal/{order_id}/audit")
def get_order_audit(order_id: str, db: Annotated[Session, Depends(get_db)]):
    # Retrieve operational events related to this order
    from app.db.models import DBOperationalEvent

    events = (
        db.query(DBOperationalEvent)
        .filter(DBOperationalEvent.order_id == order_id)
        .order_by(DBOperationalEvent.timestamp.asc())
        .all()
    )
    return events


@router.get("/journal")
def get_trade_journal(db: Annotated[Session, Depends(get_db)], limit: int = 100):
    return db.query(DBOrder).order_by(DBOrder.created_at.desc()).limit(limit).all()
