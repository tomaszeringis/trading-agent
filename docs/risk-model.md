# Risk Model

The Risk Engine is the authoritative gatekeeper for all order submissions.

### Controls
- **Symbol Universe:** Only allowed symbols can be traded.
- **Position Limits:** Max notional and max % of equity per symbol.
- **Exposure Limits:** Gross and net portfolio exposure limits.
- **Daily Limits:** Max orders per day and max daily loss.
- **Data Integrity:** Rejection of stale market data or quotes.
- **Liquidity:** Min liquidity and max spread checks.
- **Account Protection:** Global kill switch and drawdown-based suspension.

### Decision Flow
1. Validation of intent schema and fields.
2. Check against global and account-level limits.
3. Check against symbol-specific and strategy-specific limits.
4. Return a structured `RiskDecision` with reason codes.
