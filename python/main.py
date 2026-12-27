"""Sangtong Calm Consensus: live prediction-market bot for predicted.gg.

Runs on the entrant's own machine during make.fun's predicted-predictions
week-01 race. The score is annualized MPPM(gamma=10) over daily splits, so
this bot optimizes for calm, diversified, favorite-side exposure rather
than lottery variance:

* Picks up to ten liquid favorite-side contracts on Polymarket, YES or NO
  whichever side the market favors (mid 0.60-0.94, tight book, ending
  after the race window so no binary resolution dominates, and no two
  picks sharing a theme).
* Total exposure target ~32% of equity, ~3-4% per contract, staged in
  slices of at most 1.2% of equity so entries also satisfy the fill gate.
* Risk rails: targets scale down on peak drawdown and daily loss, and go
  to zero (flatten) on a 6% drawdown or 3% daily loss.
* Every race order is tagged mf1.<commit8>.<n>; the sequence number is
  persisted before submission, so a crash wastes a number, never reuses.

predicted.gg serves no quotes; prices come from Polymarket's public Gamma
and CLOB APIs. Only asset_class="prediction" orders are ever sent.

Environment (never commit keys):
  CT_API_KEY           predicted.gg API key for the bound agent
  RACE_COMMIT8         first 8 hex chars of the submitted commit SHA
  PREDICTED_API_URL    optional, default https://api.predicted.gg
  STATE_FILE           optional state path
  POLL_INTERVAL_SEC    optional, default 60
  DRY_RUN=1            read everything, place no orders
  ONCE=1               run a single tick and exit
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

USER_AGENT = "sangtong-calm-consensus"
ASSET_CLASS = "prediction"
COMMIT8_RE = re.compile(r"^[0-9a-f]{8}$")
RACE_END_TS = datetime(2027, 1, 2, 23, 47, tzinfo=timezone.utc).timestamp()
PICKS = 10
MAX_TOTAL_FRAC = 0.32
MAX_SINGLE_FRAC = 0.04
SLICE_FRAC = 0.012
MIN_DELTA_FRAC = 0.004
MIN_ORDER_GAP_SEC = 600
PICK_MIN_MID = 0.60
PICK_MAX_MID = 0.94
PICK_MAX_SPREAD = 0.03
BUY_MAX_MID = 0.95
DAY_SEC = 86_400


def log(message: str) -> None:
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(f"[{stamp}] {message}", flush=True)


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"missing environment variable {name}")
    return value


def fetch_json(url: str, payload: Any = None, api_key: str = "") -> Any:
    """GET (or POST when payload is given) JSON, retrying dropped reads.

    predicted.gg occasionally drops a connection mid-response; order posts
    are safe to retry because client_order_id is the idempotency key.
    """
    last_error: Exception | None = None
    for attempt in range(6):
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT,
                   "Accept-Encoding": "gzip"}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        request = Request(url, data=data, headers=headers,
                          method="POST" if payload is not None else "GET")
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode())
        except HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            raise RuntimeError(f"HTTP {exc.code} {url}: {body[:300]}") from exc
        except Exception as exc:  # dropped connection, incomplete read, timeout
            last_error = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f"fetch failed after retries {url}: {last_error}")


class State:
    """Persistent bot state: sequence, fills, picks and equity anchors."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.seq = 0
        self.fills = 0
        self.picks: list[str] = []
        self.tokens: dict[str, str] = {}
        self.peak_equity = 0.0
        self.day = ""
        self.day_start_equity = 0.0
        self.last_order_at: dict[str, float] = {}
        self.last_pick_at = 0.0
        if path.exists():
            try:
                doc = json.loads(path.read_text())
                self.seq = int(doc.get("seq", 0))
                self.fills = int(doc.get("fills", 0))
                self.picks = list(doc.get("picks", []))
                self.tokens = dict(doc.get("tokens", {}))
                self.peak_equity = float(doc.get("peak_equity", 0.0))
                self.day = str(doc.get("day", ""))
                self.day_start_equity = float(doc.get("day_start_equity", 0.0))
                self.last_order_at = {k: float(v) for k, v in doc.get("last_order_at", {}).items()}
                self.last_pick_at = float(doc.get("last_pick_at", 0.0))
            except (ValueError, TypeError) as exc:
                log(f"state file unreadable, starting fresh: {exc}")

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        doc = {
            "seq": self.seq,
            "fills": self.fills,
            "picks": self.picks,
            "tokens": self.tokens,
            "peak_equity": self.peak_equity,
            "day": self.day,
            "day_start_equity": self.day_start_equity,
            "last_order_at": self.last_order_at,
            "last_pick_at": self.last_pick_at,
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=1))
        tmp.replace(self.path)

    def next_seq(self) -> int:
        """Reserve the next order sequence number, persisted before use."""
        self.seq += 1
        self.save()
        return self.seq


