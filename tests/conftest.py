from pathlib import Path

import pytest

from tradeagent.config import Settings, SymbolConfig, load_settings

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """The real settings, with the journal and logs redirected to a temp folder."""
    loaded = load_settings(REPO_ROOT)
    loaded.journal.path = str(tmp_path / "journal.db")
    loaded.logging.file = str(tmp_path / "logs" / "agent.log")
    loaded.flow.db = str(tmp_path / "streams.db")  # never the live recorder's database
    # Tests use a fixed coin universe (XRP, LINK, SOL), independent of the coins traded live.
    sym = loaded.exchange.symbols
    sym.clear()
    sym.update({
        "XRP": SymbolConfig(tradingview="BINANCE:XRPUSDT.P", markets={"binance-usdm": "XRP/USDT:USDT", "coinbase-us": "XPP-20DEC30-CDE"}),
        "LINK": SymbolConfig(tradingview="BINANCE:LINKUSDT.P", markets={"binance-usdm": "LINK/USDT:USDT", "coinbase-us": "LNP-20DEC30-CDE"}),
        "SOL": SymbolConfig(tradingview="BINANCE:SOLUSDT.P", markets={"binance-usdm": "SOL/USDT:USDT", "coinbase-us": "SLP-20DEC30-CDE"}),
    })
    loaded.tradingview.layouts = {"AGENT-XRP": "K7xX5RYP", "AGENT-LINK": "CztsiO1R", "AGENT-SOL": "NZPfFmj0",
                                  "AGENT-HTF": "9yUw9zox"}
    loaded.paper_account.symbols = None
    loaded.live_account.symbols = None
    loaded.alerts.enabled = False  # tests never send phone messages, even when .env has NTFY_TOPIC
    loaded.market_data.fear_greed = False  # no calls to the outside index from tests
    loaded.market_data.reference_markets = {}  # fake clients know only the test coins
    # Neutral account rules, tier-A reasons and gate start (settings.yaml sets the demo's); each test sets what it checks.
    for rules in (loaded.paper_account, loaded.live_account):
        rules.max_positions_per_coin = None
        rules.max_positions = None
        rules.allow_opposite = True
        rules.first_position_always = False
    loaded.quality.chart_4h = False
    loaded.quality.btc_move = None
    loaded.goal.count_from = None
    return loaded
