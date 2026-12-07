from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from papertrade.broker import Broker
from papertrade.quotes import QuoteBook


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.database = self.root / "portfolio.sqlite3"
        self.broker = Broker(self.database)
        self.quotes_file = self.root / "prices.csv"
        self.set_price("ACME", "5.00")

    def set_price(self, symbol, price):
        self.quotes_file.write_text(f"symbol,price\n{symbol},{price}\n")
        self.quotes = QuoteBook(self.quotes_file)

    def snapshot(self):
        return self.broker.portfolio(self.quotes), self.broker.history()

    def test_account_and_orders_survive_a_new_broker_instance(self):
        self.broker.initialize(cash=Decimal("10.29"))
        self.broker.buy("ACME", 1, 500)
        restored = Broker(self.database)
        portfolio = restored.portfolio(self.quotes)
        self.assertEqual(portfolio["cash_cents"], 529)
        self.assertEqual(portfolio["equity_cents"], 1029)
        self.assertEqual(portfolio["positions"][0]["shares"], 1)
        self.assertEqual(len(restored.history()), 1)

    def test_reinitializing_cannot_reset_saved_cash(self):
        self.broker.initialize(cash="100.00")
        self.broker.buy("ACME", 2, 500)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.broker.initialize(cash="99999")
        self.assertEqual(self.snapshot(), before)

    def test_decimal_cash_is_not_converted_through_a_float(self):
        self.set_price("ACME", "0.10")
        self.broker.initialize(cash="0.30")
        self.broker.buy("ACME", 3, 10)
        portfolio = self.broker.portfolio(self.quotes)
        self.assertEqual(portfolio["cash_cents"], 0)
        self.assertEqual(portfolio["cost_basis_cents"], 30)
        self.assertEqual(portfolio["equity_cents"], 30)

    def test_invalid_initial_money_does_not_create_an_account(self):
        for cash in ("-1", "NaN", "Infinity", "1.001",
                     "1.00000000000000000000000000001", "1E-999999999", 1.1, True):
            with self.subTest(cash=cash), self.assertRaises(ValueError):
                self.broker.initialize(cash=cash)
        self.broker.initialize(cash="1.00")
        self.assertEqual(self.broker.portfolio(self.quotes)["cash_cents"], 100)

    def test_fees_and_average_cost_remainder_reconcile_after_liquidation(self):
        self.broker.initialize(cash="100.00", fee="0.10")
        self.broker.buy("ACME", 3, 333)
        self.broker.buy("ACME", 2, 401)
        self.assertEqual(self.broker.portfolio(self.quotes)["cost_basis_cents"], 1821)

        first_sale = self.broker.sell("ACME", 2, 500)
        portfolio = self.broker.portfolio(self.quotes)
        self.assertEqual(first_sale["total_cents"], 990)
        self.assertEqual(first_sale["realized_pnl_cents"], 262)
        self.assertEqual(portfolio["cost_basis_cents"], 1093)
        self.assertEqual(portfolio["realized_pnl_cents"] + portfolio["unrealized_pnl_cents"],
                         portfolio["equity_cents"] - 10000)

        self.broker.sell("ACME", 3, 500)
        portfolio = self.broker.portfolio(self.quotes)
        self.assertEqual(portfolio["cash_cents"], 10659)
        self.assertEqual(portfolio["equity_cents"], 10659)
        self.assertEqual(portfolio["realized_pnl_cents"], 659)
        self.assertEqual(portfolio["cost_basis_cents"], 0)
        self.assertEqual(portfolio["unrealized_pnl_cents"], 0)
        self.assertEqual(portfolio["positions"], [])

    def test_buy_fee_counts_toward_the_cash_required(self):
        self.broker.initialize(cash="5.00", fee="0.01")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.broker.buy("ACME", 1, 500)
        self.assertEqual(self.snapshot(), before)

    def test_selling_more_shares_than_owned_changes_nothing(self):
        self.broker.initialize(cash="100")
        self.broker.buy("ACME", 2, 500)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.broker.sell("ACME", 3, 500)
        self.assertEqual(self.snapshot(), before)

    def test_order_requires_positive_integer_shares_and_integer_cents(self):
        self.broker.initialize(cash="100")
        before = self.snapshot()
        for shares in (0, -1, 1.5, True, "2"):
            with self.subTest(shares=shares), self.assertRaises(ValueError):
                self.broker.buy("ACME", shares, 500)
        for price in (0, -1, 1.5, True, "500"):
            with self.subTest(price=price), self.assertRaises(ValueError):
                self.broker.buy("ACME", 1, price)
        self.assertEqual(self.snapshot(), before)

    def test_sell_proceeds_must_cover_the_fee(self):
        self.broker.initialize(cash="100", fee="1.00")
        self.broker.buy("ACME", 1, 500)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.broker.sell("ACME", 1, 50)
        self.assertEqual(self.snapshot(), before)

    def test_valuation_refuses_to_silently_price_a_missing_quote_at_zero(self):
        self.broker.initialize(cash="100")
        self.broker.buy("ACME", 1, 500)
        self.set_price("NOVA", "5.00")
        with self.assertRaises(ValueError):
            self.broker.portfolio(self.quotes)

    def test_two_buyers_cannot_spend_the_same_cash(self):
        self.broker.initialize(cash="100.00")
        ready = threading.Barrier(2)

        def buy():
            broker = Broker(self.database)
            ready.wait(timeout=5)
            try:
                broker.buy("ACME", 1, 10000)
                return "filled"
            except ValueError:
                return "rejected"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: buy(), range(2)))
        self.assertCountEqual(outcomes, ["filled", "rejected"])
        portfolio = self.broker.portfolio(self.quotes)
        self.assertEqual(portfolio["cash_cents"], 0)
        self.assertEqual(portfolio["positions"][0]["shares"], 1)
        self.assertEqual(len(self.broker.history()), 1)

    def test_storage_failure_rolls_back_cash_position_and_order(self):
        self.broker.initialize(cash="100")
        before = self.snapshot()
        with sqlite3.connect(self.database) as connection:
            connection.execute("""
                CREATE TRIGGER reject_test_order BEFORE INSERT ON trades
                BEGIN SELECT RAISE(ABORT, 'ledger unavailable'); END
            """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.broker.buy("ACME", 1, 500)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
