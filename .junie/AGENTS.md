# Instructions for Coding Agents

- Read README.md and architecture before editing.
- Maintain modular domain boundaries.
- **Paper trading is the default and only enabled execution mode.**
- NEVER commit credentials.
- NEVER bypass risk checks.
- Strategy code MUST NOT directly execute orders.
- Execution MUST go through risk validation.
- Backtests MUST avoid look-ahead bias.
- Use timezone-aware timestamps.
- Use `Decimal` where precision matters for money.
- Add tests for business logic.
- Run tests and lint before declaring a task complete.
- Prefer small changes and avoid unnecessary dependencies.
- Update README when commands or architecture change.
