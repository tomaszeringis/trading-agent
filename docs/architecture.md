# Architecture

The system follows a modular, provider-independent architecture with clear domain boundaries.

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

### Key Principles
- **Strategy isolation:** Strategies only generate signals, never execute trades.
- **Risk authoritative:** Every trade must pass through the deterministic Risk Engine.
- **Provider agnostic:** All external interactions (Data, Broker, AI) are behind canonical interfaces.
- **Paper by default:** Live trading is intentionally disabled in this MVP.
