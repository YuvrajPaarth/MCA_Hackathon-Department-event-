"""Read-only SQLite database connector and safe query execution engine."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from config import CONFIG, logger
from sql_validator import SQLValidationResult, validate_sql


class DatabaseError(Exception):
    """Raised when database connectivity or query execution fails safely."""


@dataclass(frozen=True)
class QueryExecutionResult:
    """Result container for executed read-only SQL queries."""

    sql: str
    dataframe: pd.DataFrame
    row_count: int
    total_fetched_before_cap: int
    truncated: bool
    execution_ms: float
    tables_accessed: tuple[str, ...]
    error: str | None = None


def build_readonly_uri(db_path: Path) -> str:
    """Build a strict SQLite URI forcing read-only mode."""
    resolved = db_path.resolve()
    return f"file:{resolved.as_posix()}?mode=ro"


def verify_database_file(db_path: Path | None = None) -> tuple[bool, str]:
    """Check whether the SQLite database exists, is readable, and has expected tables."""
    target = Path(db_path or CONFIG.db_path)
    if not target.exists():
        return False, f"Database file not found at {target.name}."
    if not target.is_file():
        return False, f"Database path {target.name} is not a valid file."

    try:
        with get_readonly_connection(target) as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
            found = {row[0] for row in rows}
            missing = [t for t in CONFIG.allowed_tables if t not in found]
            if missing:
                return False, f"Missing expected tables: {', '.join(missing)}"
        return True, f"Connected (read-only) • {len(CONFIG.allowed_tables)} tables verified"
    except sqlite3.Error as exc:
        logger.error("Database verification failed: %s", exc)
        return False, f"Database verification error: {exc}"


@contextmanager
def get_readonly_connection(
    db_path: Path | None = None,
    timeout_seconds: float | None = None,
) -> Iterator[sqlite3.Connection]:
    """Yield a strictly read-only SQLite connection with execution timeout guard."""
    target = Path(db_path or CONFIG.db_path)
    if not target.exists() or not target.is_file():
        raise DatabaseError(f"Database file is missing or invalid: {target.name}")

    uri = build_readonly_uri(target)
    timeout = timeout_seconds or CONFIG.sql_timeout_seconds
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=timeout, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        # Defense in depth: enable query_only pragma even on mode=ro connection.
        conn.execute("PRAGMA query_only = ON;")

        start = time.perf_counter()

        def _progress_handler() -> int:
            if (time.perf_counter() - start) > timeout:
                return 1  # Interrupt long-running query
            return 0

        conn.set_progress_handler(_progress_handler, 10000)
        yield conn
    except sqlite3.OperationalError as exc:
        raise DatabaseError(f"SQLite operational error: {exc}") from exc
    except sqlite3.DatabaseError as exc:
        raise DatabaseError(f"SQLite database error: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.set_progress_handler(None, 0)
            except sqlite3.Error:
                pass
            conn.close()


def execute_validated_sql(
    sql: str,
    db_path: Path | None = None,
    max_rows: int | None = None,
    allowed_tables: tuple[str, ...] | None = None,
) -> QueryExecutionResult:
    """Validate SQL strictly, execute read-only against SQLite, and return DataFrame."""
    validation: SQLValidationResult = validate_sql(
        sql, allowed_tables=allowed_tables or CONFIG.allowed_tables
    )
    if not validation.is_valid:
        logger.warning("Rejected SQL query: %s", validation.reason)
        raise DatabaseError(validation.reason)

    limit = max_rows or CONFIG.max_query_rows
    started = time.perf_counter()
    try:
        with get_readonly_connection(db_path=db_path) as conn:
            cursor = conn.execute(validation.normalized_sql)
            columns = [desc[0] for desc in (cursor.description or [])]
            rows = cursor.fetchmany(limit + 1)
            truncated = len(rows) > limit
            if truncated:
                rows = rows[:limit]
            df = pd.DataFrame([dict(zip(columns, r)) for r in rows], columns=columns)
    except DatabaseError:
        raise
    except sqlite3.Error as exc:
        logger.error("Query execution failed: %s", exc)
        raise DatabaseError(f"Query execution failed: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return QueryExecutionResult(
        sql=validation.normalized_sql,
        dataframe=df,
        row_count=len(df),
        total_fetched_before_cap=len(df) + (1 if truncated else 0),
        truncated=truncated,
        execution_ms=elapsed_ms,
        tables_accessed=validation.tables_accessed,
    )


def execute_internal_read(
    sql: str,
    params: tuple[Any, ...] = (),
    db_path: Path | None = None,
) -> pd.DataFrame:
    """Execute a parameterized, allowlisted SELECT used by the dashboard or explorer."""
    validation = validate_sql(sql, allowed_tables=CONFIG.allowed_tables)
    if not validation.is_valid:
        raise DatabaseError(f"Internal read blocked by the read-only validator: {validation.reason}")

    started = time.perf_counter()
    try:
        with get_readonly_connection(db_path=db_path) as conn:
            cursor = conn.execute(validation.normalized_sql, params)
            columns = [desc[0] for desc in (cursor.description or [])]
            rows = cursor.fetchall()
            df = pd.DataFrame([dict(zip(columns, r)) for r in rows], columns=columns)
            logger.debug(
                "Internal read completed in %.2fms (%d rows)",
                (time.perf_counter() - started) * 1000.0,
                len(df),
            )
            return df
    except sqlite3.Error as exc:
        logger.error("Internal database read failed: %s", exc)
        raise DatabaseError(f"Unable to read database: {exc}") from exc
