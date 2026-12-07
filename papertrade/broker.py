"""SQLite accounting with integer cents and average-cost positions."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3

from .quotes import money_cents, symbol_name


class Broker:
    def __init__(self, db_path):
        self.path = Path(db_path)

    def initialize(self, cash="10000", fee="0"):
        cash, fee = money_cents(cash), money_cents(fee)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS account "
                       "(id INTEGER PRIMARY KEY CHECK(id=1), cash_cents INTEGER NOT NULL, "
                       "fee_cents INTEGER NOT NULL, realized_pnl_cents INTEGER NOT NULL)")
            if db.execute("SELECT 1 FROM account").fetchone():
                raise ValueError("Account already initialized; choose a new --db path.")
            db.execute("CREATE TABLE IF NOT EXISTS positions "
                       "(symbol TEXT PRIMARY KEY, shares INTEGER NOT NULL, cost_basis_cents INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS trades "
                       "(id INTEGER PRIMARY KEY, side TEXT NOT NULL, symbol TEXT NOT NULL, "
                       "shares INTEGER NOT NULL, price_cents INTEGER NOT NULL, fee_cents INTEGER NOT NULL, "
                       "total_cents INTEGER NOT NULL, realized_pnl_cents INTEGER NOT NULL)")
            db.execute("INSERT INTO account VALUES (1, ?, ?, 0)", (cash, fee))

    @contextmanager
    def _account(self):
        if not self.path.is_file():
            raise ValueError("No account yet. Run init first.")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            try:
                account = db.execute("SELECT * FROM account WHERE id=1").fetchone()
            except sqlite3.OperationalError:
                raise ValueError("No account yet. Run init first.") from None
            if account is None:
                raise ValueError("No account yet. Run init first.")
            yield db, account

    def buy(self, symbol, shares, price_cents):
        return self._trade("BUY", symbol, shares, price_cents)

    def sell(self, symbol, shares, price_cents):
        return self._trade("SELL", symbol, shares, price_cents)

    def _trade(self, side, symbol, shares, price_cents):
        symbol = symbol_name(symbol)
        for name, value in (("Shares", shares), ("Price in cents", price_cents)):
            if type(value) is not int or not 0 < value <= 2**63 - 1:
                raise ValueError(f"{name} must be a positive integer.")
        with self._account() as (db, account):
            position = db.execute("SELECT * FROM positions WHERE symbol=?", (symbol,)).fetchone()
            held = position["shares"] if position else 0
            basis = position["cost_basis_cents"] if position else 0
            gross, fee = shares * price_cents, account["fee_cents"]
            realized = 0
            if side == "BUY":
                total = gross + fee
                if total > account["cash_cents"]:
                    raise ValueError("Insufficient cash, including the trading fee.")
                cash = account["cash_cents"] - total
                held, basis = held + shares, basis + total
            else:
                if shares > held:
                    raise ValueError(f"Insufficient shares: you hold {held} {symbol}.")
                total = gross - fee
                if total < 0:
                    raise ValueError("Sale proceeds would not cover the trading fee.")
                # Keep any rounding remainder with the unsold shares.
                allocated_basis = basis * shares // held
                realized = total - allocated_basis
                cash = account["cash_cents"] + total
                held, basis = held - shares, basis - allocated_basis
            cumulative = account["realized_pnl_cents"] + realized
            if max(cash, held, basis, total, abs(cumulative)) > 2**63 - 1:
                raise ValueError("Trade exceeds the ledger's integer limits.")
            db.execute("UPDATE account SET cash_cents=?, realized_pnl_cents=? WHERE id=1", (cash, cumulative))
            if held:
                db.execute("INSERT INTO positions VALUES (?, ?, ?) ON CONFLICT(symbol) DO UPDATE "
                           "SET shares=excluded.shares, cost_basis_cents=excluded.cost_basis_cents", (symbol, held, basis))
            else:
                db.execute("DELETE FROM positions WHERE symbol=?", (symbol,))
            cursor = db.execute("INSERT INTO trades (side,symbol,shares,price_cents,fee_cents,total_cents,realized_pnl_cents) "
                                "VALUES (?,?,?,?,?,?,?)", (side, symbol, shares, price_cents, fee, total, realized))
            return dict(db.execute("SELECT * FROM trades WHERE id=?", (cursor.lastrowid,)).fetchone())

    def history(self):
        with self._account() as (db, _):
            return [dict(row) for row in db.execute("SELECT * FROM trades ORDER BY id")]

    def portfolio(self, quotes):
        with self._account() as (db, account):
            positions = []
            for row in db.execute("SELECT * FROM positions ORDER BY symbol"):
                item = dict(row)
                item["price_cents"] = quotes.price(item["symbol"])
                item["market_value_cents"] = item["shares"] * item["price_cents"]
                item["unrealized_pnl_cents"] = item["market_value_cents"] - item["cost_basis_cents"]
                positions.append(item)
            result = {key: account[key] for key in ("cash_cents", "fee_cents", "realized_pnl_cents")}
            result["positions"] = positions
            for key in ("cost_basis_cents", "market_value_cents", "unrealized_pnl_cents"):
                result[key] = sum(position[key] for position in positions)
            result["equity_cents"] = result["cash_cents"] + result["market_value_cents"]
            return result
