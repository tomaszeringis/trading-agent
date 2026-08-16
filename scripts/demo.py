import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.backtest.engine import BacktestEngine
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.init_db import init_db
from app.strategies.sma import SMAStrategy


def run_demo():
    print("=== Trading Agent Demo ===")

    # 1. Initialize Database
    print("Initializing database...")
    init_db()

    # 2. Generate Data
    print("Generating synthetic market data for AAPL...")
    provider = SyntheticMarketDataProvider(seed=42)
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=100)
    bars = provider.get_bars("AAPL", start, end)
    print(f"Generated {len(bars)} bars.")

    # 3. Define Strategy
    print("Configuring SMA Crossover strategy (Fast: 10, Slow: 20)...")
    strategy = SMAStrategy("demo_sma", {"fast_window": 10, "slow_window": 20})

    # 4. Run Backtest
    print("Running backtest...")
    engine = BacktestEngine(initial_cash=Decimal("100000.0"))
    results = engine.run("AAPL", bars, strategy)

    # 5. Print Results
    print("\n=== Backtest Results ===")
    print(f"Initial Cash:   ${results['initial_cash']:,.2f}")
    print(f"Final Equity:   ${results['final_equity']:,.2f}")
    print(f"Total Return:   {results['total_return'] * 100:.2f}%")
    print(f"Max Drawdown:   {results['max_drawdown'] * 100:.2f}%")
    print(f"Trades Executed: {results['number_of_trades']}")

    if results["fills"]:
        print("\nLast 5 Trades:")
        for fill in results["fills"][-5:]:
            ts = fill["timestamp"]
            side = fill["side"]
            qty = fill["quantity"]
            sym = fill["symbol"]
            px = fill["price"]
            print(f"  {ts} - {side} {qty} {sym} @ {px:.2f}")

    print("\nDemo completed successfully!")


if __name__ == "__main__":
    run_demo()
