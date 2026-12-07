"""Load synthetic prices without contacting a market data service."""

import csv
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
import re


def money_cents(value):
    if isinstance(value, (float, bool)):
        raise ValueError("Use a decimal string for money, such as '12.50'.")
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0 or amount > Decimal("92233720368547758.07"):
            raise ValueError("Money must be a nonnegative, finite amount.")
        with localcontext() as context:
            context.prec = 32
            rounded = amount.quantize(Decimal("0.01"))
            if amount != rounded:
                raise ValueError("Money may have at most two decimal places.")
            return int(rounded * 100)
    except (InvalidOperation, TypeError):
        raise ValueError(f"Invalid money amount: {value!r}") from None


def symbol_name(value):
    symbol = str(value).strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", symbol):
        raise ValueError("Use a ticker with 1–12 letters, numbers, dots or hyphens.")
    return symbol


class QuoteBook:
    def __init__(self, path):
        self._prices = {}
        with Path(path).open(newline="", encoding="utf-8-sig") as source:
            rows = csv.DictReader(source)
            if rows.fieldnames != ["symbol", "price"]:
                raise ValueError("Price CSV needs the header: symbol,price")
            for line, row in enumerate(rows, start=2):
                if None in row or None in row.values():
                    raise ValueError(f"Expected a symbol and price on CSV line {line}.")
                symbol = symbol_name(row["symbol"])
                price = money_cents(row["price"])
                if not price or symbol in self._prices:
                    raise ValueError(f"Duplicate symbol or zero price on CSV line {line}.")
                self._prices[symbol] = price
        if not self._prices:
            raise ValueError("Price CSV is empty.")

    def price(self, symbol):
        symbol = symbol_name(symbol)
        try:
            return self._prices[symbol]
        except KeyError:
            raise ValueError(f"No quote for {symbol} in the price CSV.") from None

    def symbols(self):
        return sorted(self._prices)
