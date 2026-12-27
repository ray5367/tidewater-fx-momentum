import unittest
from datetime import datetime, timezone

import bot


class SignalTests(unittest.TestCase):
    def test_uptrend_drift_positive(self):
        prices = [1.0 + i * 0.0001 for i in range(120)]
        drift, vol = bot.signal(prices)
        self.assertGreater(drift, 0.009)
        self.assertGreater(vol, 0)

    def test_short_series_rejected(self):
        self.assertIsNone(bot.signal([1.0, 1.1, 1.2]))


class BasketTests(unittest.TestCase):
    def ranked(self):
        return [
            {"symbol": "EUR-USD.MASSIVE_FX", "drift": 0.003, "vol": 0.0004,
             "score": 0.8},
            {"symbol": "USD-JPY.MASSIVE_FX", "drift": -0.004, "vol": 0.0006,
             "score": 0.7},
            {"symbol": "GBP-USD.MASSIVE_FX", "drift": 0.002, "vol": 0.0005,
             "score": 0.4},
            {"symbol": "AUD-USD.MASSIVE_FX", "drift": 0.001, "vol": 0.0005,
             "score": 0.2},
            {"symbol": "USD-CAD.MASSIVE_FX", "drift": -0.001, "vol": 0.0004,
             "score": 0.25},
            {"symbol": "USD-MXN.MASSIVE_FX", "drift": 0.0001, "vol": 0.001,
             "score": 0.01},
        ]

    def test_gross_and_direction(self):
        plan = bot.basket(self.ranked(), gross=6000)
        self.assertAlmostEqual(sum(p["notional"] for p in plan), 6000,
                               delta=1.0)
        by_symbol = {p["symbol"]: p for p in plan}
        self.assertEqual(by_symbol["EUR-USD.MASSIVE_FX"]["side"], "buy")
        self.assertEqual(by_symbol["USD-JPY.MASSIVE_FX"]["side"], "sell")

    def test_calm_pair_gets_more_than_wild_pair(self):
        plan = bot.basket(self.ranked(), gross=6000)
        by_symbol = {p["symbol"]: p["notional"] for p in plan}
        self.assertGreater(by_symbol["EUR-USD.MASSIVE_FX"],
                           by_symbol["USD-JPY.MASSIVE_FX"])


class MarketHoursTests(unittest.TestCase):
    def test_monday_midday_open(self):
        # 2026-12-28 15:00 UTC = 10:00 New York
        self.assertTrue(bot.market_open(
            datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)))

    def test_rollover_pause_closed(self):
        # 2026-12-28 22:05 UTC = 17:05 New York, inside the pause
        self.assertFalse(bot.market_open(
            datetime(2026, 12, 28, 22, 5, tzinfo=timezone.utc)))

    def test_saturday_closed(self):
        self.assertFalse(bot.market_open(
            datetime(2027, 1, 2, 15, 0, tzinfo=timezone.utc)))


if __name__ == "__main__":
    unittest.main()
