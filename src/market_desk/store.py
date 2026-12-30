"""The desk's memory: one SQLite file in which nothing is ever changed or deleted.

A value that turns out different later is added as a new version, with a line in the correction
table that shows the old and the new value. The database itself refuses UPDATE and DELETE.
"""

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from market_desk.errors import DeskError

TABLES = {
    "setup": "name TEXT PRIMARY KEY, value TEXT",
    "run_log": "id INTEGER PRIMARY KEY, run TEXT, at TEXT, event TEXT, detail TEXT",
    "price": "symbol TEXT, day TEXT, version INTEGER, close REAL, volume REAL, run TEXT,"
    " PRIMARY KEY (symbol, day, version)",
    "action": "symbol TEXT, day TEXT, kind TEXT, version INTEGER, amount REAL, run TEXT,"
    " PRIMARY KEY (symbol, day, kind, version)",
    "filing": "cik INTEGER, accn TEXT, form TEXT, filed TEXT, report_date TEXT, document TEXT,"
    " run TEXT, PRIMARY KEY (cik, accn)",
    "filing_items": "cik INTEGER, accn TEXT, items TEXT, PRIMARY KEY (cik, accn)",
    "fact": "cik INTEGER, tag TEXT, unit TEXT, start TEXT, end TEXT, accn TEXT, version INTEGER,"
    " value REAL, form TEXT, filed TEXT, run TEXT,"
    " PRIMARY KEY (cik, tag, unit, start, end, accn, version)",
    "correction": "id INTEGER PRIMARY KEY, kind TEXT, item TEXT, old REAL, new REAL, run TEXT",
    "day_status": "id INTEGER PRIMARY KEY, day TEXT, colour TEXT, timing TEXT, reasons TEXT,"
    " run TEXT",
    # the simulated portfolio; side is "control" (independent record) or "desk" (front office)
    "book": "name TEXT PRIMARY KEY, opened TEXT, kind TEXT, version INTEGER, run TEXT",
    "booking": "id INTEGER PRIMARY KEY, book TEXT, side TEXT, day TEXT, kind TEXT, ref TEXT,"
    " symbol TEXT, quantity REAL, price REAL, cash REAL, fee REAL, belongs_to TEXT, run TEXT",
    "line": "book TEXT, side TEXT, day TEXT, symbol TEXT, quantity REAL, mark REAL, price_pnl REAL,"
    " trade_pnl REAL, dividend_pnl REAL, fee_pnl REAL, correction_pnl REAL, total REAL,"
    " reported REAL, run TEXT, PRIMARY KEY (book, side, day, symbol)",
    "finding": "book TEXT, day TEXT, number INTEGER, item TEXT, symbol TEXT, front REAL, back REAL,"
    " effect REAL, run TEXT, PRIMARY KEY (book, day, number, item)",
    "book_day": "book TEXT, day TEXT, timing TEXT, control_value REAL, desk_value REAL,"
    " run TEXT, PRIMARY KEY (book, day)",
}
HASHED = ("price", "action", "filing", "filing_items", "fact", "correction", "day_status",
          "book", "booking", "line", "finding", "book_day")  # fmt: skip


