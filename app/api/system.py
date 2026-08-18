from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.broker.adapters.alpaca import AlpacaPaperAdapter
from app.broker.paper import PaperBroker
from app.core.config import settings
from app.data.alpaca import AlpacaMarketDataProvider
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.models import DBOperationalEvent, DBOrder, DBWorkerHeartbeat
from app.db.session import get_db

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/health")
async def get_health(db: Annotated[Session, Depends(get_db)]) -> Dict[str, Any]:
    health = {"status": "OK", "timestamp": datetime.now(timezone.utc), "components": {}}

    # 1. Database
    try:
        db.execute(text("SELECT 1"))
        health["components"]["database"] = "OK"
    except Exception as e:
        health["components"]["database"] = f"ERROR: {e}"
        health["status"] = "DEGRADED"

    # 2. Broker Connectivity
    broker = None
    clock = None
    try:
        if settings.BROKER_PROVIDER == "alpaca":
            broker = AlpacaPaperAdapter()
        else:
            broker = PaperBroker()

        snapshot = await broker.get_account_snapshot()
        clock = await broker.get_clock()

        health["components"]["broker"] = {
            "status": "OK",
            "provider": settings.BROKER_PROVIDER,
            "mode": "PAPER" if settings.ALPACA_PAPER else "LIVE (BLOCKED)",
            "account_id": str(getattr(snapshot, "account_id", "N/A")),
        }
        health["components"]["market_clock"] = {
            "is_open": clock.is_open,
            "next_open": clock.next_open,
            "next_close": clock.next_close,
        }
    except Exception as e:
        health["components"]["broker"] = f"ERROR: {e}"
        health["status"] = "DEGRADED"

    # 3. Market Data
    try:
        if settings.MARKET_DATA_PROVIDER == "alpaca":
            provider = AlpacaMarketDataProvider()
        else:
            provider = SyntheticMarketDataProvider()

        # Check freshness of a common symbol
        bars = provider.get_bars(
            "SPY", datetime.now(timezone.utc) - timedelta(minutes=15), datetime.now(timezone.utc)
        )

        feed = getattr(provider, "feed", "N/A")
        if feed == "N/A" and settings.MARKET_DATA_PROVIDER == "alpaca":
            feed = settings.ALPACA_DATA_FEED

        if bars:
            age = (datetime.now(timezone.utc) - bars[-1].timestamp).total_seconds()
            is_stale = age >= settings.STALE_DATA_TIMEOUT_SECONDS

            # If market is closed, we expect stale data
            status = "OK"
            if is_stale:
                status = "STALE"
                # Only degrade if market is open
                if clock and clock.is_open:
                    health["status"] = "DEGRADED"

            health["components"]["market_data"] = {
                "status": status,
                "age_seconds": age,
                "feed": feed,
            }
        else:
            # Maybe use latest quote if bars are missing (e.g. weekend)
            try:
                quote = await provider.get_quote("SPY")
                if quote:
                    age = (datetime.now(timezone.utc) - quote.timestamp).total_seconds()
                    is_stale = age >= settings.STALE_DATA_TIMEOUT_SECONDS
                    status = "OK"
                    if is_stale:
                        status = "STALE"
                        if clock and clock.is_open:
                            health["status"] = "DEGRADED"

                    health["components"]["market_data"] = {
                        "status": status,
                        "age_seconds": age,
                        "feed": feed,
                    }
                else:
                    health["components"]["market_data"] = "NO_DATA"
                    if clock and clock.is_open:
                        health["status"] = "DEGRADED"
            except Exception:
                health["components"]["market_data"] = "NO_DATA"
                if clock and clock.is_open:
                    health["status"] = "DEGRADED"
    except Exception as e:
        health["components"]["market_data"] = f"ERROR: {e}"
        health["status"] = "DEGRADED"

    # 4. Workers
    heartbeats = db.query(DBWorkerHeartbeat).all()
    worker_status = {}
    observed_workers = {hb.worker_name for hb in heartbeats}

    # If Radar is enabled, we expect a heartbeat
    expected_workers = []
    if settings.RADAR_ENABLED:
        expected_workers.append("radar_worker")

    for hb in heartbeats:
        age = (
            datetime.now(timezone.utc) - hb.last_heartbeat_at.replace(tzinfo=timezone.utc)
        ).total_seconds()
        status = hb.status
        if age > 300:  # 5 minutes stale
            status = "STALE"
            if hb.worker_name in expected_workers:
                health["status"] = "DEGRADED"
        worker_status[hb.worker_name] = {
            "status": status,
            "last_heartbeat": hb.last_heartbeat_at,
            "last_error": hb.last_error,
        }

    for expected in expected_workers:
        if expected not in observed_workers:
            worker_status[expected] = {"status": "MISSING", "last_heartbeat": None}
            health["status"] = "DEGRADED"

    health["components"]["workers"] = worker_status

    # 5. Risk & AI
    health["risk"] = {"kill_switch": not settings.TRADING_ENABLED}
    health["model"] = {
        "provider": settings.MODEL_PROVIDER,
        "status": "disabled" if settings.MODEL_PROVIDER == "none" else "enabled",
    }

    # 6. Pending Orders
    pending_count = (
        db.query(DBOrder)
        .filter(
            DBOrder.status.in_(
                ["SUBMITTING", "ACCEPTED", "PARTIALLY_FILLED", "RECONCILIATION_REQUIRED"]
            )
        )
        .count()
    )
    health["components"]["pending_orders"] = pending_count
    if db.query(DBOrder).filter(DBOrder.status == "RECONCILIATION_REQUIRED").count() > 0:
        health["status"] = "DEGRADED"

    return health


@router.get("/events")
def get_operational_events(
    db: Annotated[Session, Depends(get_db)], severity: Optional[str] = None, limit: int = 50
) -> List[Any]:
    query = db.query(DBOperationalEvent)
    if severity:
        query = query.filter(DBOperationalEvent.severity == severity)
    return query.order_by(DBOperationalEvent.timestamp.desc()).limit(limit).all()
