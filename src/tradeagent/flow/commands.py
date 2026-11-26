"""`tradeagent flow ...`: the market-flow recorder's command line."""

from __future__ import annotations

import logging
import time

from tradeagent.config import load_settings
from tradeagent.flow import store


def run(args) -> int:
    settings = load_settings()
    if args.action == "run":
        # Console only: the agent sends this process's output to data/logs/flow.log (two processes must not rotate
        # the agent's own log file).
        logger = logging.getLogger("tradeagent")
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        logger.addHandler(handler)
        for noisy in ("httpx", "httpcore", "websockets"):  # one line per request would fill the log
            logging.getLogger(noisy).setLevel(logging.WARNING)
        from tradeagent.flow import recorder

        recorder.run(settings)
        return 0
    if args.action == "status":
        conn = store.read_only(settings.resolve(settings.flow.db))
        if conn is None:
            print("no flow database yet: the agent starts the recorder after its next cycle")
            return 1
        now = int(time.time() * 1000)
        beat = store.get_state(conn, "heartbeat") or {}
        age = (now - int(beat.get("at", 0))) / 1000
        print(f"recorder: {'running' if age < store.ALIVE_MS / 1000 else 'not running'} (heartbeat {age:.0f} s ago,"
              f" pid {beat.get('pid')}, last message {(now - int(beat.get('last_message') or 0)) / 1000:.0f} s ago)")
        for table, col in (("trade_flow", "minute"), ("liquidations", "time"), ("book", "time"), ("cz_liq", "time")):
            for coin, n, first, last in conn.execute(
                    f"SELECT symbol, count(*), min({col}), max({col}) FROM {table} GROUP BY symbol ORDER BY symbol"):
                print(f"  {table:12} {coin:4} {n:8} rows  {time.strftime('%m-%d %H:%M', time.gmtime(first / 1000))}"
                      f" .. {time.strftime('%m-%d %H:%M', time.gmtime(last / 1000))} UTC")
        conn.close()
        return 0
    return 2
