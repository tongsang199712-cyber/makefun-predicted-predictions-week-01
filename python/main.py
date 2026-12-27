#!/usr/bin/env python3
"""Sangtong Calm Consensus: favorite-side prediction basket on predicted.gg.

Once a day the bot scans Polymarket's public market list for liquid binary
markets that end at least eight days out, takes the favorite side of each
(priced 0.55-0.85, so the market itself says the outcome is more likely
than not but the contract is not yet a near-certainty), matches them to
predicted.gg instruments by question text, and holds the seven most
traded at roughly 1.2% of equity each. Total exposure stays near 8.4% of
equity: with a gamma=10 variance penalty, small steady carry beats a
leveraged coin flip. Positions are trimmed when the favorite runs past
0.92 (little upside left) and cut when it breaks below 0.35 (the thesis
is gone). Every order is tagged mf1.<commit8>.<n>.
"""
import json
import os
import re
import time
import urllib.request

API = os.environ.get("PREDICTED_API_URL") or os.environ.get("CT_API_URL") or "https://api.predicted.gg"
GAMMA = "https://gamma-api.polymarket.com/markets"
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "dev00000")
STATE_PATH = os.path.expanduser(
    os.environ.get("BOT_STATE", "~/.local/state/sangtong-calm-consensus/state.json"))
PICKS = 7
PER_PICK = 0.012          # fraction of equity per contract
MIN_PRICE, MAX_PRICE = 0.55, 0.85
TAKE_PROFIT, STOP = 0.92, 0.35
MIN_DAYS_LEFT = 8
LOOP_S = 60
REBALANCE_S = 3600


def http_json(url, payload=None, auth=False, attempts=8):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "calm-consensus/1.0",
               "Connection": "close"}
    if auth:
        headers["Authorization"] = "Bearer " + KEY
    last = None
    for attempt in range(attempts):
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return json.load(resp)
        except Exception as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise last


def load_state():
    try:
        with open(STATE_PATH) as fh:
            return json.load(fh)
    except Exception:
        return {"seq": 0, "picks": {}, "picked_on": ""}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE_PATH)


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def favorite_candidates(now):
    """Liquid Polymarket markets whose favorite side sits in our band."""
    url = (GAMMA + "?closed=false&active=true&limit=200"
           "&order=volume24hr&ascending=false")
    out = []
    for m in http_json(url):
        try:
            prices = [float(p) for p in json.loads(m["outcomePrices"])]
            outcomes = json.loads(m["outcomes"])
            volume = float(m.get("volume24hr") or 0)
            end = time.mktime(time.strptime(m["endDate"][:19], "%Y-%m-%dT%H:%M:%S"))
        except Exception:
            continue
        if len(prices) != 2 or end - now < MIN_DAYS_LEFT * 86400:
            continue
        side = 0 if prices[0] >= prices[1] else 1
        price = prices[side]
        if not (MIN_PRICE <= price <= MAX_PRICE):
            continue
        label = str(outcomes[side]).strip().lower()
        if label not in ("yes", "no"):
            continue
        out.append({"question": m.get("question", ""), "side": label,
                    "price": price, "volume": volume})
    out.sort(key=lambda c: -c["volume"])
    return out


def instrument_index():
    """Map (normalized question, side) -> predicted.gg symbol."""
    index, cursor = {}, None
    for _ in range(200):
        url = API + "/v1/instruments?asset_class=prediction&resolution_status=open&limit=10"
        if cursor:
            url += "&cursor=" + cursor
        page = http_json(url, auth=True, attempts=25)
        for it in page.get("items", []):
            if it.get("tradable") and not it.get("close_only"):
                index[(norm(it.get("name")), it.get("outcome_side"))] = it["symbol"]
        cursor = page.get("next_cursor")
        if not page.get("has_more") or not cursor:
            break
    return index


def pick_contracts(now):
    index = instrument_index()
    picks = {}
    for cand in favorite_candidates(now):
        symbol = index.get((norm(cand["question"]), cand["side"]))
        if symbol and symbol not in picks:
            picks[symbol] = cand["price"]
        if len(picks) >= PICKS:
            break
    return picks


def account():
    return http_json(API + "/v1/account", auth=True)


def positions():
    page = http_json(API + "/v1/positions", auth=True)
    return {p["symbol"]: p for p in page.get("items", [])
            if p.get("asset_class") == "prediction" and float(p.get("qty") or 0) != 0}


def place(state, symbol, side, notional=None, qty=None):
    state["seq"] += 1
    order = {"symbol": symbol, "asset_class": "prediction", "side": side,
             "type": "market", "time_in_force": "gtc",
             "client_order_id": "mf1.%s.%d" % (COMMIT8, state["seq"])}
    if notional is not None:
        order["notional"] = "%.2f" % notional
    if qty is not None:
        order["qty"] = "%.2f" % qty
    result = http_json(API + "/v1/orders", order, auth=True)
    print("order", order["client_order_id"], side, symbol,
          "notional", order.get("notional"), "qty", order.get("qty"),
          "->", result.get("status"), result.get("avg_fill_price"), flush=True)
    save_state(state)
    return result


def live_prices(symbols):
    """Current favorite-side price per held symbol, via a fresh gamma scan."""
    index = instrument_index()
    by_symbol = {v: k for k, v in index.items()}
    prices = {}
    url = (GAMMA + "?closed=false&active=true&limit=500"
           "&order=volume24hr&ascending=false")
    for m in http_json(url):
        try:
            prices_list = [float(p) for p in json.loads(m["outcomePrices"])]
            outcomes = [str(o).strip().lower() for o in json.loads(m["outcomes"])]
        except Exception:
            continue
        for side in ("yes", "no"):
            symbol = index.get((norm(m.get("question", "")), side))
            if symbol in symbols and side in outcomes:
                prices[symbol] = prices_list[outcomes.index(side)]
    return prices


def rebalance(state, now):
    today = time.strftime("%Y-%m-%d", time.gmtime(now))
    if state.get("picked_on") != today or not state.get("picks"):
        fresh = pick_contracts(now)
        if fresh:
            state["picks"] = fresh
            state["picked_on"] = today
            print("picks", today, list(fresh), flush=True)
    equity = float(account()["equity"])
    held = positions()
    prices = live_prices(set(held) | set(state["picks"]))
    target = equity * PER_PICK
    # Exits first: bank near-certainties, cut broken favorites.
    for symbol, pos in held.items():
        price = prices.get(symbol)
        qty = float(pos["qty"])
        if price is not None and (price >= TAKE_PROFIT or price <= STOP):
            place(state, symbol, "sell", qty=qty)
            state["picks"].pop(symbol, None)
    held = positions()
    # Top each pick up toward its target notional; small orders only.
    for symbol in list(state["picks"]):
        current = float(held.get(symbol, {}).get("market_value") or 0)
        gap = target - current
        if gap > 150:
            place(state, symbol, "buy", notional=min(gap, equity * 0.05))
    save_state(state)
    print("equity %.2f target %.2f held %d picks %d" % (
        equity, target, len(held), len(state["picks"])), flush=True)


def main():
    if not KEY:
        raise SystemExit("CT_API_KEY is not set")
    state = load_state()
    print("calm-consensus start commit", COMMIT8, "seq", state["seq"], flush=True)
    last = 0.0
    while True:
        now = time.time()
        if now - last >= REBALANCE_S or last == 0.0:
            try:
                rebalance(state, now)
                last = now
            except Exception as exc:
                print("rebalance error", repr(exc), flush=True)
                last = now - REBALANCE_S + 120
        time.sleep(LOOP_S)


if __name__ == "__main__":
    main()
