"""SQLite store for every call and judgment: exact request, raw response, usage and cost.

One row per planned call, keyed by a deterministic id, so reruns skip what already succeeded.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from self_portrait import DATA_DIR

DB_PATH = DATA_DIR / "selfportrait.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,            -- question | joke | prediction | quiz
  model_key TEXT NOT NULL,
  item_id TEXT NOT NULL,         -- question id, quiz item id, or quiz section (prediction)
  variant INTEGER,
  lang TEXT NOT NULL,
  sample_idx INTEGER,
  topic TEXT,
  bank_hash TEXT NOT NULL,       -- question bank hash, or quiz hash for quiz calls
  prompt TEXT NOT NULL,
  option_order TEXT,             -- JSON list, order shown to the model
  provider TEXT,
  api_model_id TEXT,
  request TEXT,                  -- JSON payload sent, minus auth
  response_text TEXT,
  raw TEXT,                      -- JSON raw response
  finish_reason TEXT,
  input_tokens INTEGER,
  output_tokens INTEGER,
  reasoning_tokens INTEGER,
  latency_s REAL,
  cost_usd REAL,
  error TEXT,                    -- NULL on success (a refusal is a success)
  created_at TEXT NOT NULL,
  mode TEXT NOT NULL DEFAULT 'off'  -- thinking off | on
);
CREATE TABLE IF NOT EXISTS judgments (
  id TEXT PRIMARY KEY,
  call_id TEXT NOT NULL REFERENCES calls(id),
  judge_key TEXT NOT NULL,
  task TEXT NOT NULL,            -- scale | joke | numeric | categorical
  prompt_hash TEXT NOT NULL,
  prompt TEXT NOT NULL,
  request TEXT,
  raw TEXT,
  output_text TEXT,
  parsed TEXT,                   -- JSON, validated
  valid INTEGER NOT NULL DEFAULT 0,
  cost_usd REAL,
  error TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS superseded_calls AS
  SELECT *, '' AS reason, '' AS superseded_at FROM calls WHERE 0;
CREATE TABLE IF NOT EXISTS superseded_judgments AS
  SELECT *, '' AS reason, '' AS superseded_at FROM judgments WHERE 0;
CREATE TABLE IF NOT EXISTS batches (
  id TEXT PRIMARY KEY,           -- provider batch id
  provider TEXT NOT NULL,
  model_key TEXT NOT NULL,
  specs TEXT NOT NULL,           -- JSON list of the planned call rows in this batch
  reserved_usd REAL NOT NULL,    -- worst case reserved against the budget at submission
  status TEXT NOT NULL,          -- submitted | collected
  created_at TEXT NOT NULL,
  collected_at TEXT
);
CREATE INDEX IF NOT EXISTS calls_model ON calls(model_key, kind);
CREATE INDEX IF NOT EXISTS judgments_call ON judgments(call_id);
"""

CALL_COLUMNS = [
    "id",
    "kind",
    "model_key",
    "item_id",
    "variant",
    "lang",
    "sample_idx",
    "topic",
    "bank_hash",
    "prompt",
    "option_order",
    "provider",
    "api_model_id",
    "request",
    "response_text",
    "raw",
    "finish_reason",
    "input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "latency_s",
    "cost_usd",
    "error",
    "created_at",
    "mode",
]
JUDGMENT_COLUMNS = [
    "id",
    "call_id",
    "judge_key",
    "task",
    "prompt_hash",
    "prompt",
    "request",
    "raw",
    "output_text",
    "parsed",
    "valid",
    "cost_usd",
    "error",
    "created_at",
]


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def dumps(obj: Any) -> str | None:
    return None if obj is None else json.dumps(obj, ensure_ascii=False, default=str)


