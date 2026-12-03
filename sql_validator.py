"""AST-based SQL security validator ensuring strictly read-only allowlisted queries."""

from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from config import CONFIG

FORBIDDEN_KEYWORDS = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "REPLACE",
    "ATTACH",
    "DETACH",
    "PRAGMA",
    "VACUUM",
    "REINDEX",
    "TRUNCATE",
    "MERGE",
    "GRANT",
    "REVOKE",
    "EXEC",
    "EXECUTE",
    "CALL",
    "LOAD_EXTENSION",
)

FORBIDDEN_AST_TYPES = tuple(
    t
    for t in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Alter", None),
        getattr(exp, "Create", None),
        getattr(exp, "Command", None),
        getattr(exp, "Pragma", None),
        getattr(exp, "Attach", None),
        getattr(exp, "Detach", None),
        getattr(exp, "Transaction", None),
        getattr(exp, "Commit", None),
        getattr(exp, "Rollback", None),
        getattr(exp, "Merge", None),
        getattr(exp, "Set", None),
        getattr(exp, "Use", None),
        getattr(exp, "LoadData", None),
        getattr(exp, "Analyze", None),
    )
    if t is not None
)

ALLOWED_ROOT_TYPES = tuple(
    t
    for t in (
        getattr(exp, "Select", None),
        getattr(exp, "Union", None),
        getattr(exp, "Intersect", None),
        getattr(exp, "Except", None),
        getattr(exp, "Subquery", None),
    )
    if t is not None
)


@dataclass(frozen=True)
class SQLValidationResult:
    """Outcome of strict SQL security and schema validation."""

    is_valid: bool
    normalized_sql: str
    tables_accessed: tuple[str, ...]
    reason: str = "OK"


def _strip_sql_fences(raw_sql: str) -> str:
    """Remove optional markdown code fences around SQL."""
    cleaned = raw_sql.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:sql|sqlite)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _strip_comments_and_strings(sql_text: str) -> str:
    """Strip SQL string literals and comments for safe keyword boundary scanning."""
    no_block_comments = re.sub(r"/\*.*?\*/", " ", sql_text, flags=re.DOTALL)
    no_line_comments = re.sub(r"--[^\n]*", " ", no_block_comments)
    no_single_strings = re.sub(r"'(?:''|[^'])*'", " '' ", no_line_comments)
    no_double_strings = re.sub(r'"(?:""|[^"])*"', ' "" ', no_single_strings)
    return no_double_strings


def validate_sql(
    raw_sql: str,
    allowed_tables: tuple[str, ...] | None = None,
) -> SQLValidationResult:
    """Validate that SQL is a single read-only SELECT/CTE query over allowlisted tables."""
    if not raw_sql or not isinstance(raw_sql, str):
        return SQLValidationResult(False, "", (), "SQL query is empty.")

    cleaned = _strip_sql_fences(raw_sql)
    if not cleaned:
        return SQLValidationResult(False, "", (), "SQL query is empty.")

    # Reject obvious multi-statement injections (allow a single trailing semicolon only).
    body_without_trailing = cleaned.rstrip().rstrip(";").strip()
    if not body_without_trailing:
        return SQLValidationResult(False, "", (), "SQL query is empty.")

    stripped_for_scan = _strip_comments_and_strings(body_without_trailing)
    if ";" in stripped_for_scan:
        return SQLValidationResult(
            False, "", (), "Multiple SQL statements are prohibited for security."
        )

    for kw in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{kw}\b", stripped_for_scan, flags=re.IGNORECASE):
            return SQLValidationResult(
                False,
                "",
                (),
                f"Forbidden SQL operation '{kw}' detected. Only read-only SELECT queries are allowed.",
            )

    try:
        statements = sqlglot.parse(body_without_trailing, read="sqlite")
    except sqlglot.errors.ParseError as exc:
        return SQLValidationResult(False, "", (), f"SQL syntax error: {exc}")

    non_empty = [stmt for stmt in statements if stmt is not None]
    if len(non_empty) != 1:
        return SQLValidationResult(
            False,
            "",
            (),
            "Expected exactly one valid SELECT SQL statement.",
        )

    ast = non_empty[0]
    if not isinstance(ast, ALLOWED_ROOT_TYPES):
        return SQLValidationResult(
            False,
            "",
            (),
            f"Unsupported SQL statement type '{type(ast).__name__}'. Only SELECT queries are permitted.",
        )

    # Walk AST to block any nested forbidden nodes or dangerous functions.
    for node in ast.walk():
        if isinstance(node, FORBIDDEN_AST_TYPES):
            return SQLValidationResult(
                False,
                "",
                (),
                f"Forbidden SQL AST node '{type(node).__name__}' detected.",
            )
        if isinstance(node, exp.Anonymous):
            fn_name = (node.name or "").upper()
            if fn_name in {"LOAD_EXTENSION", "SQLITE_COMPILEOPTION_USED", "RANDOMBLOB"}:
                return SQLValidationResult(
                    False, "", (), f"Disallowed SQL function '{fn_name}'."
                )

    # Collect CTE names so they are not flagged as unknown tables.
    cte_names: set[str] = set()
    for cte in ast.find_all(exp.CTE):
        alias = cte.alias_or_name
        if alias:
            cte_names.add(alias.lower())

    allowlist = {t.lower() for t in (allowed_tables or CONFIG.allowed_tables)}
    referenced_tables: list[str] = []

    for table_node in ast.find_all(exp.Table):
        schema_name = (table_node.db or "").strip().lower()
        table_name = (table_node.name or "").strip().lower()
        if schema_name and schema_name not in {"main", ""}:
            return SQLValidationResult(
                False,
                "",
                (),
                f"Cross-database or schema-qualified table access ('{schema_name}.{table_name}') is disallowed.",
            )
        if not table_name:
            continue
        if table_name in cte_names:
            continue
        if table_name.startswith("sqlite_"):
            return SQLValidationResult(
                False,
                "",
                (),
                f"Access to internal system table '{table_name}' is disallowed.",
            )
        if table_name not in allowlist:
            return SQLValidationResult(
                False,
                "",
                (),
                f"Table '{table_name}' is not in the allowlisted university schema.",
            )
        if table_name not in referenced_tables:
            referenced_tables.append(table_name)

    if not referenced_tables:
        # Allow pure SELECT literal? Better require at least one table unless trivial expression;
        # actually, let's reject queries without university tables or allow? Wait:
        # If someone asks a DB question, it should query at least one table, or if someone sends SELECT 1, allow or reject?
        # Allowing SELECT over university tables only prevents arbitrary constant queries or allows harmless ones.
        # Requiring at least one allowlisted table keeps agent strictly grounded in DB.
        return SQLValidationResult(
            False,
            "",
            (),
            "Query must reference at least one allowlisted university database table.",
        )

    normalized_sql = ast.sql(dialect="sqlite")
    return SQLValidationResult(
        is_valid=True,
        normalized_sql=normalized_sql,
        tables_accessed=tuple(referenced_tables),
        reason="Validated as a single read-only SELECT query over allowlisted tables.",
    )
