"""Journal schema migrations, applied in order. Never edit a released migration; add a new one.

Each entry is (version, name, sql). Later phases add their own tables (snapshots, candles,
trades, ...) as new migrations when those tables are designed.
"""

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "initial",
        """
CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    ts INTEGER NOT NULL,              -- milliseconds since epoch, UTC
    level TEXT NOT NULL,              -- INFO / WARNING / ERROR
    source TEXT NOT NULL,             -- e.g. doctor, reader, watchdog
    message TEXT NOT NULL,
    data_json TEXT
);
CREATE INDEX idx_events_ts ON events (ts);

-- Dashboard overrides of settings.yaml values (Phase 4).
CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE settings_audit (
    id INTEGER PRIMARY KEY,
    ts INTEGER NOT NULL,
    key TEXT NOT NULL,
    old_json TEXT,
    new_json TEXT,
    source TEXT NOT NULL              -- dashboard / cli / research
);
""",
    ),
    (
        2,
        "snapshots",
        """
CREATE TABLE indicator_settings (
    signal_version INTEGER PRIMARY KEY,
    settings_hash TEXT NOT NULL UNIQUE,   -- sha256 of the canonical inputs JSON
    settings_json TEXT NOT NULL,          -- indicator inputs per layout and chart
    created_at INTEGER NOT NULL
);

CREATE TABLE snapshots (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,                 -- agent symbol, e.g. XRP
    timeframe TEXT NOT NULL,              -- 5m, 15m, 1h, 4h
    bar_time INTEGER NOT NULL,            -- candle open time, ms UTC
    signal_version INTEGER NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,   -- TradingView's candle
    values_json TEXT NOT NULL,            -- {indicator: {field: value}}
    problems_json TEXT,                   -- NULL when the snapshot passed validation
    read_at INTEGER NOT NULL,             -- Binance server time, ms
    latency_ms INTEGER NOT NULL,          -- read_at minus the candle close time
    UNIQUE (symbol, timeframe, bar_time, signal_version)
);
CREATE INDEX idx_snapshots_bar ON snapshots (symbol, timeframe, bar_time);
""",
    ),
    (
        3,
        "shadow",
        """
ALTER TABLE snapshots ADD COLUMN source TEXT NOT NULL DEFAULT 'live';   -- live | backfill

CREATE TABLE candles (                     -- Binance USDT-M, closed candles only
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    open_time INTEGER NOT NULL,            -- ms UTC
    open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL, volume REAL NOT NULL,
    PRIMARY KEY (symbol, timeframe, open_time)
) WITHOUT ROWID;

CREATE TABLE funding (
    symbol TEXT NOT NULL,
    funding_time INTEGER NOT NULL,         -- ms UTC
    rate REAL NOT NULL,
    PRIMARY KEY (symbol, funding_time)
) WITHOUT ROWID;

CREATE TABLE market_info (
    symbol TEXT PRIMARY KEY,
    tick_size REAL, step_size REAL, min_qty REAL, min_notional REAL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE variants (
    id TEXT PRIMARY KEY,
    params_json TEXT NOT NULL,
    params_hash TEXT NOT NULL,
    role TEXT NOT NULL,                    -- baseline | challenger | retired
    parent TEXT,
    created_at INTEGER NOT NULL
);

CREATE TABLE setups (                      -- trigger events and what happened to them, per variant
    id INTEGER PRIMARY KEY,
    variant_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    side TEXT NOT NULL,                    -- long | short
    trigger_time INTEGER NOT NULL,         -- open time of the trigger candle
    status TEXT NOT NULL,                  -- pending | confirmed | expired | cancelled
    confirm_time INTEGER,
    signal_version INTEGER NOT NULL,
    UNIQUE (variant_id, symbol, timeframe, side, trigger_time)
);
CREATE INDEX idx_setups_pending ON setups (variant_id, symbol, timeframe, status);

CREATE TABLE trades (
    id INTEGER PRIMARY KEY,
    book TEXT NOT NULL,                    -- exploration | paper | live
    variant_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    side TEXT NOT NULL,
    setup_id INTEGER,
    signal_version INTEGER NOT NULL,
    trigger_time INTEGER NOT NULL,
    confirm_time INTEGER NOT NULL,         -- open time of the confirming candle
    entry_time INTEGER NOT NULL,           -- open time of the 1m candle used for the entry
    taken INTEGER NOT NULL,                -- 1 = the rules take it; 0 = counterfactual (filtered out)
    reason TEXT,                           -- why it was filtered out or invalid
    exit_mode TEXT NOT NULL,               -- fixed | hybrid
    entry_ref REAL NOT NULL,               -- expected entry price (before slippage)
    stop_initial REAL NOT NULL,
    target REAL,
    status TEXT NOT NULL,                  -- open | closed | invalid
    exit_time INTEGER,
    exit_reason TEXT,
    r_gross REAL, fees_r REAL, slippage_r REAL, funding_r REAL, r_net REAL, mfe_r REAL, mae_r REAL,
    ambiguous INTEGER NOT NULL DEFAULT 0,  -- stop and target touched inside the same 1m candle
    context_json TEXT NOT NULL,            -- indicator values, HTF state and filter results at confirmation
    state_json TEXT NOT NULL,              -- simulator state
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE (book, variant_id, symbol, timeframe, side, confirm_time)
);
CREATE INDEX idx_trades_status ON trades (book, status);
CREATE INDEX idx_trades_variant ON trades (book, variant_id, status);

CREATE TABLE engine_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
""",
    ),
    (
        4,
        "accounts",
        """
CREATE TABLE account_state (
    account TEXT PRIMARY KEY,              -- paper (live is added in Phase 6)
    balance REAL NOT NULL,                 -- realized balance in USDT
    day TEXT,                              -- current UTC day (YYYY-MM-DD)
    day_start_balance REAL,
    last_entry_time INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL
);

CREATE TABLE account_trades (              -- every baseline signal the account saw: opened or rejected
    id INTEGER PRIMARY KEY,
    account TEXT NOT NULL,
    trade_id INTEGER NOT NULL,             -- the exploration trade it follows (same signal, same fills)
    variant_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    side TEXT NOT NULL,
    status TEXT NOT NULL,                  -- open | closed | rejected
    reject_reason TEXT,
    entry_time INTEGER NOT NULL,
    entry_fill REAL, stop REAL,
    qty REAL, notional REAL, leverage REAL, risk_usd REAL,
    balance_before REAL,
    exit_time INTEGER, exit_reason TEXT,
    pnl_usd REAL, fees_usd REAL, funding_usd REAL, r_net REAL, account_pct REAL, balance_after REAL,
    notes TEXT,                            -- e.g. size reduced by the leverage cap
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE (account, trade_id)
);
CREATE INDEX idx_account_trades_status ON account_trades (account, status);
""",
    ),
    (
        5,
        "account baseline",
        """
-- The variant the account follows. A newly promoted baseline is followed from its promotion on.
ALTER TABLE account_state ADD COLUMN baseline TEXT;
""",
    ),
    (
        6,
        "trade drawings",
        """
CREATE TABLE trade_drawings (              -- paper trades drawn on the TradingView charts
    account_trade_id INTEGER PRIMARY KEY,
    layout_id TEXT NOT NULL,               -- AGENT layout the drawing was made in
    shape_ids TEXT NOT NULL,               -- JSON list of TradingView drawing ids (position tool, result label)
    drawn_state TEXT NOT NULL,             -- open | closed: the paper trade's status when it was drawn
    updated_at INTEGER NOT NULL
);
""",
    ),
    (
        7,
        "forward test start",
        """
-- When the current forward test started (paper-reset --from-now); NULL = the account replays history.
ALTER TABLE account_state ADD COLUMN started_at INTEGER;
""",
    ),
    (
        8,
        "dashboard",
        """
CREATE TABLE agent_status (                -- the agent's heartbeat and start info, read by the dashboard
    key TEXT PRIMARY KEY,                  -- agent | heartbeat
    value_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE baseline_history (            -- every strategy version the paper account followed
    version TEXT PRIMARY KEY,              -- v0, v1, v2, ...
    variant_id TEXT,
    adopted_at INTEGER NOT NULL,           -- ms UTC
    summary TEXT NOT NULL,
    expectancy_r REAL,                     -- net R per trade on the evidence it was chosen on
    trades INTEGER,
    paper_return_pct REAL,                 -- the paper account replayed on the same history
    evidence TEXT
);
-- The versions chosen before this table existed (docs/research/2026-10-03-strategy-review.md, ~100 days).
INSERT INTO baseline_history VALUES
    ('v0', NULL, 1790899200000, 'The video checklist: Q-Trend arrow, Klinger colour and candle colour; 10-candle swing stop; 1.5R target; market entry',
     -0.159, 1104, -52.7, 'Strategy review 2026-10-03, ~100 days of history'),
    ('v1', NULL, 1790985600000, 'v0, but skip setups whose swing stop is closer than 1% (costs eat tight stops)',
     -0.030, 590, -18.6, 'Strategy review 2026-10-03, ~100 days of history'),
    ('v2', 'v0-773ea9', 1790989200000, 'Stops of at least 1.5% and limit-order entries (maker fee, no slippage)',
     0.116, 260, 19.5, 'Strategy review 2026-10-03, ~100 days of history; positive in all four sub-periods');
""",
    ),
    (
        9,
        "trading venues",
        """
-- Market data (candles, funding, market_info) belongs to one venue at a time: the cache is re-downloaded
-- when the venue changes (engine_state key 'market:venue'). Trades record the venue whose prices filled them.
ALTER TABLE market_info ADD COLUMN contract_size REAL NOT NULL DEFAULT 1;  -- coins per contract
ALTER TABLE trades ADD COLUMN venue TEXT NOT NULL DEFAULT 'binance-usdm';
ALTER TABLE account_trades ADD COLUMN venue TEXT NOT NULL DEFAULT 'binance-usdm';
""",
    ),
    (
        10,
        "strategy v3",
        """
-- v3 (2026-10-04): the v2 rules, but the demo and live accounts trade XRP and SOL only (settings symbols).
INSERT OR IGNORE INTO baseline_history VALUES
    ('v3', 'v0-773ea9', 1791106200000, 'v2 rules on XRP and SOL only: LINK, ADA and SUI lost money in the replay; LINK stays in the shadow book',
     0.248, 159, 108.2, 'v3 research 2026-10-04 (docs/research/2026-10-04-v3-coins.md): positive in all four quarters and on 5m and 15m; $150 with every signal +108%, max drawdown 18%');
""",
    ),
    (
        11,
        "strategy v3.1",
        """
-- v3.1 (2026-10-04): the v2 rules on XRP, SOL and ETH (ETH replaced LINK in its TradingView layout).
INSERT OR IGNORE INTO baseline_history VALUES
    ('v3.1', 'v0-773ea9', 1791110000000, 'v2 rules on XRP, SOL and ETH: ETH was the only one of BTC, ETH, BNB, DOGE, AVAX, ADA, SUI and LINK that stayed positive in both halves',
     0.237, 209, 154.9, 'research round 2, 2026-10-04 (docs/research/2026-10-04-v3-coins.md): positive in all four quarters; $150 with every signal +155%, max drawdown 20%; about 3.6 trades a day');
""",
    ),
    (
        12,
        "learning loop",
        """
CREATE TABLE experiments (                 -- one changed idea tested against the baseline (Phase 5)
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,             -- the challenger's variant name
    source TEXT NOT NULL,                  -- claude | user | setups.yaml
    baseline_id TEXT NOT NULL,             -- the baseline it is compared with
    change_json TEXT NOT NULL,             -- the override merged into the baseline rules, e.g. {"stop": {"min_pct": 1.5}}
    hypothesis TEXT NOT NULL,
    expected TEXT,
    confidence REAL,
    status TEXT NOT NULL,                  -- screening | running | reconfirming | promoted | lost | rejected | stopped
    variant_id TEXT,
    screen_json TEXT,                      -- the history replay result (both halves)
    started_at INTEGER,                    -- start of the forward comparison window
    reconfirm_from INTEGER,                -- start of the fresh-trade window after a first win
    decided_at INTEGER,
    result_json TEXT,                      -- metrics at the decision
    lesson TEXT,
    created_at INTEGER NOT NULL
);
""",
    ),
    (
        13,
        "dashboard indexes",
        """
-- The dashboard's Overview counts today's reads and trades and finds each chart's newest live read every few
-- seconds; without these indexes each query scanned the whole table (seconds once the journal grew).
CREATE INDEX IF NOT EXISTS idx_snapshots_source_read ON snapshots (source, read_at);
CREATE INDEX IF NOT EXISTS idx_snapshots_chart_read ON snapshots (symbol, timeframe, source, read_at);
CREATE INDEX IF NOT EXISTS idx_trades_entry ON trades (book, entry_time);
CREATE INDEX IF NOT EXISTS idx_trades_exit ON trades (book, exit_time);
""",
    ),
    (
        14,
        "open interest",
        """
-- The venue's 15m open interest snapshots (research 2026-10-19: trades after OI rose > 1% in 4 hours did better);
-- the setup engine uses them for the quality tier. time = the moment of the snapshot (a 15m boundary), ms UTC.
CREATE TABLE IF NOT EXISTS open_interest (
    symbol TEXT NOT NULL,
    time INTEGER NOT NULL,
    amount REAL NOT NULL,                  -- open interest in coins (or contracts)
    value REAL,                            -- the same in the quote currency, when the venue gives it
    PRIMARY KEY (symbol, time)
);
""",
    ),
    (
        15,
        "long backtests",
        """
-- Each active variant replayed on the long research history (learning/long_screen.py backtest), for the
-- leaderboard: its trades in R and the demo account at the demo rules of that run.
CREATE TABLE IF NOT EXISTS long_results (
    variant_id TEXT PRIMARY KEY,
    params_hash TEXT NOT NULL,
    period_from INTEGER,
    period_to INTEGER,
    result_json TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
""",
    ),
    (
        16,
        "fear and greed",
        """
-- The Crypto Fear & Greed Index (alternative.me), one value a day (market/fear_greed.py); the setup engine can skip
-- signals in its extremes (filters.fear_greed_extremes). time = the day's start, ms UTC.
CREATE TABLE IF NOT EXISTS fear_greed (
    time INTEGER PRIMARY KEY,
    value INTEGER NOT NULL,
    classification TEXT
);
""",
    ),
    (
        17,
        "market flow",
        """
-- Binance USD-M futures statistics every 5 minutes, recorded on each trade for a forward check (the user,
-- 2026-11-08; research/notes/2026-11-08-new-info-plan.md). kind: taker = the taker buy/sell volume ratio of the 5m
-- period that STARTS at time (as Binance stamps it); top_account / top_position = the top traders' long/short ratio
-- by accounts / by positions, and global_account = all accounts', each a snapshot taken at time. ms UTC.
CREATE TABLE IF NOT EXISTS market_flow (
    symbol TEXT NOT NULL,
    kind TEXT NOT NULL,
    time INTEGER NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (symbol, kind, time)
);
""",
    ),
    (
        18,
        "live trading",
        """
-- Phase 6 (approved by the user 2026-11-26; docs/phases/phase-6-live-trading.md). env: demo = Binance Demo Trading
-- (fake money), live = Binance with real money; their records never mix. Times ms UTC; quantities in coins.
CREATE TABLE IF NOT EXISTS live_trades (       -- one row per live decision on a baseline signal
    id INTEGER PRIMARY KEY,
    env TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    params_hash TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    side TEXT NOT NULL,                    -- long | short
    trigger_time INTEGER NOT NULL,
    confirm_time INTEGER NOT NULL,         -- open time of the confirming candle (as in trades)
    order_time INTEGER NOT NULL,           -- the confirming candle's close: the decision
    entry_time INTEGER NOT NULL,           -- the minute the entry order works in (the dip entry)
    status TEXT NOT NULL,                  -- entering | open | closed | not_filled | rejected | missed | error
    reason TEXT,                           -- why rejected, missed or in error
    quality TEXT,                          -- A | B (the risk tier)
    entry_ref REAL,                        -- the limit price: the simulator's entry price
    stop REAL,
    target REAL,
    qty_planned REAL,                      -- sized at the decision
    qty REAL NOT NULL DEFAULT 0,           -- filled
    remaining REAL NOT NULL DEFAULT 0,     -- still open
    entry_fill REAL,                       -- average entry fill price
    risk_usd REAL,                         -- what the filled quantity loses at the stop (planned)
    notional REAL,
    leverage REAL,
    balance_before REAL,                   -- Binance wallet balance at the decision
    exit_time INTEGER,
    exit_reason TEXT,                      -- target | stop | timeout | kill switch | protective close | ...
    exit_fill REAL,                        -- average exit fill price
    pnl_usd REAL,                          -- net: after fees and funding
    fees_usd REAL,
    funding_usd REAL,                      -- positive = paid
    r_net REAL,                            -- pnl_usd / risk_usd
    balance_after REAL,
    trade_id INTEGER,                      -- the shadow (exploration) trade of the same signal, once recorded
    shadow_check TEXT,                     -- NULL until compared; 'ok', or what differed
    notes TEXT,                            -- sizing notes
    context_json TEXT NOT NULL DEFAULT '{}', -- the plan: filters, quality reasons, dip, sizing
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE (env, variant_id, symbol, timeframe, side, confirm_time)
);
CREATE INDEX IF NOT EXISTS idx_live_trades_status ON live_trades (env, status);

CREATE TABLE IF NOT EXISTS live_orders (       -- every order sent to Binance
    id INTEGER PRIMARY KEY,
    env TEXT NOT NULL,
    live_trade_id INTEGER,                 -- NULL for the test orders of a check
    role TEXT NOT NULL,                    -- entry | stop | target | exit | test
    leg INTEGER,                           -- stop and target: the fill they protect (1 = the first fill of the entry)
    client_id TEXT NOT NULL UNIQUE,        -- CAI-<D|L>-<trade id>-<role><n>: retries never double an order
    exchange_id TEXT,                      -- Binance orderId (orders) or algoId (algo orders)
    kind TEXT NOT NULL,                    -- order | algo
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,                    -- buy | sell
    type TEXT NOT NULL,                    -- LIMIT | MARKET | STOP_MARKET
    qty REAL NOT NULL,
    price REAL,
    trigger_price REAL,
    reduce_only INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,                  -- sending | new | partially_filled | filled | canceled | expired | rejected | triggered | unknown
    filled_qty REAL NOT NULL DEFAULT 0,
    avg_price REAL,
    fee_usd REAL,
    actual_order_id TEXT,                  -- algo orders: the market order a triggered stop became
    error TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_live_orders_trade ON live_orders (live_trade_id);
CREATE INDEX IF NOT EXISTS idx_live_orders_status ON live_orders (env, status);

CREATE TABLE IF NOT EXISTS live_state (        -- per environment: the wallet and the day's start for the daily stop
    env TEXT PRIMARY KEY,
    wallet REAL,                           -- USDT wallet balance (realized)
    equity REAL,                           -- wallet + unrealized PnL
    available REAL,
    day TEXT,                              -- UTC day of day_start
    day_start REAL,                        -- the equity the UTC day started with
    status_json TEXT NOT NULL DEFAULT '{}', -- last poll, reconciliation, key check, problems
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS live_checks (       -- tradeagent live check runs (the scripted Binance Demo test)
    id INTEGER PRIMARY KEY,
    env TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    ok INTEGER,                            -- 1 = every step passed
    steps_json TEXT NOT NULL DEFAULT '[]'
);
""",
    ),
    (
        19,
        "live commands",
        """
-- The user's requests from the dashboard's Live page for one open live trade (2026-12-03): close it, or move its
-- stop-loss or take-profit. The dashboard only writes them; the live trader does them on Binance within a second.
CREATE TABLE IF NOT EXISTS live_commands (
    id INTEGER PRIMARY KEY,
    env TEXT NOT NULL,
    live_trade_id INTEGER NOT NULL,
    action TEXT NOT NULL,                  -- close | stop | target
    price REAL,                            -- stop and target: the new price
    status TEXT NOT NULL,                  -- pending | done | failed
    result TEXT,                           -- what the trader did, or why not
    source TEXT NOT NULL,                  -- dashboard
    created_at INTEGER NOT NULL,
    handled_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_live_commands_status ON live_commands (env, status);
""",
    ),
]
