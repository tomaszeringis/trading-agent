from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# We need to mock the main function of the smoke script
from scripts.paper_order_smoke import main


def raise_system_exit(code=0):
    raise SystemExit(code)


@pytest.fixture
def mock_dependencies():
    with (
        patch("scripts.paper_order_smoke.AlpacaPaperAdapter") as MockAdapter,
        patch("scripts.paper_order_smoke.AlpacaMarketDataProvider") as MockProvider,
        patch("scripts.paper_order_smoke.settings") as mock_settings,
    ):
        mock_settings.BROKER_PROVIDER = "alpaca"
        mock_settings.ALPACA_PAPER = True
        mock_settings.LIVE_TRADING_ENABLED = False

        broker = MockAdapter.return_value
        provider = MockProvider.return_value

        broker.get_account_snapshot = AsyncMock(
            return_value=MagicMock(total_equity=Decimal("100000"), cash=Decimal("50000"))
        )
        broker.get_positions = AsyncMock(return_value=[])

        yield broker, provider


@pytest.mark.asyncio
async def test_smoke_script_market_closed(mock_dependencies):
    broker, provider = mock_dependencies

    # Market Closed
    broker.get_clock = AsyncMock(
        return_value=MagicMock(
            is_open=False,
            timestamp=datetime.now(timezone.utc),
            next_open=datetime.now(timezone.utc) + timedelta(days=1),
            next_close=datetime.now(timezone.utc) + timedelta(days=1, hours=8),
        )
    )

    # Quote exists but stale
    provider.get_quote.return_value = MagicMock(
        symbol="SPY",
        timestamp=datetime.now(timezone.utc) - timedelta(days=2),
        bid=Decimal("500"),
        ask=Decimal("501"),
        feed="iex",
    )

    with (
        patch(
            "argparse.ArgumentParser.parse_args",
            return_value=MagicMock(submit=True, symbol="SPY", notional=10.0),
        ),
        patch("sys.exit", side_effect=raise_system_exit),
    ):
        with pytest.raises(SystemExit) as excinfo:
            await main()

        assert excinfo.value.code == 0


@pytest.mark.asyncio
async def test_smoke_script_stale_quote_open_market(mock_dependencies):
    broker, provider = mock_dependencies

    # Market Open
    broker.get_clock = AsyncMock(
        return_value=MagicMock(
            is_open=True,
            timestamp=datetime.now(timezone.utc),
            next_open=datetime.now(timezone.utc),
            next_close=datetime.now(timezone.utc) + timedelta(hours=4),
        )
    )

    # Quote stale
    provider.get_quote.return_value = MagicMock(
        symbol="SPY",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=1),
        bid=Decimal("500"),
        ask=Decimal("501"),
        feed="iex",
    )

    with (
        patch(
            "argparse.ArgumentParser.parse_args",
            return_value=MagicMock(submit=True, symbol="SPY", notional=10.0),
        ),
        patch("sys.exit", side_effect=raise_system_exit),
    ):
        with pytest.raises(SystemExit) as excinfo:
            await main()

        assert excinfo.value.code == 1
