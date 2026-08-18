import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from alpaca.trading.enums import OrderSide

from app.broker.adapters.alpaca import AlpacaPaperAdapter
from app.models.domain import RiskDecision, Side


@pytest.fixture
def mock_settings():
    with patch("app.broker.adapters.alpaca.settings") as mock:
        mock.ALPACA_API_KEY = "test_key"
        mock.ALPACA_SECRET_KEY = "test_secret"
        mock.ALPACA_PAPER = True
        mock.LIVE_TRADING_ENABLED = False
        yield mock


@pytest.fixture
def adapter(mock_settings):
    with patch("app.broker.adapters.alpaca.TradingClient"):
        return AlpacaPaperAdapter()


def test_get_fills_mapping(adapter):
    mock_order = MagicMock()
    mock_order.id = "order_1"
    mock_order.symbol = "AAPL"
    mock_order.side = OrderSide.BUY
    mock_order.filled_qty = "10.5"
    mock_order.filled_avg_price = "150.25"
    mock_order.filled_at = datetime.now(timezone.utc)
    mock_order.status = "filled"

    adapter.client.get_orders.return_value = [mock_order]

    fills = asyncio.run(adapter.get_fills())

    assert len(fills) == 1
    assert fills[0].order_id == "order_1"
    assert fills[0].quantity == Decimal("10.5")
    assert fills[0].price == Decimal("150.25")
    assert fills[0].side == Side.BUY


def test_get_fills_skips_unfilled(adapter):
    mock_order = MagicMock()
    mock_order.filled_qty = "0"
    adapter.client.get_orders.return_value = [mock_order]

    fills = asyncio.run(adapter.get_fills())
    assert len(fills) == 0


def test_get_clock(adapter):
    mock_clock = MagicMock()
    mock_clock.timestamp = datetime.now(timezone.utc)
    mock_clock.is_open = True
    mock_clock.next_open = datetime.now(timezone.utc)
    mock_clock.next_close = datetime.now(timezone.utc)

    adapter.client.get_clock.return_value = mock_clock

    clock = asyncio.run(adapter.get_clock())

    assert clock.is_open is True
    assert clock.timestamp == mock_clock.timestamp


def test_agent_respects_human_approval():
    from unittest.mock import AsyncMock

    from app.models.domain import Bar
    from app.services.agent import TradingAgent

    mock_provider = MagicMock()
    mock_broker = MagicMock()
    mock_portfolio = MagicMock()
    mock_risk = MagicMock()

    # Mock async methods
    mock_broker.get_open_orders = AsyncMock(return_value=[])
    mock_broker.get_positions = AsyncMock(return_value=[])
    mock_broker.get_account_snapshot = AsyncMock(return_value=MagicMock(cash=Decimal("10000")))
    mock_broker.submit_order = AsyncMock()

    agent = TradingAgent(mock_provider, mock_broker, mock_portfolio, mock_risk)

    # Setup mock signal and bar
    mock_strategy = MagicMock()
    mock_strategy.strategy_id = "test_strat"
    mock_strategy.parameters = {"lookback_days": 5}
    mock_strategy.generate_signal.return_value = MagicMock(side=Side.BUY, signal_id="sig_1")

    bar = Bar(
        symbol="AAPL",
        timestamp=datetime.now(timezone.utc),
        open=Decimal("100"),
        high=Decimal("105"),
        low=Decimal("95"),
        close=Decimal("100"),
        volume=Decimal("1000"),
    )
    mock_provider.get_bars.return_value = [bar]
    mock_provider.get_latest_bar.return_value = bar
    mock_provider.get_latest_quote.return_value = None

    mock_portfolio.get_snapshot.return_value = MagicMock(
        total_equity=Decimal("10000"), cash=Decimal("10000")
    )

    # Decision requires human approval
    mock_risk.evaluate.return_value = RiskDecision(
        approved=True, requires_human_approval=True, reason_codes=[], message="Wait for human"
    )

    result = asyncio.run(agent.run_once("AAPL", mock_strategy))

    # Should NOT have called submit_order
    mock_broker.submit_order.assert_not_called()
    assert result["order"] is None
    assert result["decision"].requires_human_approval is True
