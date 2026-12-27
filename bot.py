#!/usr/bin/env python3
"""Tidewater FX Momentum: a small diversified forex basket for predicted.gg.

Idea: MPPM(gamma=10) punishes variance quadratically, so the desk keeps
gross exposure near 6% of equity, spreads it over the calmest trending
major pairs, and banks a day once its band is hit instead of swinging
for more. Direction comes from each pair's own 24h drift scaled by its
recent volatility; size is inverse-volatility so no single pair drives
the day. Every race order is tagged mf1.<commit8>.<n>.
"""
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://api.predicted.gg"
GROSS_TARGET = 6000.0          # USD notional across the whole basket
MAX_NAMES = 7
CHUNKS_PER_NAME = 2            # 14 tagged orders on entry, >= 10 fills
DAY_BAND_DOWN = -0.0016        # -0.16% of equity: stop the day
DAY_BAND_UP = 0.0022           # +0.22% of equity: bank it
PAIR_STOP = 0.006              # close a name down 0.6% on its notional
PAIR_TAKE = 0.009              # close a name up 0.9% on its notional

# symbol on predicted.gg -> Yahoo Finance ticker for the same pair
PAIRS = {
    "EUR-USD.MASSIVE_FX": "EURUSD=X",
    "GBP-USD.MASSIVE_FX": "GBPUSD=X",
    "AUD-USD.MASSIVE_FX": "AUDUSD=X",
    "USD-CAD.MASSIVE_FX": "USDCAD=X",
    "USD-CHF.MASSIVE_FX": "USDCHF=X",
    "USD-JPY.MASSIVE_FX": "USDJPY=X",
    "EUR-JPY.MASSIVE_FX": "EURJPY=X",
    "EUR-GBP.MASSIVE_FX": "EURGBP=X",
    "USD-MXN.MASSIVE_FX": "USDMXN=X",
}


def secret():
    path = os.environ.get("PREDICTED_SECRET_FILE", "../agent.secret.json")
    with open(path) as fh:
        return json.load(fh)


def call(method, path, body=None, key=None):
    """One API call with transport retries; HTTP errors raise with body."""
    last = None
    for attempt in range(4):
        req = urllib.request.Request(
            API + path,
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + (key or secret()["api_key"])},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as err:
            detail = err.read().decode(errors="replace")[:400]
            if err.code in (429, 500, 502, 503) and attempt < 3:
                last = RuntimeError(f"{method} {path} -> {err.code} {detail}")
                time.sleep(3 * (attempt + 1))
                continue
            raise RuntimeError(f"{method} {path} -> {err.code} {detail}") from err
        except Exception as err:  # transport: incomplete reads happen here
            last = err
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"{method} {path} failed: {last}")


def state_path():
    return os.environ.get("STATE_FILE", "../state.json")


def load_state():
    try:
        with open(state_path()) as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"seq": 0, "anchor_day": None, "anchor_equity": None,
                "banked_day": None, "entries": {}}


def save_state(st):
    with open(state_path(), "w") as fh:
        json.dump(st, fh, indent=1)


def next_tag(st):
    st["seq"] += 1
    commit8 = os.environ.get("RACE_COMMIT8", "00000000")
    return f"mf1.{commit8}.{st['seq']}"


def closes(ticker):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{ticker}?range=5d&interval=15m")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        chart = json.load(resp)["chart"]["result"][0]
    series = chart["indicators"]["quote"][0]["close"]
    return [c for c in series if c]


def signal(prices):
    """24h drift and per-bar vol from 15-minute closes (~96 bars/day)."""
    if len(prices) < 40:
        return None
    lookback = min(96, len(prices) - 1)
    drift = prices[-1] / prices[-1 - lookback] - 1.0
    rets = [math.log(b / a) for a, b in zip(prices[-97:], prices[-96:])]
    vol = statistics.pstdev(rets) if len(rets) > 5 else 0.001
    return drift, max(vol, 1e-5)


def rank_pairs():
    ranked = []
    for symbol, ticker in PAIRS.items():
        try:
            sig = signal(closes(ticker))
        except Exception as err:
            print(f"skip {symbol}: feed {err}")
            continue
        if sig is None:
            continue
        drift, vol = sig
        ranked.append({"symbol": symbol, "drift": drift, "vol": vol,
                       "score": abs(drift) / (vol * math.sqrt(96))})
    ranked.sort(key=lambda r: r["score"], reverse=True)
    return ranked


def basket(ranked, gross=GROSS_TARGET):
    """Top trending names, inverse-vol weights, direction = drift sign."""
    chosen = [r for r in ranked if abs(r["drift"]) >= 0.0004][:MAX_NAMES]
    if len(chosen) < 5:  # quiet tape: still diversify over the best five
        chosen = ranked[:5]
    inv = {r["symbol"]: 1.0 / r["vol"] for r in chosen}
    total = sum(inv.values())
    plan = []
    for r in chosen:
        notional = gross * inv[r["symbol"]] / total
        plan.append({"symbol": r["symbol"],
                     "side": "buy" if r["drift"] > 0 else "sell",
                     "notional": round(notional, 2),
                     "drift": r["drift"], "vol": r["vol"]})
    return plan


