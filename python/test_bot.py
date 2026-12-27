#!/usr/bin/env python3
"""Offline tests: stub the network, check picking and order tagging."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("CT_API_KEY", "test-key")
import bind
import main as bot


def check_nonce():
    n = bind.nonce("predicted-predictions-week-01", "acct", "agt_x")
    assert n.startswith("mf1:") and len(n) == 44, n
    assert all(c in "abcdefghijklmnopqrstuvwxyz234567" for c in n[4:]), n
    assert n == bind.nonce("predicted-predictions-week-01", "acct", "agt_x")


def fake_gamma(now):
    end = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now + 20 * 86400))
    soon = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now + 2 * 86400))
    return [
        {"question": "Will alpha happen?", "outcomePrices": '["0.7","0.3"]',
         "outcomes": '["Yes","No"]', "volume24hr": 9000, "endDate": end},
        {"question": "Will beta happen?", "outcomePrices": '["0.2","0.8"]',
         "outcomes": '["Yes","No"]', "volume24hr": 8000, "endDate": end},
        {"question": "Coin flip?", "outcomePrices": '["0.5","0.5"]',
         "outcomes": '["Yes","No"]', "volume24hr": 99000, "endDate": end},
        {"question": "Ends too soon?", "outcomePrices": '["0.75","0.25"]',
         "outcomes": '["Yes","No"]', "volume24hr": 99000, "endDate": soon},
    ]


def check_candidates():
    now = time.time()
    bot.http_json = lambda url, payload=None, auth=False: fake_gamma(now)
    cands = bot.favorite_candidates(now)
    assert [c["side"] for c in cands] == ["yes", "no"], cands
    assert cands[0]["price"] == 0.7 and cands[1]["price"] == 0.8


def check_order_tagging(tmp="/tmp/calm-consensus-test-state.json"):
    sent = []
    bot.STATE_PATH = tmp
    bot.http_json = lambda url, payload=None, auth=False: (
        sent.append(payload) or {"status": "filled", "avg_fill_price": "0.7"})
    state = {"seq": 0, "picks": {}, "picked_on": ""}
    bot.place(state, "ALPHA_YES.POLYMARKET", "buy", notional=1200)
    assert sent[0]["client_order_id"].startswith("mf1."), sent
    assert sent[0]["asset_class"] == "prediction" and sent[0]["notional"] == "1200.00"
    assert json.load(open(tmp))["seq"] == 1


if __name__ == "__main__":
    check_nonce()
    check_candidates()
    check_order_tagging()
    print("all offline tests passed")
