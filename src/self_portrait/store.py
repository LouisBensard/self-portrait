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
  created_at TEXT NOT NULL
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

    def close(self) -> None:
        self.db.close()

    def done_ids(self) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT id FROM calls WHERE error IS NULL")}

    def supersede(self, where: str, args: tuple, reason: str) -> int:
        """Move matching calls to superseded_calls (kept, never deleted) so a rerun asks again."""
        rows = self.db.execute(f"SELECT id FROM calls WHERE {where}", args).fetchall()
        self.db.execute(
            f"INSERT INTO superseded_calls SELECT *, ?, ? FROM calls WHERE {where}",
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

    def spent(self) -> float:
        a = self.db.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM calls").fetchone()[0]
        b = self.db.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM judgments").fetchone()[0]
        return float(a) + float(b)
