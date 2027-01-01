# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""MCP 运营台账（与知识正文分离的 SQLite/WAL 数据库）。"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time


SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profiles (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
  scopes_json TEXT NOT NULL, library_ids_json TEXT NOT NULL,
  default_library_id TEXT, max_security TEXT NOT NULL DEFAULT 'internal',
  enabled INTEGER NOT NULL DEFAULT 1, expires_at TEXT, rate_limit INTEGER NOT NULL DEFAULT 120,
  created_at TEXT NOT NULL, last_used_at TEXT
);
CREATE TABLE IF NOT EXISTS idempotency (
  profile_id TEXT NOT NULL, idem_key TEXT NOT NULL, operation TEXT NOT NULL,
  request_hash TEXT NOT NULL, status TEXT NOT NULL,
  result_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY(profile_id, idem_key)
);
CREATE TABLE IF NOT EXISTS intake_jobs (
  id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL, content_hash TEXT NOT NULL,
  library_id TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL,
  payload_json TEXT NOT NULL, result_item_ids_json TEXT NOT NULL DEFAULT '[]',
  error_code TEXT, error_message TEXT, retryable INTEGER NOT NULL DEFAULT 0,
  attempt INTEGER NOT NULL DEFAULT 0, duplicate_of TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT,
  UNIQUE(profile_id, idempotency_key)
);
CREATE TABLE IF NOT EXISTS agents (
  agent_id TEXT PRIMARY KEY, config_json TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_tasks (
  id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, agent_id TEXT NOT NULL,
  task_type TEXT NOT NULL, idempotency_key TEXT NOT NULL, request_hash TEXT NOT NULL,
  objective TEXT NOT NULL, input_item_ids_json TEXT NOT NULL DEFAULT '[]',
  parameters_json TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL,
  attempt INTEGER NOT NULL DEFAULT 0, max_retries INTEGER NOT NULL DEFAULT 0,
  error_code TEXT, error_message TEXT, retryable INTEGER NOT NULL DEFAULT 0,
  result_json TEXT, result_item_ids_json TEXT NOT NULL DEFAULT '[]',
  trace_id TEXT NOT NULL, cancel_requested INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
  next_attempt_at TEXT, lease_until TEXT,
  UNIQUE(profile_id, idempotency_key)
);
CREATE TABLE IF NOT EXISTS agent_results (
  id TEXT PRIMARY KEY, task_id TEXT NOT NULL UNIQUE, agent_id TEXT NOT NULL,
  attempt INTEGER NOT NULL, content_hash TEXT NOT NULL, result_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, profile_id TEXT,
  operation TEXT NOT NULL, args_summary TEXT, result_code TEXT, http_status INTEGER,
  duration_ms INTEGER, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_intake_content ON intake_jobs(profile_id, library_id, content_hash, status);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON agent_tasks(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit(created_at);
CREATE TABLE IF NOT EXISTS oauth_clients (
  client_id TEXT PRIMARY KEY, client_name TEXT NOT NULL, redirect_uris_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS oauth_codes (
  code_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL, profile_id TEXT NOT NULL,
  redirect_uri TEXT NOT NULL, scope TEXT NOT NULL, code_challenge TEXT NOT NULL,
  expires_at INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS oauth_refresh (
  token_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL, profile_id TEXT NOT NULL,
  scope TEXT NOT NULL, expires_at INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL
);
"""


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime())


def now_ts():
    return int(time.time())


def json_dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def json_load(value, default=None):
    try:
        return json.loads(value) if value else default
    except (TypeError, ValueError):
        return default


def token_hash(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def new_secret(prefix):
    return prefix + secrets.token_urlsafe(32)


class OpsStore:
    """单进程内共享一个连接并由 RLock 串行化；WAL 允许独立诊断只读连接。"""

    def __init__(self, data_root):
        self.dir = os.path.join(os.path.abspath(data_root), "mcp")
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "ops.sqlite")
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, timeout=8, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=8000")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA synchronous=NORMAL")
        with self.lock:
            self.db.executescript(SCHEMA)
            if not self.get_meta("schema_version"):
                self.set_meta("schema_version", str(SCHEMA_VERSION))

    def close(self):
        with self.lock:
            try:
                self.db.close()
            except Exception:
                pass

    def get_meta(self, key):
        with self.lock:
            row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return row["value"] if row else None

    def set_meta(self, key, value):
        with self.lock:
            self.db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (key, str(value)))

    def bootstrap_admin_token(self):
        """首次调用生成只显示一次的 owner 管理令牌；之后仅能核验其哈希。"""
        with self.lock:
            if self.get_meta("admin_token_hash"):
                return None
            token = new_secret("gxa_")
            self.set_meta("admin_token_hash", token_hash(token))
            return token

    def verify_admin(self, token):
        if not token or not isinstance(token, str):
            return False
        expected = self.get_meta("admin_token_hash") or ""
        return bool(expected) and secrets.compare_digest(expected, token_hash(token))

    def query(self, sql, params=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        with self.lock:
            row = self.db.execute(sql, params).fetchone()
            return dict(row) if row else None

    def run(self, sql, params=()):
        with self.lock:
            cur = self.db.execute(sql, params)
            return cur.rowcount

    def transaction(self):
        return _Transaction(self)

    def audit(self, request_id, profile_id, operation, args_summary="", result_code="ok", http_status=200, duration_ms=0):
        # 只记录参数形状/键名与长度，不把正文、令牌或秘密写进审计摘要。
        self.run("INSERT INTO audit(request_id,profile_id,operation,args_summary,result_code,http_status,duration_ms,created_at)"
                 " VALUES(?,?,?,?,?,?,?,?)",
                 (request_id, profile_id, operation, str(args_summary)[:1000], result_code, http_status, int(duration_ms), now_iso()))


class _Transaction:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        self.store.lock.acquire()
        self.store.db.execute("BEGIN IMMEDIATE")
        return self.store.db

    def __exit__(self, exc_type, exc, tb):
        try:
            self.store.db.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.store.lock.release()
        return False
