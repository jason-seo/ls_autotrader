# -*- coding: utf-8 -*-
import sqlite3, time
from contextlib import contextmanager

DB = "autotrader.sqlite"

DDL = """
CREATE TABLE IF NOT EXISTS positions(
  code TEXT PRIMARY KEY, qty INTEGER, avg_price REAL,
  high_price REAL, last_price REAL, entered_at REAL);
CREATE TABLE IF NOT EXISTS trades(
  ts REAL, code TEXT, side TEXT, qty INTEGER, price REAL, reason TEXT);
CREATE TABLE IF NOT EXISTS blacklist(code TEXT PRIMARY KEY, ts REAL);
"""

@contextmanager
def conn():
    c = sqlite3.connect(DB)
    try: yield c; c.commit()
    finally: c.close()

def init():
    with conn() as c: c.executescript(DDL)

def get_positions():
    with conn() as c:
        rows = c.execute("SELECT code,qty,avg_price,high_price,last_price,entered_at FROM positions").fetchall()
    return {r[0]: {"qty": r[1], "avg": r[2], "high": r[3], "last": r[4] or r[2], "ts": r[5]} for r in rows}

def upsert_position(code, qty, avg, high, last=None):
    last = last if last is not None else avg
    with conn() as c:
        c.execute("INSERT INTO positions VALUES(?,?,?,?,?,?) "
                  "ON CONFLICT(code) DO UPDATE SET qty=excluded.qty, "
                  "avg_price=excluded.avg_price, high_price=excluded.high_price, "
                  "last_price=excluded.last_price",
                  (code, qty, avg, high, last, time.time()))

def update_last_price(code, last):
    with conn() as c:
        c.execute("UPDATE positions SET last_price=? WHERE code=?", (last, code))

def delete_position(code):
    with conn() as c: c.execute("DELETE FROM positions WHERE code=?", (code,))

def add_blacklist(code):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO blacklist VALUES(?,?)", (code, time.time()))

def clear_blacklist():
    with conn() as c: c.execute("DELETE FROM blacklist")

def is_blacklisted(code):
    with conn() as c:
        r = c.execute("SELECT 1 FROM blacklist WHERE code=?", (code,)).fetchone()
    return bool(r)

def log_trade(code, side, qty, price, reason=""):
    with conn() as c:
        c.execute("INSERT INTO trades VALUES(?,?,?,?,?,?)",
                  (time.time(), code, side, qty, price, reason))

def get_trades(limit=200):
    with conn() as c:
        rows = c.execute("SELECT ts,code,side,qty,price,reason FROM trades "
                         "ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
    return rows