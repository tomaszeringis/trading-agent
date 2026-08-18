from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.data.alpaca import AlpacaMarketDataProvider
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.session import get_db
from app.services.radar import RadarService

router = APIRouter(prefix="/api/radar", tags=["radar"])


def get_radar_service() -> RadarService:
    if settings.MARKET_DATA_PROVIDER == "alpaca":
        provider = AlpacaMarketDataProvider()
    else:
        # Fallback to synthetic
        provider = SyntheticMarketDataProvider()
    return RadarService(provider)


@router.post("/scan")
async def scan_watchlist(
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[RadarService, Depends(get_radar_service)],
):
    return await service.scan_watchlist(db)


@router.post("/scan/{symbol}")
async def scan_symbol(
    symbol: str,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[RadarService, Depends(get_radar_service)],
):
    snapshot = await service.scan_symbol(symbol, db)
    if not snapshot:
        raise HTTPException(status_code=404, detail=f"No data for symbol {symbol}")
    return snapshot


@router.get("/events")
def get_recent_events(
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[RadarService, Depends(get_radar_service)],
    limit: int = 50,
):
    return service.get_recent_events(db, limit)


@router.get("/watchlist")
def get_watchlist(service: Annotated[RadarService, Depends(get_radar_service)]):
    return service.get_watchlist()


@router.get("/scans")
def get_latest_scans(
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[RadarService, Depends(get_radar_service)],
    limit: int = 10,
):
    return service.get_latest_scans(db, limit)
