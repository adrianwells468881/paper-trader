# Paper Trader

A small stock simulator with a cash balance, a trade ledger and a portfolio view.
It is a starting point for trying out order logic without connecting a brokerage
account or signing up for a market-data API.

The included quotes are **made-up demo data**, not current stock prices. Orders
fill immediately at the supplied quote. Nothing here places real trades.

## Run it

Python 3.11 or newer is enough. Run these commands from the repository root;
there are no runtime dependencies to install.

```sh
python3 -m papertrade demo
```

The demo uses a temporary database and leaves your saved portfolio alone.
To keep your own paper account:

```sh
python3 -m papertrade init --cash 10000 --fee 0.50
python3 -m papertrade quote ACME
python3 -m papertrade buy ACME 10
python3 -m papertrade portfolio
python3 -m papertrade sell ACME 3
python3 -m papertrade history
```

State lives in `.papertrade/portfolio.sqlite3`, which is ignored by Git. To use
another database or a different quote file, put the options before the command:

```sh
python3 -m papertrade --db sandbox.sqlite3 init --cash 25000
python3 -m papertrade --db sandbox.sqlite3 --prices data/demo-prices.csv portfolio
```

`--fee` sets a flat fee per filled order. Buy fees count toward average cost
basis; selling shares releases a proportional part of that basis, with any
rounding remainder kept in the remaining position. Running `init` again refuses
to reset an existing account. Pick a new database path for a fresh start.

## What to change first

- Edit `data/demo-prices.csv` to try a different price snapshot.
- Replace the CSV loader in `papertrade/quotes.py` when you need another feed.
- Keep order validation and account updates together in `papertrade/broker.py`.
- Add order types after the basic cash and position rules suit your use case.

The SQLite ledger is deliberately separate from the command-line presentation.
Cash, prices and fees are stored as integer cents; shares are whole numbers.
Rejected trades must leave the account and history unchanged.

## Checks

```sh
python3 -m unittest discover -s tests -v
```

The tests cover account persistence, order validation, money calculations and
the command-line demo. CI runs the same checks on Python 3.12 and 3.13.

## Limits

This is an offline paper-trading starter. It does not model exchange hours,
bid/ask spreads, partial fills, dividends, splits or taxes. It also does not
support short positions or fractional shares. A positive result with a few
invented quotes says nothing about how a strategy would perform in a market.

MIT licensed. See [LICENSE](LICENSE).
