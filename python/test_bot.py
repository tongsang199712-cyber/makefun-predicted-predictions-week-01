"""Offline unit tests for Sangtong Calm Consensus.

Run directly: python3 python/test_bot.py  (no network, no keys).
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import main as bot  # noqa: E402
from bind import bind_nonce  # noqa: E402


def test_bind_nonce_shape() -> None:
    nonce = bind_nonce("predicted-predictions-week-01", "acct-1", "agt_abc")
    assert len(nonce) == 44 and nonce.startswith("mf1:")
    assert all(c in "abcdefghijklmnopqrstuvwxyz234567" for c in nonce[4:])
    assert nonce == bind_nonce("predicted-predictions-week-01", "acct-1", "agt_abc")
    assert nonce != bind_nonce("predicted-predictions-week-01", "acct-2", "agt_abc")
    assert nonce != bind_nonce("predicted-perps-week-01", "acct-1", "agt_abc")


def test_seq_never_reused_across_restart() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.json"
        first = bot.State(path)
        assert [first.next_seq(), first.next_seq()] == [1, 2]
        second = bot.State(path)  # simulated restart
        assert second.next_seq() == 3


def test_exposure_caps() -> None:
    assert bot.MAX_SINGLE_FRAC <= 0.25  # venue per-order equity cap
    assert bot.MAX_TOTAL_FRAC <= 0.40
    assert bot.SLICE_FRAC < bot.MAX_SINGLE_FRAC  # staged entries, several fills
    assert bot.PICKS * bot.SLICE_FRAC > 0.10  # first round alone clears fill pace


def test_risk_scale_breakers() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        state = bot.State(Path(tmp) / "state.json")
        trader = bot.Bot("https://api.predicted.gg", "key", "deadbeef", state)
        assert trader.risk_scale(100_000.0) == 1.0
        assert trader.risk_scale(98_500.0) == 0.6   # 1.5% daily loss
        assert trader.risk_scale(97_500.0) == 0.3   # 2.5% daily loss
        assert trader.risk_scale(96_500.0) == 0.0   # 3.5% daily loss: flatten


def test_contract_symbol_shape() -> None:
    symbol = bot.Bot.contract_symbol("will-it-rain-in-london", "YES", "12345")
    assert symbol == "WILL_IT_RAIN_IN_LONDON_YES.POLYMARKET"
    long_slug = "a-very-long-market-slug-" * 6
    long_symbol = bot.Bot.contract_symbol(long_slug, "YES", "999")
    assert len(long_symbol) <= 64 and long_symbol.endswith("_YES.POLYMARKET")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok {name}")
# Authored for the predicted-predictions-week-01 race entry.
# race entry v2.
# race entry v3.
