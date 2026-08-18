import argparse
import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.broker.adapters.alpaca import AlpacaPaperAdapter
from app.broker.paper import PaperBroker
from app.core.config import settings
from app.data.alpaca import AlpacaMarketDataProvider
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.session import SessionLocal
from app.models.domain import OrderType, Side, TradeIntent
from app.portfolio.service import PortfolioService
from app.services.reconciliation import ReconciliationService


async def main():
    parser = argparse.ArgumentParser(description="Alpaca PAPER Order Smoke Test")
    parser.add_argument("--submit", action="store_true", help="Submit a small paper order")
    parser.add_argument("--symbol", type=str, default="SPY", help="Symbol to trade")
    parser.add_argument(
        "--notional", type=float, default=10.0, help="Notional amount for the order"
    )
    args = parser.parse_args()

    print("=== Alpaca PAPER Order Smoke Test ===")
    print(f"BROKER_PROVIDER: {settings.BROKER_PROVIDER}")
    print(f"ALPACA_PAPER: {settings.ALPACA_PAPER}")
    print(f"LIVE_TRADING_ENABLED: {settings.LIVE_TRADING_ENABLED}")

    if settings.BROKER_PROVIDER == "alpaca":
        broker = AlpacaPaperAdapter()
        provider = AlpacaMarketDataProvider()
    else:
        broker = PaperBroker()
        provider = SyntheticMarketDataProvider()

    # 1. Basic Checks
    print("\n[1] Basic Checks")
    snapshot = await broker.get_account_snapshot()
    print(f"Account Equity: ${snapshot.total_equity:,.2f}")
    print(f"Cash: ${snapshot.cash:,.2f}")

    positions = await broker.get_positions()
    print(f"Open Positions: {len(positions)}")
    for p in positions:
        print(f"  - {p.symbol}: {p.quantity} @ {p.average_price}")

    # 2. Market Clock
    print("\n[2] Market Clock")
    clock = await broker.get_clock()
    print(f"Market Open: {clock.is_open}")
    print(f"Broker Time: {clock.timestamp}")
    print(f"Next Open:   {clock.next_open}")
    print(f"Next Close:  {clock.next_close}")

    # 3. Market Data
    print("\n[3] Market Data")
    quote = provider.get_quote(args.symbol)
    if not quote:
        print(f"ERROR: No quote available for {args.symbol} (QUOTE_UNAVAILABLE)")
        sys.exit(1)

    # Calculate data age
    age = (datetime.now(timezone.utc) - quote.timestamp).total_seconds()
    print(f"Latest {args.symbol} Quote:")
    print(f"  Bid: {quote.bid} | Ask: {quote.ask}")
    print(f"  Timestamp: {quote.timestamp} (Age: {age:.1f}s)")
    print(f"  Feed: {getattr(quote, 'feed', 'unknown')}")

    # Price selection: midpoint
    latest_price = (quote.bid + quote.ask) / 2
    print(f"Reference Price (Mid): ${latest_price:.4f}")

    # Freshness check
    MAX_AGE = 30.0
    is_stale = age > MAX_AGE
    if is_stale:
        print(f"WARNING: Quote is stale (> {MAX_AGE}s)")

    # 4. Order Submission (If requested)
    if args.submit:
        if not clock.is_open:
            print("\nMARKET CLOSED")
            print("PAPER order submission smoke test skipped.")
            print("Run again while the market is open.")
            sys.exit(0)

        if is_stale:
            print("\nERROR: Cannot submit order with stale market data (QUOTE_STALE)")
            sys.exit(1)

        print("\n!!! EXPLICIT PAPER ORDER SUBMISSION !!!")
        print(f"Symbol: {args.symbol}")
        print("Side: BUY")
        print(f"Requested Notional: ${args.notional}")
        print(f"Estimated Quantity: {args.notional / float(latest_price):.4f}")

        confirmation = input("\nType 'PAPER' to submit order: ")
        if confirmation != "PAPER":
            print("Aborted.")
            sys.exit(0)

        intent = TradeIntent(
            intent_id=str(uuid.uuid4()),
            symbol=args.symbol,
            side=Side.BUY,
            requested_notional=Decimal(str(args.notional)),
            order_type=OrderType.MARKET,
            strategy_id="smoke_test",
            market_data_timestamp=quote.timestamp,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )

        print("Submitting...")
        try:
            order = await broker.submit_order(intent)
            print(f"SUCCESS: Order {order.id} submitted.")
            print(f"Client Order ID: {order.client_order_id}")
            print(f"Status: {order.status}")

            # 5. Polling & Reconciliation
            print("\n[5] Polling for completion (max 60s)...")
            start_time = datetime.now()
            while (datetime.now() - start_time).total_seconds() < 60:
                await asyncio.sleep(5)
                # Check status
                status_order = await broker.get_order_by_client_id(order.client_order_id)
                print(f"  - Status: {status_order.status} (Filled: {status_order.quantity})")
                if status_order.status in ["FILLED", "REJECTED", "CANCELLED", "EXPIRED"]:
                    break

            # Run reconciliation
            print("\n[6] Running Reconciliation")
            with SessionLocal() as db:
                portfolio = PortfolioService(initial_cash=snapshot.cash)
                portfolio.positions = {p.symbol: p for p in positions}

                recon = ReconciliationService(broker, db, portfolio)
                result = await recon.reconcile()
                print(f"Reconciliation OK: {result.ok}")
                if not result.ok:
                    print(f"Mismatches: {result.order_mismatches}")

        except Exception as e:
            print(f"ERROR submitting order: {e}")
            sys.exit(1)
    else:
        print("\nREAD-ONLY MODE. Use --submit to perform a PAPER trade.")

    print("\nDone.")


if __name__ == "__main__":
    asyncio.run(main())
