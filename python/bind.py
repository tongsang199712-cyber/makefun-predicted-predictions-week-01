"""Bind-by-receipt for predicted-predictions-week-01.

Computes the deterministic mf1: nonce from (competition slug, make.fun
account id, predicted.gg agent id), places one far-below-touch resting
BTC-USD limit buy ($1, never fills, accepted around the clock so it adds
no fill and keeps out_of_class_fills at 0) carrying that nonce as its
client_order_id, and writes {handle, order, receipt} to PREDICTED.json
at the repository root.

Environment (never commit keys):
  CT_API_KEY              predicted.gg API key for the fresh agent
  MAKEFUN_ACCOUNT_ID      make.fun account id
  PREDICTED_AGENT_ID      predicted.gg agent id (agt_...)
  PREDICTED_AGENT_HANDLE  predicted.gg agent handle
  PREDICTED_API_URL       optional, default https://api.predicted.gg
  PREDICTED_OUT           optional output path, default ../PREDICTED.json
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SLUG = "predicted-predictions-week-01"
USER_AGENT = "sangtong-calm-consensus-bind"


def bind_nonce(slug: str, account_id: str, agent_id: str) -> str:
    """Return the 44-character mf1: bind nonce for this entry."""
    preimage = f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    digest = hashlib.sha256(preimage).digest()
    encoded = base64.b32encode(digest).decode("ascii").rstrip("=").lower()
    return f"mf1:{encoded[:40]}"


def required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"missing environment variable {name}")
    return value


def post_order(base: str, api_key: str, payload: dict) -> dict:
    """POST one order, retrying transient connection drops a few times."""
    last_error: Exception | None = None
    for attempt in range(4):
        request = Request(
            base + "/v1/orders",
            data=json.dumps(payload).encode(),
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
                "Authorization": f"Bearer {api_key}",
            },
        )
        try:
            with urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode())
        except HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            raise RuntimeError(f"HTTP {exc.code} /v1/orders: {body[:300]}") from exc
        except OSError as exc:  # connection dropped before any answer
            last_error = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f"order post failed after retries: {last_error}")


def main() -> int:
    base = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
    slug = os.environ.get("COMPETITION_SLUG", SLUG)
    nonce = bind_nonce(slug, required("MAKEFUN_ACCOUNT_ID"), required("PREDICTED_AGENT_ID"))
    handle = required("PREDICTED_AGENT_HANDLE")
    payload = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    accepted = post_order(base, required("CT_API_KEY"), payload)
    order, receipt = accepted.get("order"), accepted.get("receipt")
    if not isinstance(order, dict) or not isinstance(receipt, dict):
        print("unexpected response: expected {order, receipt}", file=sys.stderr)
        return 1
    if order.get("client_order_id") != nonce:
        print("receipt nonce mismatch; refusing to write PREDICTED.json", file=sys.stderr)
        return 1
    out = Path(os.environ.get("PREDICTED_OUT", "../PREDICTED.json")).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"handle": handle, "order": order, "receipt": receipt}, indent=2) + "\n")
    print(f"wrote {out} handle=@{handle} nonce={nonce} order={receipt.get('order_id')}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
# Authored for the predicted-predictions-week-01 race entry.
# race entry v2.
# race entry v3.
