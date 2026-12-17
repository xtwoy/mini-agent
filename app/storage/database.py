"""Short SQLite transactions. No network calls inside a transaction."""

import sqlite3
from contextlib import contextmanager


class Database:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS sessions(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
                summary TEXT DEFAULT '', covered INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS runs(
                seq INTEGER PRIMARY KEY, id TEXT UNIQUE, sid TEXT REFERENCES sessions,
                request TEXT, prompt TEXT, state TEXT, answer TEXT, messages TEXT,
                trace TEXT, context TEXT, planned_op TEXT, signature TEXT, UNIQUE(sid,request));
            CREATE INDEX IF NOT EXISTS history ON runs(sid,seq);
            CREATE TABLE IF NOT EXISTS operations(
                id TEXT PRIMARY KEY, run TEXT UNIQUE REFERENCES runs(id),
                tool TEXT, args TEXT, result TEXT);
            CREATE TABLE IF NOT EXISTS todos(
                id INTEGER PRIMARY KEY AUTOINCREMENT, sid TEXT REFERENCES sessions,
                op TEXT REFERENCES operations, slot INTEGER, title TEXT, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','in_progress','completed','cancelled')),
                UNIQUE(op,slot));
            """)

            if "memory" not in {r["name"] for r in db.execute("PRAGMA table_info(sessions)")}:
                db.execute("ALTER TABLE sessions ADD COLUMN memory TEXT NOT NULL DEFAULT '{}'")
            if "done" in {r["name"] for r in db.execute("PRAGMA table_info(todos)")}:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "ALTER TABLE todos ADD COLUMN status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','in_progress','completed','cancelled'))"
                )
                db.execute("UPDATE todos SET status='completed' WHERE done=1")
                db.execute("ALTER TABLE todos DROP COLUMN done")

            if "version" not in {r["name"] for r in db.execute("PRAGMA table_info(todos)")}:
                db.execute("ALTER TABLE todos ADD COLUMN version INTEGER NOT NULL DEFAULT 0")
            db.execute("""CREATE TABLE IF NOT EXISTS approvals(
                 run TEXT PRIMARY KEY REFERENCES runs(id), target INTEGER NOT NULL,
                 expected INTEGER NOT NULL, decision INTEGER)""")

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=2)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def rows(self, sql, *params):
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, params)]

    def execute(self, sql, *params):
        with self.connect(True) as db:
            db.execute(sql, params)
