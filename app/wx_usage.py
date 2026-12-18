"""Local Weixin request ledger shared by the bridge and API processes."""

import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime

from app import weixin


@contextmanager
def ledger():
    weixin.HOME.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(weixin.HOME / "usage.sqlite3", timeout=10)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS limits(
                    account TEXT PRIMARY KEY, requests INTEGER, budget REAL);
                CREATE TABLE IF NOT EXISTS prices(
                    id INTEGER PRIMARY KEY, incoming REAL, outgoing REAL);
                CREATE TABLE IF NOT EXISTS calls(
                    id TEXT PRIMARY KEY, account TEXT, stamp TEXT,
                    incoming REAL, outgoing REAL, tokens INTEGER DEFAULT 0,
                    cost REAL DEFAULT 0, reports INTEGER DEFAULT 0, missing INTEGER DEFAULT 0);
                CREATE INDEX IF NOT EXISTS by_account ON calls(account,stamp);
            """)
            yield db


def reserve(account):
    stamp = datetime.now().isoformat(timespec="seconds")
    with ledger() as db:
        db.execute("BEGIN IMMEDIATE")
        limit = db.execute("SELECT * FROM limits WHERE account=?", (account,)).fetchone()
        if limit:
            count, cost = db.execute(
                "SELECT count(*),coalesce(sum(cost),0) FROM calls WHERE account=? AND stamp>=?",
                (account, stamp[:10]),
            ).fetchone()
            if (limit["requests"] and count >= limit["requests"]) or (
                limit["budget"] and cost >= limit["budget"]
            ):
                return None
        rates = db.execute("SELECT incoming,outgoing FROM prices WHERE id=1").fetchone()
        key = secrets.token_hex(24)
        db.execute(
            "INSERT INTO calls(id,account,stamp,incoming,outgoing) VALUES(?,?,?,?,?)",
            (key, account, stamp, *(rates or (0, 0))),
        )
        return key


def record(key, usage):
    with ledger() as db:
        db.execute(
            """UPDATE calls SET tokens=tokens+?, cost=cost+(incoming*?+outgoing*?)/1000000,
                   reports=reports+1, missing=missing+? WHERE id=?""",
            (
                usage.get("total_tokens", 0),
                usage.get("input_tokens", 0),
                usage.get("output_tokens", 0),
                int(not usage),
                key,
            ),
        )
