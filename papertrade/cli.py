"""The command-line entry point; all prices are offline examples."""

import argparse
from pathlib import Path
import sqlite3
import tempfile

from .broker import Broker
from .quotes import QuoteBook, symbol_name


def dollars(cents):
    sign = "-" if cents < 0 else ""
    whole, fraction = divmod(abs(cents), 100)
    return f"{sign}${whole:,}.{fraction:02d}"


def show_portfolio(broker, quotes):
    account = broker.portfolio(quotes)
    print("SYMBOL   SHARES       PRICE        VALUE   COST BASIS   UNREALIZED")
    for p in account["positions"]:
        print(f"{p['symbol']:<8} {p['shares']:>6} {dollars(p['price_cents']):>11} "
              f"{dollars(p['market_value_cents']):>12} {dollars(p['cost_basis_cents']):>12} "
              f"{dollars(p['unrealized_pnl_cents']):>12}")
    if not account["positions"]:
        print("No open positions.")
    for label, key in (("Cash", "cash_cents"), ("Equity", "equity_cents"),
                       ("Realized P&L", "realized_pnl_cents"), ("Unrealized P&L", "unrealized_pnl_cents")):
        print(f"{label}: {dollars(account[key])}")


def run_demo(broker, quotes):
    symbol = quotes.symbols()[0]
    price = quotes.price(symbol)
    initial_cash = price * 5 + 10000
    fee = min(price, 100)
    broker.initialize(cash=f"{initial_cash // 100}.{initial_cash % 100:02d}",
                      fee=f"{fee // 100}.{fee % 100:02d}")
    broker.buy(symbol, 3, price)
    broker.sell(symbol, 1, price)
    print(f"Demo: started with {dollars(initial_cash)}, bought 3 and sold 1 {symbol} "
          f"at {dollars(price)} with a {dollars(fee)} fee per trade.")
    show_portfolio(broker, quotes)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline paper trading with synthetic CSV prices.")
    parser.add_argument("--db", type=Path, help="Ledger path (default: .papertrade/portfolio.sqlite3)")
    parser.add_argument("--prices", type=Path, default=Path(__file__).resolve().parents[1] / "data/demo-prices.csv")
    commands = parser.add_subparsers(dest="command", required=True)
    initialize = commands.add_parser("init", help="Create an account without replacing existing data")
    initialize.add_argument("--cash", default="10000")
    initialize.add_argument("--fee", default="0", help="Flat fee in dollars per buy or sell")
    quote = commands.add_parser("quote", help="Read a synthetic price from CSV")
    quote.add_argument("symbol")
    for name in ("buy", "sell"):
        trade = commands.add_parser(name)
        trade.add_argument("symbol")
        trade.add_argument("shares", type=int)
    for name in ("portfolio", "history", "demo"):
        commands.add_parser(name)
    args = parser.parse_args(argv)
    broker = Broker(args.db or Path(".papertrade/portfolio.sqlite3"))
    try:
        if args.command == "init":
            broker.initialize(args.cash, args.fee)
            print(f"Account created at {broker.path}.")
        elif args.command == "history":
            trades = broker.history()
            print("ID  SIDE SYMBOL   SHARES       PRICE         FEE   CASH MOVED   REALIZED")
            for t in trades:
                print(f"{t['id']:<3} {t['side']:<4} {t['symbol']:<8} {t['shares']:>6} "
                      f"{dollars(t['price_cents']):>11} {dollars(t['fee_cents']):>11} "
                      f"{dollars(t['total_cents']):>12} {dollars(t['realized_pnl_cents']):>10}")
            if not trades:
                print("No trades yet.")
        else:
            quotes = QuoteBook(args.prices)
            if args.command == "quote":
                print(f"{symbol_name(args.symbol)} {dollars(quotes.price(args.symbol))} (synthetic CSV price)")
            elif args.command in ("buy", "sell"):
                trade = getattr(broker, args.command)(args.symbol, args.shares, quotes.price(args.symbol))
                print(f"{trade['side']} {trade['shares']} {trade['symbol']} at {dollars(trade['price_cents'])}; "
                      f"cash moved {dollars(trade['total_cents'])}, fee {dollars(trade['fee_cents'])}.")
            elif args.command == "portfolio":
                show_portfolio(broker, quotes)
            elif args.db is not None:
                run_demo(broker, quotes)
            else:
                with tempfile.TemporaryDirectory(prefix="paper-trader-") as directory:
                    run_demo(Broker(Path(directory) / "demo.sqlite3"), quotes)
        return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(2, f"error: {error}\n")
