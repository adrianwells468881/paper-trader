from pathlib import Path
import tempfile
import unittest

from papertrade.quotes import QuoteBook


class QuoteTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "prices.csv"

    def quotes(self, text):
        self.path.write_text(text)
        return QuoteBook(self.path)

    def test_prices_are_exact_cents_and_symbols_are_case_insensitive(self):
        quotes = self.quotes("symbol,price\nACME,0.10\nNOVA,12.34\n")
        self.assertEqual(quotes.price("acme"), 10)
        self.assertEqual(quotes.price("NOVA"), 1234)
        self.assertEqual(quotes.symbols(), ["ACME", "NOVA"])
        with self.assertRaises(ValueError):
            quotes.price("MISSING")

    def test_invalid_or_ambiguous_price_inputs_are_rejected(self):
        for price in ("0", "-1", "NaN", "Infinity", "0.001", "not-a-price",
                      "1.00000000000000000000000000001", "1E-999999999"):
            with self.subTest(price=price), self.assertRaises(ValueError):
                self.quotes(f"symbol,price\nACME,{price}\n")

    def test_missing_required_columns_are_rejected(self):
        with self.assertRaises(ValueError):
            self.quotes("ticker,value\nACME,5.00\n")


if __name__ == "__main__":
    unittest.main()