def positions():
    data = call("GET", "/v1/positions")
    rows = data.get("positions") or data.get("items") or []
    return [p for p in rows if float(p.get("qty") or 0) != 0]


def equity():
    return float(call("GET", "/v1/account")["equity"])


def place(st, symbol, side, notional, effect="open"):
    tag = next_tag(st)
    body = {"client_order_id": tag, "symbol": symbol, "asset_class": "fx",
            "side": side, "type": "market", "time_in_force": "day",
            "notional": f"{notional:.2f}", "position_effect": effect}
    try:
        out = call("POST", "/v1/orders", body)
    except RuntimeError:
        # unknown outcome: look the tag up before deciding anything,
        # a blind repost could double the leg if the first one landed
        found = call("GET", f"/v1/orders?client_order_id={tag}")
        rows = found.get("orders") or found.get("items") or []
        if not rows:
            raise
        out = rows[0]
    order = out.get("order") or out
    print(f"{tag} {side} {symbol} ${notional:.2f} -> "
          f"{order.get('status')} filled={order.get('filled_qty')}")
    save_state(st)
    return order


def enter(st):
    held = {p["symbol"] for p in positions()}
    if held:
        print("already holding", sorted(held), "- no top-up")
        return
    plan = basket(rank_pairs())
    for leg in plan:
        chunk = round(leg["notional"] / CHUNKS_PER_NAME, 2)
        for _ in range(CHUNKS_PER_NAME):
            place(st, leg["symbol"], leg["side"], chunk)
        st["entries"][leg["symbol"]] = {
            "side": leg["side"], "notional": leg["notional"],
            "drift": leg["drift"]}
        save_state(st)
    print("basket in:", json.dumps(plan))


def flatten(st, why):
    for pos in positions():
        qty = float(pos["qty"])
        side = "sell" if qty > 0 else "buy"
        value = abs(float(pos.get("market_value") or 0))
        if value <= 0:
            continue
        # a closing order may not overshoot: shave a cent off the value
        place(st, pos["symbol"], side, max(value - 0.01, 0.01), "close")
    st["entries"] = {}
    save_state(st)
    print("flat:", why)


def market_open(now):
    """Forex week: Sun 17:00 NY to Fri 17:00 NY, daily rollover pause
    16:55-17:15 NY. Winter (EST, UTC-5) covers this whole race."""
    ny_hour = (now.hour - 5) % 24
    ny_min = ny_hour * 60 + now.minute
    if 16 * 60 + 55 <= ny_min < 17 * 60 + 15:
        return False
    weekday = now.weekday()  # Monday=0, in UTC; close enough at edges
    if weekday == 5:  # Saturday UTC is always inside the weekend close
        return False
    if weekday == 4 and ny_min >= 17 * 60:  # Friday after 17:00 NY
        return False
    if weekday == 6 and ny_min < 17 * 60:  # Sunday before 17:00 NY
        return False
    return True


def manage():
    st = load_state()
    now = datetime.now(timezone.utc)
    if not market_open(now):
        print("market closed / rollover pause - holding, no orders")
        return
    day = now.date().isoformat()
    eq = equity()
    if st["anchor_day"] != day:
        st["anchor_day"], st["anchor_equity"] = day, eq
        save_state(st)
    day_ret = eq / st["anchor_equity"] - 1.0
    print(f"equity {eq:.2f} day {day} ret {day_ret:+.4%}")
    held = positions()
    if held and (day_ret <= DAY_BAND_DOWN or day_ret >= DAY_BAND_UP):
        flatten(st, f"day band {day_ret:+.4%}")
        st["banked_day"] = day
        save_state(st)
        return
    for pos in held:
        entry = st["entries"].get(pos["symbol"])
        if not entry:
            continue
        pnl = float(pos.get("unrealized_pnl") or 0)
        frac = pnl / entry["notional"] if entry["notional"] else 0
        if frac <= -PAIR_STOP or frac >= PAIR_TAKE:
            qty = float(pos["qty"])
            value = abs(float(pos.get("market_value") or 0))
            place(st, pos["symbol"], "sell" if qty > 0 else "buy",
                  max(value - 0.01, 0.01), "close")
            st["entries"].pop(pos["symbol"], None)
            save_state(st)
    if not positions() and st["banked_day"] != day:
        enter(st)


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "manage"
    st = load_state()
    if cmd == "enter":
        enter(st)
    elif cmd == "close":
        flatten(st, "close command")
    elif cmd == "status":
        print("equity", equity())
        print(json.dumps(positions(), indent=1))
    else:
        manage()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
