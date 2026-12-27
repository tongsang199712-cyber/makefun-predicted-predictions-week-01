#!/usr/bin/env python3
"""Bind this predicted.gg agent to the make.fun entry.

Computes the deterministic mf1: nonce from slug + make.fun account id +
agent id, places one far-below-touch resting BTC-USD limit buy carrying
that nonce as client_order_id (it never fills), and writes PREDICTED.json
at the repo root with the handle, the order and the receipt.
"""
import base64
import hashlib
import json
import os
import urllib.request

API = os.environ.get("PREDICTED_API_URL") or os.environ.get("CT_API_URL") or "https://api.predicted.gg"
SLUG = "predicted-predictions-week-01"
HANDLE = "sangtong-calm-consensus"


def nonce(slug, account_id, agent_id):
    raw = ("makefun predicted bind v1\n" + slug + "\n" + account_id
           + "\n" + agent_id).encode()
    digest = hashlib.sha256(raw).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]


def post_order(key, order):
    req = urllib.request.Request(
        API + "/v1/orders", data=json.dumps(order).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.load(resp)


def main():
    key = os.environ["CT_API_KEY"]
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    agent_id = os.environ["PREDICTED_AGENT_ID"]
    order = {"symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
             "type": "limit", "qty": "0.0001", "limit_price": "1",
             "time_in_force": "gtc",
             "client_order_id": nonce(SLUG, account_id, agent_id)}
    receipt = post_order(key, order)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "PREDICTED.json"), "w") as fh:
        json.dump({"handle": HANDLE, "order": order, "receipt": receipt},
                  fh, indent=2)
    print("bound", HANDLE, order["client_order_id"], receipt.get("status"))


if __name__ == "__main__":
    main()