def open_append_only(path: Path, tables: dict[str, str]) -> sqlite3.Connection:
    """Open or create a database that refuses every change to a row it holds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    for table, columns in tables.items():
        db.execute(f"CREATE TABLE IF NOT EXISTS {table} ({columns})")
        for action in ("UPDATE", "DELETE"):
            db.execute(
                f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action} BEFORE {action} ON {table}"
                " BEGIN SELECT RAISE(ABORT, 'history is never changed'); END"
            )
    return db


class Store:
    """Opens (or creates) the database. One file belongs to one price source for ever."""

    def __init__(self, path: Path, source: str):
        self.db = open_append_only(path, TABLES)
        held = self.db.execute("SELECT value FROM setup WHERE name = 'source'").fetchone()
        if held is None:
            self.db.execute("INSERT INTO setup VALUES ('source', ?)", (source,))
        elif held[0] != source:
            raise DeskError(f"{path} holds data from '{held[0]}'; it cannot also take '{source}'.")
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def remember(self, name: str, value: str) -> str:
        """Keep a value for ever the first time it is given. Return the one that is kept."""
        self.db.execute("INSERT OR IGNORE INTO setup VALUES (?, ?)", (name, value))
        row = self.db.execute("SELECT value FROM setup WHERE name = ?", (name,)).fetchone()
        return row[0]

    def log(self, run: str, at: str, event: str, detail: str = "") -> None:
        """Add one line to the run log at once, so that a crash still leaves a trace."""
        self.db.execute(
            "INSERT INTO run_log (run, at, event, detail) VALUES (?, ?, ?, ?)",
            (run, at, event, detail),
        )
        self.db.commit()

    def unfinished_runs(self) -> list[str]:
        """Runs since the last clean end that never finished: a crash, or the computer stopped."""
        rows = self.db.execute(
            "SELECT run FROM run_log WHERE event = 'start' AND id >"
            " (SELECT COALESCE(MAX(id), 0) FROM run_log WHERE event = 'end') ORDER BY id"
        )
        return [run for (run,) in rows]

    def _add_version(self, table: str, key: dict, values: dict, run: str) -> float | None:
        """Add a value if it is new or different. Return the old value if this corrects one."""
        where = " AND ".join(f"{name} IS ?" for name in key)
        main = next(iter(values))
        held = self.db.execute(
            f"SELECT version, {main} FROM {table} WHERE {where} ORDER BY version DESC LIMIT 1",
            tuple(key.values()),
        ).fetchone()
        if held and held[1] == values[main]:
            return None
        row = {**key, "version": held[0] + 1 if held else 1, **values, "run": run}
        self.db.execute(
            f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
            tuple(row.values()),
        )
        if held is None:
            return None
        item = " ".join(str(part) for part in key.values() if part not in (None, ""))
        self.db.execute(
            "INSERT INTO correction (kind, item, old, new, run) VALUES (?, ?, ?, ?, ?)",
            (table, item, held[1], values[main], run),
        )
        return held[1]

    def save_price(
        self, symbol: str, day: str, close: float, volume: float, run: str
    ) -> float | None:
        return self._add_version(
            "price", {"symbol": symbol, "day": day}, {"close": close, "volume": volume}, run
        )

    def save_action(
        self, symbol: str, day: str, kind: str, amount: float, run: str
    ) -> float | None:
        key = {"symbol": symbol, "day": day, "kind": kind}
        return self._add_version("action", key, {"amount": amount}, run)

    def prices_on(self, day: str) -> dict[str, tuple[float, float]]:
        """Latest version of each close and volume on one day."""
        rows = self.db.execute(
            "SELECT symbol, close, volume, MAX(version) FROM price WHERE day = ? GROUP BY symbol",
            (day,),
        )
        return {symbol: (close, volume) for symbol, close, volume, _ in rows}

    def last_prices_before(self, day: str) -> dict[str, tuple[str, float, float]]:
        """For each symbol, the latest close held from before this day."""
        rows = self.db.execute(
            "SELECT p.symbol, p.day, p.close, p.volume, MAX(p.version) FROM price p JOIN"
            " (SELECT symbol, MAX(day) AS day FROM price WHERE day < ? GROUP BY symbol) last"
            " ON last.symbol = p.symbol AND last.day = p.day GROUP BY p.symbol",
            (day,),
        )
        return {symbol: (when, close, volume) for symbol, when, close, volume, _ in rows}

    def actions(self, kind: str) -> dict[tuple[str, str], float]:
        """Latest version of each split or dividend, by symbol and ex-date."""
        rows = self.db.execute(
            "SELECT symbol, day, amount, MAX(version) FROM action WHERE kind = ?"
            " GROUP BY symbol, day",
            (kind,),
        )
        return {(symbol, day): amount for symbol, day, amount, _ in rows}

    def add_day_status(self, day: str, colour: str, timing: str, reasons: list[str], run: str):
        self.db.execute(
            "INSERT INTO day_status (day, colour, timing, reasons, run) VALUES (?, ?, ?, ?, ?)",
            (day, colour, timing, json.dumps(reasons), run),
        )

    def day_statuses(self) -> dict[str, tuple[str, str, list[str]]]:
        """The latest colour, timing and reasons of each day."""
        rows = self.db.execute("SELECT day, colour, timing, reasons FROM day_status ORDER BY id")
        return {day: (colour, timing, json.loads(why)) for day, colour, timing, why in rows}

    def save_filings(self, cik: int, filings: Iterable[tuple], run: str) -> list[tuple]:
        """Add filings not seen before and return them. Each is (accn, form, filed, period, doc)."""
        held = self.accessions(cik)
        fresh = [filing for filing in filings if filing[0] not in held]
        self.db.executemany(
            "INSERT INTO filing VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(cik, *filing, run) for filing in fresh],
        )
        return fresh if held else []  # the first load is history, not news

    def accessions(self, cik: int) -> set[str]:
        rows = self.db.execute("SELECT accn FROM filing WHERE cik = ?", (cik,))
        return {accn for (accn,) in rows}

    def filings(self, cik: int) -> list[tuple[str, str, str, str, str]]:
        """Every filing held, newest first: (accn, form, filed, report date, document)."""
        return self.db.execute(
            "SELECT accn, form, filed, report_date, document FROM filing WHERE cik = ?"
            " ORDER BY filed DESC, accn DESC",
            (cik,),
        ).fetchall()

    def save_items(self, cik: int, items: dict[str, str]) -> None:
        """Keep the item codes of 8-K filings, such as "2.01,9.01"."""
        self.db.executemany(
            "INSERT OR IGNORE INTO filing_items VALUES (?, ?, ?)",
            [(cik, accn, codes) for accn, codes in items.items()],
        )

    def items(self, cik: int) -> list[tuple[str, str, str]]:
        """(accession, day filed, item codes) of every 8-K whose codes are held."""
        return self.db.execute(
            "SELECT accn, filed, items FROM filing_items JOIN filing USING (cik, accn)"
            " WHERE cik = ? ORDER BY filed, accn",
            (cik,),
        ).fetchall()

    def last_logged(self, event: str) -> str | None:
        """The detail of the latest log line of one kind."""
        row = self.db.execute(
            "SELECT detail FROM run_log WHERE event = ? ORDER BY id DESC LIMIT 1", (event,)
        ).fetchone()
        return row[0] if row else None

    def save_facts(
        self, cik: int, facts: dict[tuple, tuple], tags: set[str], run: str
    ) -> list[tuple]:
        """Add new and changed facts. Return the changes as (key, old value, new value).

        facts maps (tag, unit, start, end, accn) to (value, form, filed). A fact that the SEC no
        longer shows gets a new version with an empty value.
        """
        held = {tuple(key): rest for *key, rest in self._latest_facts(cik)}
        rows, changes = [], []
        for key, (value, form, filed) in facts.items():
            version, old = held.get(key, (0, None))[:2]
            if version == 0 or old != value:
                rows.append((cik, *key, version + 1, value, form, filed, run))
                if version:
                    changes.append((key, old, value))
        for key, (version, old, form, filed) in held.items():
            if key[0] in tags and key not in facts and old is not None:
                rows.append((cik, *key, version + 1, None, form, filed, run))
                changes.append((key, old, None))
        self.db.executemany(f"INSERT INTO fact VALUES ({', '.join('?' * 11)})", rows)
        self.db.executemany(
            "INSERT INTO correction (kind, item, old, new, run) VALUES ('fact', ?, ?, ?, ?)",
            [(" ".join([str(cik), *key]), old, new, run) for key, old, new in changes],
        )
        return changes

    def _latest_facts(self, cik: int) -> Iterable[tuple]:
        rows = self.db.execute(
            "SELECT tag, unit, start, end, accn, MAX(version), value, form, filed FROM fact"
            " WHERE cik = ? GROUP BY tag, unit, start, end, accn",
            (cik,),
        )
        for tag, unit, start, end, accn, *rest in rows:
            yield tag, unit, start, end, accn, tuple(rest)

    def facts(self, cik: int) -> list[tuple]:
        """Latest version of every fact: (tag, unit, start, end, accn, value, form, filed)."""
        return [
            (*key, value, form, filed)
            for *key, (_, value, form, filed) in self._latest_facts(cik)
            if value is not None
        ]

    def corrections(self, run: str | None = None) -> list[tuple[str, str, float, float]]:
        where, values = (" WHERE run = ?", (run,)) if run else ("", ())
        return self.db.execute(
            f"SELECT kind, item, old, new FROM correction{where} ORDER BY id", values
        ).fetchall()

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def fingerprint(self) -> str:
        """One short code for all data held, leaving out run names and times.

        Two runs that end with the same data give the same code.
        """
        digest = hashlib.sha256()
        for table in HASHED:
            names = [row[1] for row in self.db.execute(f"PRAGMA table_info({table})")]
            wanted = ", ".join(name for name in names if name not in ("run", "id"))
            for row in self.db.execute(f"SELECT {wanted} FROM {table} ORDER BY {wanted}"):
                digest.update(repr(row).encode())
        return digest.hexdigest()[:16]
