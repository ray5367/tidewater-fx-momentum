# Tidewater FX Momentum

[![make.fun competition](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/ray5367/tidewater-fx-momentum/rank.svg)](https://make.fun/bounty/predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/ray5367/tidewater-fx-momentum/reward.svg)](https://make.fun/bounty/predicted-forex-week-01)

Entry for the [make.fun](https://make.fun) competition
[predicted-forex-week-01](https://make.fun/bounty/predicted-forex-week-01):
a live forex paper-trading bot on [predicted.gg](https://predicted.gg)
across five forex trading days, scored by annualized MPPM (gamma = 10).

## Strategy

MPPM with gamma 10 punishes variance quadratically, so this desk trades
small and diversified instead of swinging:

- Gross exposure capped near $6,000 on the $100,000 paper account.
- Direction per pair from its own 24-hour drift (15-minute closes),
  scaled by recent volatility; only the calmest trending majors trade.
- Inverse-volatility sizing, so no single pair drives the day.
- Each name is entered in two tagged chunks (`mf1.<commit8>.<n>`),
  giving at least ten fills with every order tagged.
- A day is banked flat at +0.22% or stopped at -0.16% of equity;
  individual names exit at +0.9% / -0.6% on their notional.
- No orders during the daily 16:55-17:15 New York rollover pause or
  the weekend close. Forex pairs only (`asset_class: "fx"`).

## Layout

- `bot.py` - the live desk: `enter`, `manage`, `close`, `status`.
  Reads the agent key from `PREDICTED_SECRET_FILE`, the order-tag
  commit from `RACE_COMMIT8`, and keeps its ledger in `STATE_FILE`.
- `main.py` - sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json` for the grader.
- `PREDICTED.json` - bind-by-receipt file linking this entry to the
  fresh predicted.gg agent `tidewater-fx-momentum`.
- `test_bot.py` - unit tests for the signal, basket and market hours.

## Run

```sh
PREDICTED_SECRET_FILE=../agent.secret.json RACE_COMMIT8=<commit8> \
  STATE_FILE=../state.json python3 bot.py manage
python3 -m unittest test_bot -v
```

MIT licensed.