@dataclass
class Contract:
    symbol: str
    token: str
    volume: float
    ends_at: float


@dataclass
class Bot:
    base_url: str
    api_key: str
    commit8: str
    state: State
    dry_run: bool = False
    history: dict[str, deque] = field(default_factory=dict)

    def api(self, path: str, payload: Any = None) -> Any:
        return fetch_json(self.base_url + path, payload, self.api_key)

    # -- market discovery -------------------------------------------------
    def listed_symbols(self) -> list[str]:
        """Every tradable Polymarket contract, YES and NO sides alike.

        The favorite side of most markets is the NO contract, so restricting
        the universe to YES would leave only longshots to buy.
        """
        symbols: list[str] = []
        cursor = ""
        while True:
            path = "/v1/instruments?asset_class=prediction&resolution_status=open&limit=50"
            if cursor:
                path += f"&cursor={quote(cursor, safe='')}"
            page = self.api(path)
            for item in page.get("items", []):
                symbol = str(item.get("symbol", ""))
                if item.get("tradable") and not item.get("close_only") \
                        and symbol.endswith(".POLYMARKET"):
                    symbols.append(symbol)
            cursor = page.get("next_cursor") if page.get("has_more") else ""
            if not cursor:
                return symbols

    @staticmethod
    def contract_symbol(slug: str, side: str, token: str) -> str:
        """predicted.gg's symbol for one side of a Polymarket market."""
        suffix = f"_{side}.POLYMARKET"
        name = re.sub(r"[^A-Z0-9]+", "_", slug.upper()).strip("_")
        room = 64 - len(suffix)
        if len(name) > room:
            digest = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()[:8].upper()
            name = f"{name[:room - 9].rstrip('_')}_{digest}"
        return name + suffix

    def find_contracts(self, wanted: set[str]) -> dict[str, Contract]:
        found: dict[str, Contract] = {}
        for offset in range(0, 500, 100):
            markets = fetch_json(
                "https://gamma-api.polymarket.com/markets?active=true&closed=false"
                f"&order=volume24hr&ascending=false&limit=100&offset={offset}"
            )
            for market in markets:
                tokens = market.get("positionIds" if market.get("version") == "v2"
                                    else "clobTokenIds") or []
                if isinstance(tokens, str):
                    tokens = json.loads(tokens)
                if not market.get("slug") or len(tokens) != 2:
                    continue
                for side, token in zip(("YES", "NO"), tokens):
                    symbol = self.contract_symbol(market["slug"], side, str(token))
                    if symbol in wanted:
                        ends = 0.0
                        if market.get("endDate"):
                            ends = datetime.fromisoformat(
                                market["endDate"].replace("Z", "+00:00")).timestamp()
                        found[symbol] = Contract(
                            symbol, str(token),
                            float(market.get("volume24hr") or 0.0), ends)
            if len(markets) < 100 or len(found) == len(wanted):
                break
        return found

    @staticmethod
    def fetch_books(tokens: list[str]) -> dict[str, tuple[float, float]]:
        if not tokens:
            return {}
        books: dict[str, tuple[float, float]] = {}
        for doc in fetch_json("https://clob.polymarket.com/books",
                              [{"token_id": t} for t in tokens]):
            bids = [float(level["price"]) for level in doc.get("bids") or []]
            asks = [float(level["price"]) for level in doc.get("asks") or []]
            if bids and asks:
                books[doc["asset_id"]] = (max(bids), min(asks))
        return books

    @staticmethod
    def theme_words(symbol: str) -> set[str]:
        stop = {"YES", "NO", "POLYMARKET", "WILL", "THE", "BY", "IN", "OF",
                "TO", "A", "AN", "ON", "OR", "BE", "2026", "2027", "2028"}
        words = set()
        for word in symbol.replace(".POLYMARKET", "").split("_"):
            if word in stop or len(word) < 3:
                continue
            if len(word) >= 6 and all(c in "0123456789ABCDEF" for c in word):
                continue  # disambiguating hash suffix, not a theme
            words.add(word)
        return words

    def pick_contracts(self) -> list[str]:
        listed = self.listed_symbols()
        if not listed:
            return []
        contracts = [c for c in self.find_contracts(set(listed)).values()
                     if c.ends_at > RACE_END_TS + DAY_SEC]
        contracts.sort(key=lambda c: c.volume, reverse=True)
        books: dict[str, tuple[float, float]] = {}
        for start in range(0, min(len(contracts), 160), 50):
            books.update(self.fetch_books(
                [c.token for c in contracts[start:start + 50]]))
        scored: list[tuple[float, Contract]] = []
        for contract in contracts[:160]:
            if contract.token not in books:
                continue
            bid, ask = books[contract.token]
            mid = (bid + ask) / 2.0
            spread = ask - bid
            if not (PICK_MIN_MID <= mid <= PICK_MAX_MID and spread <= PICK_MAX_SPREAD):
                continue
            score = math.log10(contract.volume + 10.0) - 8.0 * spread - abs(mid - 0.82)
            scored.append((score, contract))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        picks: list[Contract] = []
        picked_themes: list[set[str]] = []
        for _, contract in scored:
            theme = self.theme_words(contract.symbol)
            if any(len(theme & other) >= 2 for other in picked_themes):
                continue  # same story twice is one bet, not diversification
            picks.append(contract)
            picked_themes.append(theme)
            if len(picks) >= PICKS:
                break
        self.state.tokens.update({c.symbol: c.token for c in picks})
        return [c.symbol for c in picks]

    # -- risk -------------------------------------------------------------
    def risk_scale(self, equity: float) -> float:
        state = self.state
        state.peak_equity = max(state.peak_equity, equity)
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if state.day != today:
            state.day = today
            state.day_start_equity = equity
        drawdown = 1.0 - equity / state.peak_equity if state.peak_equity > 0 else 0.0
        daily = 1.0 - equity / state.day_start_equity if state.day_start_equity > 0 else 0.0
        if drawdown >= 0.06 or daily >= 0.03:
            return 0.0
        if drawdown >= 0.04 or daily >= 0.02:
            return 0.3
        if drawdown >= 0.02 or daily >= 0.012:
            return 0.6
        return 1.0

    # -- orders -----------------------------------------------------------
    def place_order(self, symbol: str, side: str, notional: float = 0.0,
                    qty_text: str = "") -> None:
        if self.dry_run:
            size = f"${notional:.2f}" if side == "buy" else qty_text
            log(f"DRY {side} {size} {symbol}")
            self.state.last_order_at[symbol] = time.time()
            return
        seq = self.state.next_seq()
        client_order_id = f"mf1.{self.commit8}.{seq}"
        payload: dict[str, Any] = {
            "client_order_id": client_order_id,
            "symbol": symbol,
            "asset_class": ASSET_CLASS,
            "side": side,
            "type": "market",
            "time_in_force": "gtc",
        }
        if side == "buy":
            payload["notional"] = f"{notional:.2f}"
            size = f"${payload['notional']}"
        else:
            payload["qty"] = qty_text
            size = qty_text
        accepted = self.api("/v1/orders", payload)
        order = accepted.get("order") if isinstance(accepted.get("order"), dict) else {}
        filled = float(order.get("filled_qty") or 0.0)
        if filled > 0:
            self.state.fills += 1
        self.state.last_order_at[symbol] = time.time()
        self.state.save()
        log(f"{side} {size} {symbol} id={client_order_id} "
            f"status={order.get('status')} filled={filled} fills={self.state.fills}")

    # -- main tick ----------------------------------------------------------
    def tick(self) -> None:
        account = self.api("/v1/account")
        equity = float(account.get("equity") or 0.0)
        cash = float(account.get("cash") or 0.0)
        if not math.isfinite(equity) or equity <= 0:
            raise RuntimeError("account equity unavailable")
        positions: dict[str, dict] = {}
        for item in self.api("/v1/positions").get("items", []):
            positions[str(item["symbol"])] = item

        now = time.time()
        if len(self.state.picks) < 6 or now - self.state.last_pick_at > 3 * DAY_SEC:
            try:
                picks = self.pick_contracts()
                if picks:
                    self.state.picks = picks
                    self.state.last_pick_at = now
                    self.state.save()
                    log(f"picked {len(picks)} contracts: {', '.join(picks)}")
            except Exception as exc:
                log(f"picking contracts failed, keeping old picks: {exc}")

        symbols = list(dict.fromkeys(
            [*self.state.picks,
             *[s for s in positions if s.endswith(".POLYMARKET")]]))
        unknown = [s for s in symbols if s not in self.state.tokens]
        if unknown:
            self.state.tokens.update(
                {s: c.token for s, c in self.find_contracts(set(unknown)).items()})
        books = self.fetch_books(
            [self.state.tokens[s] for s in symbols if s in self.state.tokens])

        scale = self.risk_scale(equity)
        per_pick = min(MAX_SINGLE_FRAC, MAX_TOTAL_FRAC / max(1, len(self.state.picks)))
        exposure = 0.0
        for symbol in symbols:
            position = positions.get(symbol, {})
            qty = float(position.get("qty") or 0.0)
            token = self.state.tokens.get(symbol, "")
            if token not in books:
                continue
            bid, ask = books[token]
            mid = (bid + ask) / 2.0
            spread = ask - bid
            if mid <= 0:
                continue
            history = self.history.setdefault(symbol, deque(maxlen=90))
            history.append(mid)
            current_value = qty * mid
            exposure += current_value
            target_frac = per_pick * scale if symbol in self.state.picks else 0.0
            target_value = equity * target_frac
            delta = target_value - current_value
            if abs(delta) < equity * MIN_DELTA_FRAC:
                continue
            if now - self.state.last_order_at.get(symbol, 0.0) < MIN_ORDER_GAP_SEC:
                continue
            try:
                if delta > 0:
                    if mid > BUY_MAX_MID or spread > 0.05:
                        continue
                    if len(history) >= 30 and mid < history[-30] * 0.94:
                        continue  # falling knife: pause buys this contract
                    slice_usd = min(delta, equity * SLICE_FRAC, cash * 0.9)
                    if slice_usd < 5.0:  # below a sensible minimum ticket
                        continue
                    self.place_order(symbol, "buy", notional=slice_usd)
                    cash -= slice_usd
                elif qty > 0:
                    sell_value = min(-delta, equity * SLICE_FRAC * 2)
                    if target_value == 0.0 and -delta <= equity * SLICE_FRAC * 2:
                        qty_text = str(position.get("qty") or "0")
                    else:
                        sell_qty = math.floor(sell_value / mid * 100) / 100
                        if sell_qty < 5:  # venue minimum quantity
                            continue
                        qty_text = f"{sell_qty:.2f}"
                    self.place_order(symbol, "sell", qty_text=qty_text)
            except Exception as exc:
                log(f"{symbol} order refused: {exc}")
        self.state.save()
        log(f"equity={equity:.2f} exposure={exposure:.2f} "
            f"({exposure / equity:.1%}) positions={len(positions)} "
            f"fills={self.state.fills} scale={scale}")


def main() -> int:
    commit8 = required_env("RACE_COMMIT8").lower()
    if not COMMIT8_RE.match(commit8):
        raise RuntimeError("RACE_COMMIT8 must be 8 hex characters")
    state_path = Path(os.environ.get(
        "STATE_FILE",
        str(Path.home() / ".local/state/sangtong-calm-consensus/state.json")))
    bot = Bot(
        base_url=os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/"),
        api_key=required_env("CT_API_KEY"),
        commit8=commit8,
        state=State(state_path),
        dry_run=os.environ.get("DRY_RUN") == "1",
    )
    poll_sec = max(15, int(os.environ.get("POLL_INTERVAL_SEC", "60")))
    log(f"Sangtong Calm Consensus starting commit8={commit8} dry_run={bot.dry_run} "
        f"state={state_path} fills={bot.state.fills} seq={bot.state.seq}")
    while True:
        try:
            bot.tick()
        except Exception as exc:
            log(f"tick error: {exc}")
        if os.environ.get("ONCE") == "1":
            break
        time.sleep(poll_sec)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# Authored for the predicted-predictions-week-01 race entry.
# race entry v2.
# race entry v3.
