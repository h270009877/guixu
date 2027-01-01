# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""活知识账本：独立的 SQLite WAL 数据库与在线一致性快照。

原文、正文版本与附件永远留在归墟原有目录；这里只保存理解层（原子）、证据定位、
候选与决定、思想、问答反馈与成本。数据库不是全文索引缓存，备份时必须一致快照。
"""
import os
import sqlite3
import threading
from contextlib import contextmanager

SCHEMA_VERSION = "livingmind@3.0.0"


def _connect(path):
    con = sqlite3.connect(path, timeout=30.0, check_same_thread=False, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA foreign_keys=ON")
    return con


class MindStore:
    def __init__(self, core):
        self.core = core
        self.root = os.path.join(core.root, "活知识")
        os.makedirs(self.root, exist_ok=True)
        self.db_path = os.path.join(self.root, "mind.sqlite")
        self.lock = threading.RLock()
        self.conn = _connect(self.db_path)
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self._migrate()
        self.closed = False

    def _migrate(self):
        con = self.conn
        con.executescript("""
        BEGIN;
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY, value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS kv (
            key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sources (
            source_id TEXT PRIMARY KEY,
            item_id TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL DEFAULT '',
            locator TEXT NOT NULL DEFAULT '',
            library_id TEXT NOT NULL DEFAULT '',
            library_name TEXT NOT NULL DEFAULT '',
            library_mode TEXT NOT NULL DEFAULT 'standard',
            security_level TEXT NOT NULL DEFAULT 'public',
            protected INTEGER NOT NULL DEFAULT 0,
            flags_json TEXT NOT NULL DEFAULT '[]',
            tags_json TEXT NOT NULL DEFAULT '[]',
            version INTEGER NOT NULL DEFAULT 0,
            content_hash TEXT NOT NULL DEFAULT '',
            content_chars INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active',
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sources_item ON sources(item_id);
        CREATE INDEX IF NOT EXISTS idx_sources_status ON sources(status);
        CREATE TABLE IF NOT EXISTS source_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            change_kind TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            added_count INTEGER NOT NULL DEFAULT 0,
            removed_count INTEGER NOT NULL DEFAULT 0,
            atom_count INTEGER NOT NULL DEFAULT 0,
            title TEXT NOT NULL DEFAULT '',
            run_id TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_sv_source ON source_versions(source_id, id);
        CREATE TABLE IF NOT EXISTS atoms (
            atom_id TEXT PRIMARY KEY,
            text TEXT NOT NULL,
            normalized TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'claim',
            layer TEXT NOT NULL DEFAULT 'source',
            status TEXT NOT NULL DEFAULT 'active',
            merged_into TEXT,
            superseded_by TEXT,
            topic TEXT NOT NULL DEFAULT '',
            tags_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            stale_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_atoms_status ON atoms(status);
        CREATE INDEX IF NOT EXISTS idx_atoms_updated ON atoms(updated_at);
        CREATE TABLE IF NOT EXISTS atom_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            atom_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_version INTEGER NOT NULL DEFAULT 0,
            content_hash TEXT NOT NULL DEFAULT '',
            quote TEXT NOT NULL,
            char_start INTEGER NOT NULL DEFAULT 0,
            char_end INTEGER NOT NULL DEFAULT 0,
            heading TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            seen_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_as_atom ON atom_sources(atom_id, active);
        CREATE INDEX IF NOT EXISTS idx_as_source ON atom_sources(source_id, active);
        CREATE TABLE IF NOT EXISTS atom_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_atom TEXT NOT NULL,
            to_atom TEXT NOT NULL,
            relation TEXT NOT NULL DEFAULT 'related',
            reason TEXT NOT NULL DEFAULT '',
            similarity REAL NOT NULL DEFAULT 0,
            confidence REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'weak',
            origin TEXT NOT NULL DEFAULT 'rule',
            run_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(from_atom, to_atom, relation, origin)
        );
        CREATE INDEX IF NOT EXISTS idx_links_from ON atom_links(from_atom);
        CREATE INDEX IF NOT EXISTS idx_links_to ON atom_links(to_atom);
        CREATE TABLE IF NOT EXISTS candidates (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            risk TEXT NOT NULL DEFAULT 'medium',
            confidence REAL NOT NULL DEFAULT 0.5,
            status TEXT NOT NULL DEFAULT 'pending',
            target_type TEXT NOT NULL DEFAULT '',
            target_id TEXT NOT NULL DEFAULT '',
            related_id TEXT NOT NULL DEFAULT '',
            evidence_json TEXT NOT NULL DEFAULT '[]',
            before_json TEXT NOT NULL DEFAULT '{}',
            after_json TEXT NOT NULL DEFAULT '{}',
            fingerprint TEXT NOT NULL DEFAULT '',
            origin TEXT NOT NULL DEFAULT 'rule',
            run_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            decided_at TEXT,
            decided_by TEXT NOT NULL DEFAULT '',
            decision_reason TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_cand_status ON candidates(status, created_at);
        CREATE INDEX IF NOT EXISTS idx_cand_target ON candidates(target_id);
        CREATE TABLE IF NOT EXISTS decisions (
            id TEXT PRIMARY KEY,
            candidate_id TEXT NOT NULL,
            action TEXT NOT NULL,
            actor TEXT NOT NULL DEFAULT 'human',
            reason TEXT NOT NULL DEFAULT '',
            before_state TEXT NOT NULL DEFAULT '',
            undo_json TEXT NOT NULL DEFAULT '{}',
            undone INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            undone_at TEXT,
            run_id TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_dec_candidate ON decisions(candidate_id, created_at);
        CREATE TABLE IF NOT EXISTS thoughts (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL DEFAULT 'synthesis',
            title TEXT NOT NULL,
            one_sentence TEXT NOT NULL,
            premises_json TEXT NOT NULL DEFAULT '[]',
            reasoning_summary TEXT NOT NULL DEFAULT '',
            counterpoint TEXT NOT NULL DEFAULT '',
            open_question TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'new',
            bucket TEXT NOT NULL DEFAULT 'roaming',
            origin TEXT NOT NULL DEFAULT 'ai',
            model TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT '',
            prompt_version TEXT NOT NULL DEFAULT '',
            run_id TEXT NOT NULL DEFAULT '',
            source_ask_id TEXT NOT NULL DEFAULT '',
            feedback TEXT NOT NULL DEFAULT '',
            feedback_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_thought_status ON thoughts(status, created_at);
        CREATE TABLE IF NOT EXISTS ask_records (
            id TEXT PRIMARY KEY,
            question TEXT NOT NULL,
            mode TEXT NOT NULL DEFAULT 'local',
            answer TEXT NOT NULL DEFAULT '',
            citations_json TEXT NOT NULL DEFAULT '[]',
            atoms_json TEXT NOT NULL DEFAULT '[]',
            provider TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'ok',
            warning TEXT NOT NULL DEFAULT '',
            run_id TEXT NOT NULL DEFAULT '',
            tokens INTEGER NOT NULL DEFAULT 0,
            saved_thought_id TEXT NOT NULL DEFAULT '',
            feedback TEXT NOT NULL DEFAULT '',
            feedback_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ask_created ON ask_records(created_at);
        CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            mode TEXT NOT NULL DEFAULT '',
            trigger TEXT NOT NULL DEFAULT 'manual',
            status TEXT NOT NULL DEFAULT 'running',
            started_at TEXT NOT NULL,
            finished_at TEXT,
            stats_json TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_runs_kind ON runs(kind, started_at);
        CREATE TABLE IF NOT EXISTS ai_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day TEXT NOT NULL,
            ts TEXT NOT NULL,
            kind TEXT NOT NULL,
            run_id TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            estimated INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ok',
            chars INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_usage_day ON ai_usage(day);
        CREATE TABLE IF NOT EXISTS ai_cache (
            cache_key TEXT PRIMARY KEY,
            content TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            prompt_version TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            hits INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS episodes (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            ref_id TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            data_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        END;
        """)
        cur = con.execute("SELECT value FROM meta WHERE key='schema'")
        row = cur.fetchone()
        if row is None:
            con.execute("INSERT INTO meta(key,value) VALUES('schema',?)", (SCHEMA_VERSION,))
        elif row["value"] != SCHEMA_VERSION:
            # 结构只增不减；这一版未变更旧列语义，保留未来迁移入口。
            con.execute("UPDATE meta SET value=? WHERE key='schema'", (SCHEMA_VERSION,))

    @staticmethod
    def _is_readonly_error(exc):
        return isinstance(exc, sqlite3.OperationalError) and "readonly" in str(exc).lower()

    def _reopen(self):
        """只读锁存自愈（v0.30.2）：SQLite 的写连接一旦收到「readonly database」，
        会把这个连接的 pager 一直锁在只读状态（外部进程瞬态占用文件就会触发），
        之后所有写入都失败，直到重开连接。这里关掉旧连接、重新打开并恢复 PRAGMA。
        调用方必须已持有 self.lock，且不在事务中。"""
        try:
            self.conn.close()
        except sqlite3.Error:
            pass
        self.conn = _connect(self.db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        try:
            self.core.log("mind_store_reopen", "活知识数据库连接被锁存为只读，已自动重连恢复可写",
                          {"db": os.path.basename(self.db_path)})
        except Exception:  # noqa: BLE001
            pass

    @contextmanager
    def transaction(self):
        with self.lock:
            try:
                self.conn.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as e:
                if not self._is_readonly_error(e):
                    raise
                # 连接被锁存为只读：重开后重试一次（此时还没进入事务，重开是安全的）
                self._reopen()
                self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except Exception:
                try:
                    self.conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            else:
                self.conn.execute("COMMIT")

    def one(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args).fetchone()

    def all(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def run(self, sql, args=()):
        with self.lock:
            try:
                return self.conn.execute(sql, args)
            except sqlite3.OperationalError as e:
                if not self._is_readonly_error(e) or self.conn.in_transaction:
                    raise
                # 单条自动提交写被只读锁存挡住：重开连接后重试一次
                self._reopen()
                return self.conn.execute(sql, args)

    def scalar(self, sql, args=(), default=0):
        with self.lock:
            row = self.conn.execute(sql, args).fetchone()
        return default if row is None or row[0] is None else row[0]

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            self.conn.close()


def database_path(core):
    return os.path.join(core.root, "活知识", "mind.sqlite")


def snapshot_database(core, dest_path):
    """用 SQLite 在线备份 API 生成单文件一致快照；源库不存在时返回 None。

    不复制 -wal/-shm。备份期间允许其它连接继续读写，源数据库保持原状。
    """
    src_path = database_path(core)
    if not os.path.isfile(src_path):
        return None
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    src = _connect(src_path)
    dst = sqlite3.connect(dest_path, timeout=30.0)
    try:
        src.backup(dst)
        dst.commit()
        check = dst.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError("mind snapshot integrity_check failed")
    finally:
        dst.close()
        src.close()
    return dest_path
