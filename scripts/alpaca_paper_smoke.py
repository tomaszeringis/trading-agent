import asyncio
from datetime import datetime, timedelta, timezone

from app.broker.adapters.alpaca import AlpacaPaperAdapter
from app.core.config import settings
from app.data.alpaca import AlpacaMarketDataProvider


async def main():
    print("--- Alpaca Paper Smoke Script (Read-Only) ---")

    if not settings.ALPACA_API_KEY or not settings.ALPACA_SECRET_KEY:
        print("Error: Alpaca credentials not configured in .env or environment.")
        return

    print(f"Environment: {settings.APP_ENV}")
    print(f"Paper Trading: {settings.ALPACA_PAPER}")
    print(f"Live Trading Enabled: {settings.LIVE_TRADING_ENABLED}")

    try:
        broker = AlpacaPaperAdapter()
        print("\n1. Checking Account...")
        snapshot = await broker.get_account_snapshot()
        print(f"Equity: {snapshot.total_equity}")
        print(f"Cash: {snapshot.cash}")
        print(f"Buying Power: {snapshot.buying_power}")

        print("\n2. Checking Positions...")
        positions = await broker.get_positions()
        print(f"Found {len(positions)} positions.")
        for p in positions:
            print(f"  {p.symbol}: {p.quantity} @ {p.average_price} (Current: {p.current_price})")

        print("\n3. Checking Open Orders...")
        orders = await broker.get_open_orders()
        print(f"Found {len(orders)} open orders.")
        for o in orders:
            print(f"  {o.id}: {o.symbol} {o.side} {o.quantity} {o.status}")

        print("\n4. Checking Fills (Recent Sync)...")
        fills = await broker.get_fills()
        print(f"Found {len(fills)} fills in recent synchronization.")
        for f in fills[:5]:
            print(f"  {f.timestamp} - {f.symbol}: {f.side} {f.quantity} @ {f.price}")

        print("\n5. Checking Market Data (SPY)...")
        try:
            md = AlpacaMarketDataProvider()
            now = datetime.now(timezone.utc)
            # Fetch last 5 days to ensure we hit trading days
            bars = md.get_bars("SPY", now - timedelta(days=5), now)
            print(f"Fetched {len(bars)} SPY bars.")
            if bars:
                latest = bars[-1]
                print(f"  Latest SPY Close: {latest.close} at {latest.timestamp}")
        except Exception as md_err:
            print(f"  Market data check failed: {md_err}")

        print("\nSmoke test completed successfully (Read-Only).")

    except Exception as e:
        print(f"\nError during smoke test: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
