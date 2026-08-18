import asyncio

from app.core.config import settings
from app.data.alpaca import AlpacaMarketDataProvider
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.init_db import init_db
from app.db.session import SessionLocal
from app.services.radar import RadarService


async def main():
    print("--- Radar Smoke Test ---")
    init_db()

    # Use Alpaca if configured, else synthetic
    if (
        settings.ALPACA_API_KEY
        and settings.ALPACA_SECRET_KEY
        and settings.MARKET_DATA_PROVIDER == "alpaca"
    ):
        provider = AlpacaMarketDataProvider()
        print("Using Alpaca Market Data Provider")
    else:
        provider = SyntheticMarketDataProvider()
        print("Using Synthetic Market Data Provider")

    service = RadarService(provider)

    print(f"Watchlist: {service.get_watchlist()}")

    with SessionLocal() as db:
        print("\nRunning scan...")
        result = await service.scan_watchlist(db)

        print(f"Scan ID: {result['scan_id']}")
        print(f"Events Generated: {result['events_generated']}")

        print("\nSnapshots:")
        for s in result["snapshots"]:
            print(
                f"  {s.symbol}: ${s.last_price} ({s.change_pct}%) - "
                f"Signals: {s.signal_count} ({s.strongest_signal})"
            )

        if result["errors"]:
            print("\nErrors:")
            for sym, err in result["errors"].items():
                print(f"  {sym}: {err}")

        print("\nRecent Radar Events from DB:")
        events = service.get_recent_events(db, limit=5)
        for e in events:
            print(
                f"  {e.event_time} - {e.symbol}: {e.signal_type} "
                f"({e.direction}) - Severity: {e.severity}"
            )


if __name__ == "__main__":
    asyncio.run(main())
