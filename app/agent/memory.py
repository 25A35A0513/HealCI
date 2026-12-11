import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Always resolve DB in project root unless overridden via MEMORY_DB_PATH
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = os.getenv("MEMORY_DB_PATH", str(PROJECT_ROOT / "incident_memory.db"))

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_EXC_RE = re.compile(r"^(?:E\s+)?([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception))\s*:\s*(.+)$")


def extract_error_signature(error_log: str) -> Tuple[str, str]:
    """
    Extract (error_type, normalized_signature) from a Python/pytest traceback.
    Example: ('AttributeError', "AttributeError: 'OrderItem' object has no attribute 'price'")
    """
    clean_log = _ANSI_RE.sub("", error_log or "")
    lines = [line.strip() for line in clean_log.splitlines() if line.strip()]

    for line in reversed(lines):
        match = _EXC_RE.match(line)
        if match:
            error_type = match.group(1)
            message = re.sub(r"\bline \d+\b", "line <N>", match.group(2).strip())
            message = re.sub(r"\s+", " ", message)
            return error_type, f"{error_type}: {message}"

    fallback = lines[-1][:200] if lines else "UnknownError"
    return "UnknownError", fallback


class IncidentMemory:
    """Lightweight SQLite store for verified CI/CD self-healing fixes."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = str(Path(db_path).resolve())
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    repo_name TEXT NOT NULL,
                    error_type TEXT NOT NULL,
                    error_signature TEXT NOT NULL,
                    target_file TEXT NOT NULL,
                    root_cause TEXT NOT NULL,
                    unified_diff TEXT NOT NULL,
                    patched_content TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    times_reused INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(repo_name, error_signature)
                )
                """
            )

    def find_exact_match(self, repo_name: str, error_log: str) -> Optional[Dict]:
        """Return a previously verified fix for the exact same repo and error signature."""
        _, signature = extract_error_signature(error_log)
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM incidents
                WHERE repo_name = ? AND error_signature = ?
                LIMIT 1
                """,
                (repo_name, signature),
            ).fetchone()
            return dict(row) if row else None

    def find_similar(
        self,
        repo_name: str,
        error_log: str,
        candidate_files: List[str],
        limit: int = 2,
    ) -> List[Dict]:
        """Return recent verified fixes sharing the same error_type or target_file."""
        error_type, signature = extract_error_signature(error_log)
        with self._connect() as conn:
            if candidate_files:
                placeholders = ",".join("?" for _ in candidate_files)
                query = f"""
                    SELECT * FROM incidents
                    WHERE repo_name = ?
                      AND error_signature != ?
                      AND (error_type = ? OR target_file IN ({placeholders}))
                    ORDER BY updated_at DESC
                    LIMIT ?
                """
                params = (repo_name, signature, error_type, *candidate_files, limit)
            else:
                query = """
                    SELECT * FROM incidents
                    WHERE repo_name = ?
                      AND error_signature != ?
                      AND error_type = ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                """
                params = (repo_name, signature, error_type, limit)

            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def record_fix(
        self,
        repo_name: str,
        error_log: str,
        target_file: str,
        root_cause: str,
        unified_diff: str,
        patched_content: str,
        confidence: float,
        reused: bool = False,
    ) -> None:
        """Save a verified fix or increment its reuse counter."""
        error_type, signature = extract_error_signature(error_log)
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id, times_reused FROM incidents WHERE repo_name = ? AND error_signature = ?",
                (repo_name, signature),
            ).fetchone()

            if existing:
                new_count = existing["times_reused"] + (1 if reused else 0)
                conn.execute(
                    """
                    UPDATE incidents
                    SET target_file = ?, root_cause = ?, unified_diff = ?,
                        patched_content = ?, confidence = ?, times_reused = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        target_file,
                        root_cause,
                        unified_diff,
                        patched_content,
                        confidence,
                        new_count,
                        now,
                        existing["id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO incidents (
                        repo_name, error_type, error_signature, target_file,
                        root_cause, unified_diff, patched_content, confidence,
                        times_reused, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        repo_name,
                        error_type,
                        signature,
                        target_file,
                        root_cause,
                        unified_diff,
                        patched_content,
                        confidence,
                        1 if reused else 0,
                        now,
                        now,
                    ),
                )

    def list_incidents(self, limit: int = 20) -> List[Dict]:
        """List stored incidents newest-first for the dashboard."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, repo_name, error_type, error_signature, target_file,
                       root_cause, confidence, times_reused, created_at, updated_at
                FROM incidents
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear(self) -> int:
        """Delete all stored incidents and return how many were removed."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM incidents")
            return cur.rowcount