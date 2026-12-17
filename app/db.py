"""SQLite 数据访问层与数据库结构。

MVP 目标是零配置启动，因此使用 SQLite；SQL 与仓储边界保持清晰，
生产环境可将同一组仓储替换为 PostgreSQL + SQLAlchemy/Alembic。
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mobile TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    avatar_color TEXT NOT NULL DEFAULT '#0E6B4F',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS families (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    creator_id INTEGER NOT NULL REFERENCES users(id),
    invite_token TEXT UNIQUE,
    invite_expires_at TEXT,
    default_visibility TEXT NOT NULL DEFAULT 'smart',
    dnd_start TEXT NOT NULL DEFAULT '22:00',
    dnd_end TEXT NOT NULL DEFAULT '08:00',
    notify_push INTEGER NOT NULL DEFAULT 1,
    notify_budget INTEGER NOT NULL DEFAULT 1,
    notify_repay INTEGER NOT NULL DEFAULT 1,
    notify_subscription INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS family_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'member',
    default_visibility TEXT NOT NULL DEFAULT 'smart',
    joined_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    owner_user_id INTEGER NOT NULL REFERENCES users(id),
    type TEXT NOT NULL,
    alias TEXT NOT NULL,
    tail_no TEXT,
    repayment_day INTEGER,
    bill_cents INTEGER NOT NULL DEFAULT 0,
    color TEXT NOT NULL DEFAULT '#1D5C48',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    icon TEXT NOT NULL,
    color TEXT NOT NULL,
    direction TEXT NOT NULL DEFAULT 'expense',
    sort INTEGER NOT NULL DEFAULT 0,
    parent_code TEXT
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    owner_user_id INTEGER NOT NULL REFERENCES users(id),
    account_id INTEGER REFERENCES accounts(id),
    category_id INTEGER REFERENCES categories(id),
    direction TEXT NOT NULL CHECK(direction IN ('expense', 'income')),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    txn_date TEXT NOT NULL,
    txn_time TEXT NOT NULL DEFAULT '12:00',
    merchant TEXT NOT NULL DEFAULT '',
    merchant_norm TEXT NOT NULL DEFAULT '',
    item TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'manual',
    visible_to_partner INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'active',
    dedup_hash TEXT NOT NULL,
    client_txn_id TEXT,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_txn_dedup ON transactions(family_id, dedup_hash);
CREATE UNIQUE INDEX IF NOT EXISTS ux_txn_client ON transactions(owner_user_id, client_txn_id)
    WHERE client_txn_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_txn_family_date ON transactions(family_id, txn_date);
CREATE INDEX IF NOT EXISTS ix_txn_owner_date ON transactions(owner_user_id, txn_date);
CREATE INDEX IF NOT EXISTS ix_txn_category ON transactions(category_id);

CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    category_id INTEGER NOT NULL DEFAULT 0,
    amount_cents INTEGER NOT NULL CHECK(amount_cents >= 0),
    updated_at TEXT NOT NULL,
    UNIQUE(family_id, month, category_id)
);

CREATE TABLE IF NOT EXISTS import_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    source TEXT NOT NULL,
    filename TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'parsed',
    total_cnt INTEGER NOT NULL DEFAULT 0,
    success_cnt INTEGER NOT NULL DEFAULT 0,
    fail_cnt INTEGER NOT NULL DEFAULT 0,
    client_batch_id TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(user_id, client_batch_id)
);

CREATE TABLE IF NOT EXISTS bill_raw_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
    payload_json TEXT NOT NULL,
    amount_cents INTEGER,
    direction TEXT,
    txn_date TEXT,
    merchant TEXT,
    item TEXT,
    category_id INTEGER,
    confidence REAL NOT NULL DEFAULT 0.5,
    dedup_hash TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    reason TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS merchant_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    merchant_norm TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    created_at TEXT NOT NULL,
    UNIQUE(user_id, merchant_norm)
);

CREATE TABLE IF NOT EXISTS counterparty_fingerprints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    norm_name TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'personal_qr',
    category_id INTEGER NOT NULL REFERENCES categories(id),
    source TEXT NOT NULL DEFAULT 'manual',
    hit_count INTEGER NOT NULL DEFAULT 1,
    override_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, fingerprint)
);

CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    owner_user_id INTEGER NOT NULL REFERENCES users(id),
    merchant TEXT NOT NULL,
    merchant_norm TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    cadence TEXT NOT NULL DEFAULT 'monthly',
    last_date TEXT,
    status TEXT NOT NULL DEFAULT 'candidate',
    source TEXT NOT NULL DEFAULT 'detected',
    created_at TEXT NOT NULL,
    UNIQUE(family_id, merchant_norm, amount_cents)
);

CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id),
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'normal',
    status TEXT NOT NULL DEFAULT 'pending',
    dedup_key TEXT NOT NULL,
    due_date TEXT,
    action_url TEXT,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    read_at TEXT,
    UNIQUE(family_id, dedup_key)
);
CREATE INDEX IF NOT EXISTS ix_reminders_family_status ON reminders(family_id, status);

CREATE TABLE IF NOT EXISTS query_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    family_id INTEGER NOT NULL,
    text_masked TEXT NOT NULL,
    intent TEXT,
    has_result INTEGER NOT NULL DEFAULT 1,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voice_parse_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    text_masked TEXT NOT NULL,
    slots_json TEXT NOT NULL,
    is_multi INTEGER NOT NULL DEFAULT 0,
    missing_json TEXT NOT NULL DEFAULT '[]',
    user_changed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    family_id INTEGER,
    action TEXT NOT NULL,
    object_type TEXT,
    object_id TEXT,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sms_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mobile TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sms_mobile_created ON sms_codes(mobile, created_at);

CREATE TABLE IF NOT EXISTS agent_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_agent_memories_user ON agent_memories(user_id, created_at);

CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    source_text TEXT NOT NULL,
    original_json TEXT NOT NULL,
    corrected_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_corrections_user ON corrections(user_id, family_id, created_at);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
