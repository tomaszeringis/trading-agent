import asyncio
import time

from app.broker.paper import PaperBroker
from app.core.config import settings
from app.data.synthetic import SyntheticMarketDataProvider
from app.db.session import SessionLocal
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.services.agent import TradingAgent
from app.strategies.sma import SMAStrategy


async def run_worker():
    print("Starting Agent Worker...")
    provider = SyntheticMarketDataProvider()
    broker = PaperBroker(initial_cash=settings.DEFAULT_INITIAL_CASH)
    portfolio = PortfolioService(initial_cash=settings.DEFAULT_INITIAL_CASH)
    risk = RiskEngine()

    agent = TradingAgent(provider, broker, portfolio, risk)
    strategy = SMAStrategy("sma_worker")
    symbol = "AAPL"

    while True:
        print(f"[{time.ctime()}] Running trading cycle for {symbol}...")
        with SessionLocal() as db:
            result = await agent.run_once(symbol, strategy, db)
            print(f"Result: {result.get('signal').side if result.get('signal') else 'N/A'}")

        await asyncio.sleep(60)  # Run every minute


if __name__ == "__main__":
    asyncio.run(run_worker())
