import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.backtest.engine import BacktestEngine
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.init_db import init_db
from app.strategies.breakout import BreakoutStrategy
from app.strategies.sma import SMAStrategy


async def run_demo():
    print("=== Trading Agent Demo ===")

    # 1. Initialize Database
    print("Initializing database...")
    init_db()

    # 2. Generate Data
    print("Generating synthetic market data for AAPL...")
    provider = SyntheticMarketDataProvider(seed=42)
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=300)
    bars = provider.get_bars("AAPL", start, end)
    print(f"Generated {len(bars)} bars.")

    # 3. Define Strategies
    print("Configuring Strategies...")
    sma_strategy = SMAStrategy("demo_sma", {"fast_window": 10, "slow_window": 20})
    breakout_strategy = BreakoutStrategy("demo_breakout", {"lookback": 20, "volume_threshold": 1.5})

    # 4. Run Backtest (SMA)
    print("\nRunning Backtest: SMA Crossover...")
    engine_sma = BacktestEngine(initial_cash=Decimal("100000.0"))
    results_sma = await engine_sma.run("AAPL", bars, sma_strategy)

    # 5. Print SMA Results
    print("\n=== SMA Backtest Results ===")
    print(f"Initial Cash:   ${results_sma['initial_cash']:,.2f}")
    print(f"Final Equity:   ${results_sma['final_equity']:,.2f}")
    print(f"Total Return:   {results_sma['total_return'] * 100:.2f}%")
    print(f"Max Drawdown:   {results_sma['max_drawdown'] * 100:.2f}%")
    print(f"Trades Executed: {results_sma['number_of_trades']}")

    # 6. Run Backtest (Breakout)
    print("\nRunning Backtest: Breakout...")
    engine_breakout = BacktestEngine(initial_cash=Decimal("100000.0"))
    results_breakout = await engine_breakout.run("AAPL", bars, breakout_strategy)

    # 7. Print Breakout Results
    print("\n=== Breakout Backtest Results ===")
    print(f"Initial Cash:   ${results_breakout['initial_cash']:,.2f}")
    print(f"Final Equity:   ${results_breakout['final_equity']:,.2f}")
    print(f"Total Return:   {results_breakout['total_return'] * 100:.2f}%")
    print(f"Max Drawdown:   {results_breakout['max_drawdown'] * 100:.2f}%")
    print(f"Trades Executed: {results_breakout['number_of_trades']}")

    if results_breakout["fills"]:
        print("\nLast 5 Breakout Trades:")
        for fill in results_breakout["fills"][-5:]:
            ts = fill["timestamp"]
            side = fill["side"]
            qty = fill["quantity"]
            sym = fill["symbol"]
            px = fill["price"]
            print(f"  {ts} - {side} {qty} {sym} @ {px:.2f}")

    print("\nDemo completed successfully!")


if __name__ == "__main__":
    asyncio.run(run_demo())
