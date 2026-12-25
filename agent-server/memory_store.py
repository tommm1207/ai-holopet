"""Thread-safe SQLite persistence for HoloPet state, memory, reminders, tasks, and audit logs."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class MemoryStore:
    """SQLite-backed storage replacing transient in-memory state."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS pet_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    size_level INTEGER NOT NULL DEFAULT 1,
                    fullness INTEGER NOT NULL DEFAULT 20,
                    hunger INTEGER NOT NULL DEFAULT 35,
                    stuck INTEGER NOT NULL DEFAULT 0,
                    mode INTEGER NOT NULL DEFAULT 0,
                    mood TEXT NOT NULL DEFAULT 'happy',
                    feeds_count INTEGER NOT NULL DEFAULT 0,
                    last_pc_cmd TEXT NOT NULL DEFAULT '',
                    last_caption TEXT NOT NULL DEFAULT '',
                    last_reply TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT '',
                    tool_calls_json TEXT NOT NULL DEFAULT '[]',
                    latency_ms REAL NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conv_session ON conversations(session_id, id);
                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT NOT NULL UNIQUE,
                    value TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    due_at REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS remote_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    command TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'queued',
                    result_text TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'remote',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    args_json TEXT NOT NULL DEFAULT '{}',
                    ok INTEGER NOT NULL DEFAULT 1,
                    summary TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS voice_profiles (
                    speaker_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL DEFAULT 'Owner',
                    backend TEXT NOT NULL DEFAULT 'acoustic_mfcc_f0',
                    sample_count INTEGER NOT NULL DEFAULT 1,
                    embedding_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )

    def save_pet_state(self, state: dict[str, Any]) -> None:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pet_state (
                    id, size_level, fullness, hunger, stuck, mode, mood,
                    feeds_count, last_pc_cmd, last_caption, last_reply, updated_at
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    size_level=excluded.size_level,
                    fullness=excluded.fullness,
                    hunger=excluded.hunger,
                    stuck=excluded.stuck,
                    mode=excluded.mode,
                    mood=excluded.mood,
                    feeds_count=excluded.feeds_count,
                    last_pc_cmd=excluded.last_pc_cmd,
                    last_caption=excluded.last_caption,
                    last_reply=excluded.last_reply,
                    updated_at=excluded.updated_at
                """,
                (
                    int(state.get("size_level", 1)),
                    int(state.get("fullness", 20)),
                    int(state.get("hunger", 35)),
                    1 if state.get("stuck") else 0,
                    int(state.get("mode", 0)),
                    str(state.get("mood", "happy")),
                    int(state.get("feeds_count", 0)),
                    str(state.get("last_pc_cmd", "")),
                    str(state.get("last_caption", "")),
                    str(state.get("last_reply", "")),
                    now,
                ),
            )

    def load_pet_state(self) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM pet_state WHERE id = 1").fetchone()
            if row is None:
                return None
            return {
                "size_level": row["size_level"],
                "fullness": row["fullness"],
                "hunger": row["hunger"],
                "stuck": bool(row["stuck"]),
                "mode": row["mode"],
                "mood": row["mood"],
                "feeds_count": row["feeds_count"],
                "last_pc_cmd": row["last_pc_cmd"],
                "last_caption": row["last_caption"],
                "last_reply": row["last_reply"],
                "updated_at": row["updated_at"],
            }

    def add_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        provider: str = "",
        tool_calls: list[dict[str, Any]] | None = None,
        latency_ms: float = 0.0,
    ) -> int:
        now = time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO conversations (session_id, role, content, provider, tool_calls_json, latency_ms, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    role,
                    content,
                    provider,
                    json.dumps(tool_calls or [], ensure_ascii=False),
                    float(latency_ms),
                    now,
                ),
            )
            return int(cur.lastrowid)

    def get_recent_turns(self, session_id: str = "default", limit: int = 12) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, role, content, provider, tool_calls_json, latency_ms, created_at
                FROM conversations
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, max(1, limit)),
            ).fetchall()
        items = [
            {
                "id": r["id"],
                "session_id": r["session_id"],
                "role": r["role"],
                "content": r["content"],
                "provider": r["provider"],
                "tool_calls": json.loads(r["tool_calls_json"] or "[]"),
                "latency_ms": r["latency_ms"],
                "created_at": r["created_at"],
            }
            for r in reversed(rows)
        ]
        return items

    def clear_session(self, session_id: str = "default") -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM conversations WHERE session_id = ?", (session_id,))

    def upsert_fact(self, key: str, value: str, category: str = "general") -> dict[str, Any]:
        clean_key = key.strip().lower().replace(" ", "_")[:80]
        clean_val = value.strip()
        clean_cat = (category.strip().lower() or "general")[:40]
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO facts (key, value, category, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value=excluded.value,
                    category=excluded.category,
                    updated_at=excluded.updated_at
                """,
                (clean_key, clean_val, clean_cat, now),
            )
        return {"key": clean_key, "value": clean_val, "category": clean_cat, "updated_at": now}

    def search_facts(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        tokens = [t.strip().lower() for t in query.split() if len(t.strip()) >= 2]
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT key, value, category, updated_at FROM facts ORDER BY updated_at DESC"
            ).fetchall()
        all_rows = [dict(r) for r in rows]
        if not tokens:
            return all_rows[:limit]
        matched = []
        for row in all_rows:
            hay = f"{row['key']} {row['value']} {row['category']}".lower()
            if any(tok in hay for tok in tokens):
                matched.append(row)
        return matched[:limit] if matched else all_rows[: min(limit, 5)]

    def list_facts(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT key, value, category, updated_at FROM facts ORDER BY updated_at DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [dict(r) for r in rows]

    def count_facts(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM facts").fetchone()
        return int(row["c"]) if row else 0

    def add_reminder(self, title: str, delay_seconds: float | None = None, due_at: float | None = None) -> dict[str, Any]:
        now = time.time()
        target_due = due_at if due_at is not None else now + max(1.0, float(delay_seconds or 60.0))
        clean_title = title.strip()[:200]
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (title, due_at, status, created_at) VALUES (?, ?, 'pending', ?)",
                (clean_title, target_due, now),
            )
            rid = int(cur.lastrowid)
        return {"id": rid, "title": clean_title, "due_at": target_due, "status": "pending", "created_at": now}

    def list_reminders(self, status: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM reminders WHERE status = ? ORDER BY due_at ASC LIMIT ?",
                    (status, max(1, limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM reminders ORDER BY due_at ASC LIMIT ?",
                    (max(1, limit),),
                ).fetchall()
        return [dict(r) for r in rows]

    def pop_due_reminders(self, now_ts: float | None = None) -> list[dict[str, Any]]:
        now = now_ts if now_ts is not None else time.time()
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE status = 'pending' AND due_at <= ? ORDER BY due_at ASC",
                (now,),
            ).fetchall()
            if not rows:
                return []
            ids = [r["id"] for r in rows]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"UPDATE reminders SET status = 'done' WHERE id IN ({placeholders})", ids)
        return [{**dict(r), "status": "done"} for r in rows]

    def enqueue_remote_task(
        self,
        command: str,
        payload: dict[str, Any] | None = None,
        source: str = "remote",
    ) -> dict[str, Any]:
        now = time.time()
        payload_json = json.dumps(payload or {}, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO remote_tasks (command, payload_json, status, result_text, source, created_at, updated_at)
                VALUES (?, ?, 'queued', '', ?, ?, ?)
                """,
                (command.strip(), payload_json, source, now, now),
            )
            tid = int(cur.lastrowid)
        return {
            "id": tid,
            "command": command.strip(),
            "payload": payload or {},
            "status": "queued",
            "result_text": "",
            "source": source,
            "created_at": now,
            "updated_at": now,
        }

    def claim_next_remote_task(self, task_id: int | None = None) -> dict[str, Any] | None:
        """Move one queued task to `running` and return it: the oldest one, or exactly `task_id`.

        Callers that just enqueued a task pass its id, so they never run (and report the result of)
        an older task that happened to be waiting in the queue.
        """
        now = time.time()
        with self._lock, self._connect() as conn:
            if task_id is None:
                row = conn.execute(
                    "SELECT * FROM remote_tasks WHERE status = 'queued' ORDER BY id ASC LIMIT 1"
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM remote_tasks WHERE status = 'queued' AND id = ?",
                    (int(task_id),),
                ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE remote_tasks SET status = 'running', updated_at = ? WHERE id = ?",
                (now, row["id"]),
            )
        return {
            "id": row["id"],
            "command": row["command"],
            "payload": json.loads(row["payload_json"] or "{}"),
            "status": "running",
            "result_text": row["result_text"],
            "source": row["source"],
            "created_at": row["created_at"],
            "updated_at": now,
        }

    def complete_remote_task(self, task_id: int, ok: bool, result_text: str) -> None:
        now = time.time()
        status = "done" if ok else "failed"
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE remote_tasks SET status = ?, result_text = ?, updated_at = ? WHERE id = ?",
                (status, result_text[:2000], now, task_id),
            )

    def fail_interrupted_remote_tasks(self, reason: str = "Bị gián đoạn: server khởi động lại khi task đang chạy") -> int:
        """Close tasks left in `running` by a previous process (crash/restart); returns how many.

        They are marked failed, not re-queued: a half-run task (app launch, chat) must not run twice.
        """
        now = time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE remote_tasks SET status = 'failed', result_text = ?, updated_at = ? WHERE status = 'running'",
                (reason[:2000], now),
            )
            return int(cur.rowcount or 0)

    def list_remote_tasks(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM remote_tasks ORDER BY id DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "command": r["command"],
                "payload": json.loads(r["payload_json"] or "{}"),
                "status": r["status"],
                "result_text": r["result_text"],
                "source": r["source"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def log_audit(
        self,
        actor: str,
        tool_name: str,
        args: dict[str, Any] | None = None,
        ok: bool = True,
        summary: str = "",
    ) -> int:
        now = time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO audit_log (actor, tool_name, args_json, ok, summary, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (actor, tool_name, json.dumps(args or {}, ensure_ascii=False), 1 if ok else 0, summary[:500], now),
            )
            return int(cur.lastrowid)

    def list_audit(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "actor": r["actor"],
                "tool_name": r["tool_name"],
                "args": json.loads(r["args_json"] or "{}"),
                "ok": bool(r["ok"]),
                "summary": r["summary"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def save_voice_profile(
        self,
        embedding: list[float],
        speaker_id: str = "owner",
        display_name: str = "Owner",
        backend: str = "acoustic_mfcc_f0",
        sample_count: int = 1,
    ) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO voice_profiles (speaker_id, display_name, backend, sample_count, embedding_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(speaker_id) DO UPDATE SET
                    display_name=excluded.display_name,
                    backend=excluded.backend,
                    sample_count=excluded.sample_count,
                    embedding_json=excluded.embedding_json,
                    updated_at=excluded.updated_at
                """,
                (speaker_id, display_name, backend, int(sample_count), json.dumps(embedding), now),
            )
        return {
            "speaker_id": speaker_id,
            "display_name": display_name,
            "backend": backend,
            "sample_count": int(sample_count),
            "embedding": embedding,
            "updated_at": now,
        }

    def get_voice_profile(self, speaker_id: str = "owner") -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM voice_profiles WHERE speaker_id = ?",
                (speaker_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "speaker_id": row["speaker_id"],
            "display_name": row["display_name"],
            "backend": row["backend"],
            "sample_count": int(row["sample_count"]),
            "embedding": json.loads(row["embedding_json"] or "[]"),
            "updated_at": float(row["updated_at"]),
        }

    def delete_voice_profile(self, speaker_id: str = "owner") -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM voice_profiles WHERE speaker_id = ?", (speaker_id,))
            return cur.rowcount > 0
