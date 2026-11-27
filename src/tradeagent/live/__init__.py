"""Live trading on Binance USDT-M (Phase 6; docs/phases/phase-6-live-trading.md).

Two environments that never mix: "demo" (Binance Demo Trading, fake money, demo-fapi.binance.com) and "live" (real
money). The trader (trader.py) takes exactly the shadow engine's entries (planner.py uses the engine's own code), puts
the stop and target on Binance right after every fill, and reconciles its records with Binance.
"""

ENVS = ("demo", "live")
