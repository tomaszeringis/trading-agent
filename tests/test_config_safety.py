from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from app.broker.adapters.alpaca import AlpacaPaperAdapter
from app.core.config import Settings


def test_settings_blocks_live_trading():
    # Test that LIVE_TRADING_ENABLED=True raises error
    with pytest.raises(ValidationError) as excinfo:
        Settings(LIVE_TRADING_ENABLED=True)
    assert "LIVE_TRADING_ENABLED must be False" in str(excinfo.value)


def test_settings_blocks_non_paper_alpaca():
    # Test that ALPACA_PAPER=False raises error if provider is alpaca
    with pytest.raises(ValidationError) as excinfo:
        Settings(BROKER_PROVIDER="alpaca", ALPACA_PAPER=False)
    assert "ALPACA_PAPER must be True" in str(excinfo.value)


def test_alpaca_adapter_rejects_unsafe_config():
    # Mock settings to bypass Pydantic validation for internal check test
    mock_settings = MagicMock()
    mock_settings.BROKER_PROVIDER = "alpaca"
    mock_settings.ALPACA_API_KEY = "test_key"
    mock_settings.ALPACA_SECRET_KEY = "test_secret"
    mock_settings.ALPACA_PAPER = False
    mock_settings.LIVE_TRADING_ENABLED = False

    with patch("app.broker.adapters.alpaca.settings", mock_settings):
        with pytest.raises(ValueError) as excinfo:
            AlpacaPaperAdapter()
        assert "AlpacaPaperAdapter ONLY supports paper trading" in str(excinfo.value)


def test_alpaca_adapter_rejects_live_enabled():
    mock_settings = MagicMock()
    mock_settings.BROKER_PROVIDER = "alpaca"
    mock_settings.ALPACA_API_KEY = "test_key"
    mock_settings.ALPACA_SECRET_KEY = "test_secret"
    mock_settings.ALPACA_PAPER = True
    mock_settings.LIVE_TRADING_ENABLED = True

    with patch("app.broker.adapters.alpaca.settings", mock_settings):
        with pytest.raises(ValueError) as excinfo:
            AlpacaPaperAdapter()
        assert "LIVE TRADING IS DISABLED" in str(excinfo.value)


def test_alpaca_adapter_rejects_missing_keys():
    mock_settings = MagicMock()
    mock_settings.BROKER_PROVIDER = "alpaca"
    mock_settings.ALPACA_API_KEY = ""
    mock_settings.ALPACA_SECRET_KEY = ""
    mock_settings.ALPACA_PAPER = True
    mock_settings.LIVE_TRADING_ENABLED = False

    with patch("app.broker.adapters.alpaca.settings", mock_settings):
        with pytest.raises(ValueError) as excinfo:
            AlpacaPaperAdapter()
        assert "ALPACA_API_KEY and ALPACA_SECRET_KEY must be configured" in str(excinfo.value)
