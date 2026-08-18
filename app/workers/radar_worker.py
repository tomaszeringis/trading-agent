import asyncio
import logging
from datetime import datetime, timezone

from app.core.config import settings
from app.data.alpaca import AlpacaMarketDataProvider
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.models import DBWorkerHeartbeat
from app.db.session import SessionLocal
from app.services.radar import RadarService
from app.services.shadow import ShadowService

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("radar_worker")


async def update_heartbeat(db, status="OK", error=None, success=False):
    hb = db.query(DBWorkerHeartbeat).filter(DBWorkerHeartbeat.worker_name == "radar").first()
    if not hb:
        hb = DBWorkerHeartbeat(
            worker_name="radar", last_heartbeat_at=datetime.now(timezone.utc), status=status
        )
        db.add(hb)

    hb.last_heartbeat_at = datetime.now(timezone.utc)
    hb.status = status
    if success:
        hb.last_success_at = datetime.now(timezone.utc)
    if error:
        hb.last_error = str(error)
    db.commit()


async def run_worker():
    logger.info("Starting Radar Worker...")
    logger.info(f"Watchlist: {settings.RADAR_SYMBOLS}")
    logger.info(f"Refresh Interval: {settings.RADAR_REFRESH_SECONDS}s")

    if settings.MARKET_DATA_PROVIDER == "alpaca":
        provider = AlpacaMarketDataProvider()
    else:
        provider = SyntheticMarketDataProvider()

    service = RadarService(provider)

    while True:
        try:
            if not settings.RADAR_ENABLED:
                logger.info("Radar is disabled in settings. Sleeping...")
                await asyncio.sleep(settings.RADAR_REFRESH_SECONDS)
                continue

            logger.info(f"Starting radar scan at {datetime.now(timezone.utc)}")
            with SessionLocal() as db:
                await update_heartbeat(db)
                result = await service.scan_watchlist(db)
                logger.info(
                    f"Scan complete. Symbols: {len(result['results'])}, "
                    f"Signals: {result['events_generated']}"
                )
                if result["errors"]:
                    logger.warning(f"Scan had errors: {result['errors']}")
                    await update_heartbeat(db, status="DEGRADED", error=result["errors"])
                else:
                    await update_heartbeat(db, status="OK", success=True)

                # Evaluate Shadow Trades
                if settings.SHADOW_TRADING_ENABLED:
                    shadow_service = ShadowService(provider)
                    await shadow_service.evaluate_outcomes(db)

        except Exception as e:
            logger.error(f"Error in radar worker: {e}", exc_info=True)
            with SessionLocal() as db:
                await update_heartbeat(db, status="ERROR", error=e)

        await asyncio.sleep(settings.RADAR_REFRESH_SECONDS)


if __name__ == "__main__":
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        logger.info("Radar worker stopped by user.")