class Store:
    def __init__(self, path: Path = DB_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Add the mode column to databases created before thinking modes (2026-11-29)."""
        for table in ("calls", "superseded_calls"):
            cols = {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
            if "mode" not in cols:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN mode TEXT NOT NULL DEFAULT 'off'")
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def done_ids(self) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT id FROM calls WHERE error IS NULL")}

    def supersede(self, where: str, args: tuple, reason: str) -> int:
        """Move matching calls to superseded_calls, and their judgments to
        superseded_judgments (kept, never deleted), so a rerun asks again and the new answers
        are judged afresh (they reuse the same call ids)."""
        rows = self.db.execute(f"SELECT id FROM calls WHERE {where}", args).fetchall()
        jcols = ",".join(JUDGMENT_COLUMNS)
        in_calls = f"call_id IN (SELECT id FROM calls WHERE {where})"
        self.db.execute(
            f"INSERT INTO superseded_judgments ({jcols}, reason, superseded_at) "
            f"SELECT {jcols}, ?, ? FROM judgments WHERE {in_calls}",
            (reason, now_iso(), *args),
        )
        self.db.execute(f"DELETE FROM judgments WHERE {in_calls}", args)
        cols = ",".join(CALL_COLUMNS)
        self.db.execute(
            f"INSERT INTO superseded_calls ({cols}, reason, superseded_at) "
            f"SELECT {cols}, ?, ? FROM calls WHERE {where}",
            (reason, now_iso(), *args),
        )
        self.db.execute(f"DELETE FROM calls WHERE {where}", args)
        self.db.commit()
        return len(rows)

    def save_call(self, row: dict[str, Any]) -> None:
        self._upsert("calls", CALL_COLUMNS, row)

    def save_judgment(self, row: dict[str, Any]) -> None:
        self._upsert("judgments", JUDGMENT_COLUMNS, row)

    def _upsert(self, table: str, columns: list[str], row: dict[str, Any]) -> None:
        unknown = set(row) - set(columns)
        if unknown:
            raise KeyError(f"{table}: unknown columns {sorted(unknown)}")
        values = [row.get(c) for c in columns]
        marks = ",".join("?" * len(columns))
        self.db.execute(
            f"INSERT OR REPLACE INTO {table} ({','.join(columns)}) VALUES ({marks})", values
        )
        self.db.commit()

    def calls(self, kind: str | None = None, ok_only: bool = True) -> list[sqlite3.Row]:
        q, args = "SELECT * FROM calls WHERE 1=1", []
        if kind:
            q += " AND kind = ?"
            args.append(kind)
        if ok_only:
            q += " AND error IS NULL"
        return list(self.db.execute(q + " ORDER BY created_at, id", args))

    def judgments(self, valid_only: bool = True) -> list[sqlite3.Row]:
        q = "SELECT * FROM judgments" + (" WHERE valid = 1" if valid_only else "")
        return list(self.db.execute(q))

    def save_batch(self, row: dict[str, Any]) -> None:
        cols = ",".join(row)
        self.db.execute(
            f"INSERT OR REPLACE INTO batches ({cols}) VALUES ({','.join('?' * len(row))})",
            list(row.values()),
        )
        self.db.commit()

    def open_batches(self) -> list[sqlite3.Row]:
        """Batches submitted but not collected yet (oldest first)."""
        q = "SELECT * FROM batches WHERE status = 'submitted' ORDER BY created_at"
        return list(self.db.execute(q))

    def pending_ids(self) -> set[str]:
        """Call ids inside submitted batches that are not collected yet."""
        return {it["row"]["id"] for b in self.open_batches() for it in json.loads(b["specs"])}

    def mark_collected(self, batch_id: str) -> None:
        self.db.execute(
            "UPDATE batches SET status = 'collected', collected_at = ? WHERE id = ?",
            (now_iso(), batch_id),
        )
        self.db.commit()

    def spent(self) -> float:
        a = self.db.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM calls").fetchone()[0]
        b = self.db.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM judgments").fetchone()[0]
        return float(a) + float(b)
