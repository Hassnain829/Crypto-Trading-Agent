"""`tradeagent brain ...`: the pattern brain's command line."""

from __future__ import annotations

import json
import logging
import time

from tradeagent.brain import runner, scores, store
from tradeagent.config import load_settings


def run(args) -> int:
    settings = load_settings()
    if args.action == "step":
        # Console only: the agent sends this process's output to data/logs/brain.log (two processes must not rotate
        # the agent's own log file).
        logger = logging.getLogger("tradeagent")
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        logger.addHandler(handler)
        runner.idle_priority()
        counts = runner.step(settings)
        logging.getLogger("tradeagent.brain").info("brain step: %s", counts)
        return 0
    if args.action == "backfill":
        say = lambda msg: print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)
        runner.backfill(settings, args.coin, say)
        return 0
    if args.action == "scores":
        runner.idle_priority()
        conn = store.connect(runner.brain_db(settings))
        try:
            n = scores.compute(conn)
            with conn:
                store.set_state(conn, "scores_at", int(time.time() * 1000))
        finally:
            conn.close()
        print(f"scoreboard: {n} setups")
        return 0
    if args.action == "notes":
        conn = store.read_only(runner.brain_db(settings))
        if conn is None:
            print("no brain database yet: run `tradeagent brain step` or `tradeagent brain backfill` first")
            return 1
        order = {"1d": 0, "4h": 1, "1h": 2, "15m": 3}
        rows = conn.execute("SELECT symbol, tf, candle, lines FROM notes" + (" WHERE symbol = ?" if args.coin else ""),
                            (args.coin,) if args.coin else ()).fetchall()
        for sym, tf, candle, lines in sorted(rows, key=lambda r: (r[0], order.get(r[1], 9))):
            print(f"{sym} {tf} (candle {time.strftime('%Y-%m-%d %H:%M', time.gmtime(candle / 1000))} UTC)")
            for line in json.loads(lines):
                print(f"   {line}")
        conn.close()
        return 0
    return 2
