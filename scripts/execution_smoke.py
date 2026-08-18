import asyncio
import logging

from app.core.config import settings
from app.data.alpaca import AlpacaMarketDataProvider
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.init_db import init_db
from app.db.models import DBRadarEvent, DBShadowTrade, DBTradeIntent
from app.db.session import SessionLocal
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.services.execution import ExecutionService
from app.services.radar import RadarService
from app.services.shadow import ShadowService
from app.services.sizing import PositionSizer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("execution_smoke")


async def main():
    logger.info("Starting Execution Smoke Test...")
    init_db()

    if settings.MARKET_DATA_PROVIDER == "alpaca":
        provider = AlpacaMarketDataProvider()
    else:
        provider = SyntheticMarketDataProvider()

    radar_service = RadarService(provider)

    # We use PaperBroker for smoke test (read-only mostly)
    from app.broker.adapters.alpaca import AlpacaPaperAdapter
    from app.broker.paper import PaperBroker

    if settings.BROKER_PROVIDER == "alpaca":
        broker = AlpacaPaperAdapter()
    else:
        broker = PaperBroker()

    portfolio = PortfolioService(initial_cash=settings.DEFAULT_INITIAL_CASH)
    # Read state
    snapshot = await broker.get_account_snapshot()
    portfolio.cash = snapshot.cash
    logger.info(f"Account Cash: ${portfolio.cash}")

    risk_engine = RiskEngine()
    sizer = PositionSizer()
    execution_service = ExecutionService(provider, broker, portfolio, risk_engine, sizer)

    with SessionLocal() as db:
        # 1. Trigger Radar Scan
        logger.info("Scanning watchlist...")
        scan_result = await radar_service.scan_watchlist(db)
        logger.info(f"Generated {scan_result['events_generated']} events.")

        # 2. Convert first event to TradeIntent (PREVIEW ONLY)
        events = db.query(DBRadarEvent).order_by(DBRadarEvent.created_at.desc()).limit(1).all()
        if events:
            event = events[0]
            logger.info(f"Converting event {event.id} ({event.symbol}) to TradeIntent...")
            try:
                intent = await execution_service.create_intent_from_radar(event.id, db)
                logger.info(f"TradeIntent created: {intent.intent_id}")
                logger.info(f"Quantity: {intent.requested_quantity}")

                db_intent = (
                    db.query(DBTradeIntent).filter(DBTradeIntent.id == intent.intent_id).first()
                )
                logger.info(f"Status: {db_intent.status}")
                logger.info(f"Risk Decision: {db_intent.risk_decision.get('message')}")
            except Exception as e:
                logger.error(f"Failed to create intent: {e}")
        else:
            logger.info("No radar events generated, skipping conversion test.")

        # 3. Check Shadow Trades
        shadows = db.query(DBShadowTrade).all()
        logger.info(f"Total Shadow Trades: {len(shadows)}")

        # 4. Evaluate Shadow Outcomes
        shadow_service = ShadowService(provider)
        logger.info("Evaluating shadow outcomes...")
        await shadow_service.evaluate_outcomes(db)
        logger.info("Done.")


if __name__ == "__main__":
    asyncio.run(main())
