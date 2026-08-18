# Trading Agent

A modular, local/self-hosted trading research and PAPER-TRADING platform.

## Architecture

The platform follows a structured flow from market data to audited execution:

```mermaid
graph TD
    Data[Market Data Adapter] --> Norm[Normalization]
    Norm --> Indicators[Technical Indicators]
    Indicators --> Signals[Signal Engine]
    Signals --> Evidence[Evidence/Research]
    Evidence --> AI[Optional Model Gateway]
    AI --> Intent[Trade Intent]
    Intent --> Risk[Risk Engine]
    Risk --> Approval[Human/Auto Approval]
    Approval --> Broker[Broker Adapter]
    Broker --> OrderSM[Order State Machine]
    OrderSM --> Portfolio[Portfolio Accounting]
    Portfolio --> Audit[Audit/Observability]
```

## Features

- **Multi-Adapter Support:** Canonical interfaces for Market Data and Brokers (including Alpaca Paper).
- **Deterministic Risk Engine:** Comprehensive controls for exposure, position size, daily limits, and data staleness.
- **Evidence-Rich Signals:** Strategies generate signals with detailed technical evidence and reasoning.
- **Optional AI Advisory:** Vendor-agnostic model gateway for signal research and thesis generation.
- **Audited Execution:** Full decision chain persistence and order state machine for traceability.
- **Shadow Trading:** Hypothetical execution tracking for signal performance research.
- **Backtesting:** High-fidelity event-driven backtesting reusing production risk and execution logic.
- **Rich Dashboard:** Streamlit-based Radar, Research, and Portfolio management views.

## Safety

**LIVE TRADING IS DISABLED.** This platform is for research and paper trading only.
Risk validation is mandatory and cannot be bypassed by strategies or AI.

## Quick Start

1. **Install dependencies:**
   ```bash
   pip install .
   ```

2. **Run Demo:**
   ```bash
   python scripts/demo.py
   ```

3. **Start API:**
   ```bash
   uvicorn app.api.main:app --reload
   ```

4. **Start Dashboard:**
   ```bash
   streamlit run dashboard/app.py
   ```

## Windows & Alpaca Paper Setup

To run on Windows with Alpaca Paper trading:

1. **Environment Configuration:**
   Create a `.env` file in the root directory:
   ```text
   ALPACA_API_KEY=your_api_key
   ALPACA_SECRET_KEY=your_secret_key
   ALPACA_PAPER=true
   BROKER_PROVIDER=alpaca
   MARKET_DATA_PROVIDER=alpaca
   ```

2. **Run Connectivity Check:**
   ```powershell
   python scripts/alpaca_paper_smoke.py
   ```

3. **Start Agent Worker:**
   ```powershell
   python -m app.workers.agent_worker
   ```

## Radar System

The Radar system evaluates a watchlist of US stocks using deterministic indicators and rules.

### Configuration

Add these to your `.env`:
```text
RADAR_SYMBOLS=SPY,QQQ,AAPL,MSFT,NVDA,AMZN,META,GOOGL,TSLA
RADAR_TIMEFRAME=5Min
RADAR_LOOKBACK_BARS=200
RADAR_REFRESH_SECONDS=60
RADAR_ENABLED=true
RADAR_SIGNAL_COOLDOWN_SECONDS=900
```

### Running Radar

1. **Manual Scan:**
   Triggered via the Streamlit dashboard or `POST /api/radar/scan`.

2. **Background Worker:**
   ```powershell
   python -m app.workers.radar_worker
   ```

### Radar Rules

- **Trend:** MA Crossovers and alignment.
- **Breakout:** 20-bar high/low breakouts.
- **Momentum:** RSI overbought/oversold.
- **Mean Reversion:** Bollinger Band extremes.
- **VWAP:** Price reclaim/loss of VWAP.
- **Volume:** Unusual volume relative to recent average.

*Note: Radar signals are research candidates, not automatic orders.*

## Execution Workflow

The system provides a safe path from research signal to Alpaca PAPER execution:

1. **Radar Event:** A signal is generated and persisted.
2. **Trade Intent:** User clicks "Create Intent" in the dashboard.
   - Deterministic position sizing is applied.
   - Initial RiskEngine check is performed.
   - `TradeIntent` is created in `AWAITING_APPROVAL` status.
3. **Operator Review:** User reviews the intent, risk decision, and estimated notional.
4. **Approval & Submit:** User confirms and clicks "Approve & Submit".
   - **Fresh Risk Check:** Market data and portfolio state are re-checked instantly.
   - **Submission:** Order is sent to Alpaca Paper.
5. **Reconciliation:** Order fills are synchronized and portfolio state is updated.

## Shadow Trading

Shadow mode allows evaluating signal quality without any broker interaction:

- **Hypothetical Entry:** Signals are tracked as "shadow trades" with entry at current price.
- **Outcome Tracking:** Performance is recorded at 5m, 15m, 60m, and 390m horizons.
- **Metrics:** Return %, Max Favorable Excursion (MFE), and Max Adverse Excursion (MAE).
- **Aggregated Analytics:** View performance by signal type in the dashboard.

*Shadow trades never call broker APIs.*

## Project Layout

- `app/`: Core application logic
  - `agents/`: AI research and model gateway
  - `api/`: FastAPI routes and schemas
  - `backtest/`: Event-driven backtesting engine
  - `broker/`: Broker adapters (Synthetic, Alpaca)
  - `data/`: Market data providers and Parquet storage
  - `models/`: Canonical domain layer
  - `risk/`: Deterministic risk engine
  - `strategies/`: Indicators and signal families
- `dashboard/`: Streamlit dashboard
- `tests/`: Quality assurance suite
- `docs/`: Detailed architectural documentation

## Documentation

- [Architecture](./docs/architecture.md)
- [Risk Model](./docs/risk-model.md)
- [Execution Model](./docs/execution-model.md)
- [Data Provenance](./docs/data-provenance.md)
- [Future Roadmap](./docs/future-roadmap.md)
