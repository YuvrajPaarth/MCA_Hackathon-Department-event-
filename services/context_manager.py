"""Session-based conversation memory and follow-up context tracker."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConversationTurn:
    """Single user -> agent interaction stored for follow-up grounding."""

    question: str
    interpretation: str
    sql: str
    tables_accessed: tuple[str, ...]
    row_count: int
    student_ids: tuple[str, ...] = ()
    course_ids: tuple[str, ...] = ()
    departments: tuple[str, ...] = ()
    admission_years: tuple[int, ...] = ()
    answer_summary: str = ""
    columns: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


class ContextManager:
    """Manages bounded conversational memory without leaking secrets or fabricating state."""

    def __init__(self, max_turns: int = 8) -> None:
        self.max_turns = max_turns
        self.turns: list[ConversationTurn] = []

    def add_turn(self, turn: ConversationTurn) -> None:
        """Append a completed interaction turn and prune old turns beyond limit."""
        self.turns.append(turn)
        if len(self.turns) > self.max_turns:
            self.turns = self.turns[-self.max_turns :]

    def clear(self) -> None:
        """Reset conversation memory."""
        self.turns.clear()

    @property
    def last_turn(self) -> ConversationTurn | None:
        """Return the most recent turn if available."""
        return self.turns[-1] if self.turns else None

    def is_followup(self, question: str) -> bool:
        """Heuristic check for pronouns/references pointing to prior results."""
        if not self.turns:
            return False
        q = question.lower().strip()
        # Do not treat ordinary modifiers such as “only names” or “only MCA
        # students” as follow-ups. They are new intents unless the user uses an
        # explicit reference to the previous result.
        followup_patterns = (
            r"\bthem\b",
            r"\bthose\b",
            r"\bthese\b",
            r"\bthey\b",
            r"\btheir\b",
            r"\bthat\s+department\b",
            r"\bthat\s+course\b",
            r"\bamong\s+them\b",
            r"\bout\s+of\s+those\b",
            r"\bwhich\s+of\s+them\b",
            r"\bfilter\s+them\b",
            r"\bwhat\s+about\s+(?:them|those|these)\b",
            r"\bhow\s+many\s+of\s+them\b",
            r"\bsort\s+them\b",
            r"\btop\s+\d+\s+of\s+(?:them|those|these)\b",
        )
        return any(re.search(pattern, q) for pattern in followup_patterns)

    def format_context_for_llm(self) -> str:
        """Format recent turns concisely for LLM prompt grounding."""
        if not self.turns:
            return "No prior conversation history in this session."

        lines = ["RECENT CONVERSATION CONTEXT (oldest to newest):"]
        for idx, t in enumerate(self.turns[-4:], start=1):
            lines.append(f"Turn {idx}:")
            lines.append(f"  User Question: {t.question}")
            lines.append(f"  Interpretation: {t.interpretation}")
            lines.append(f"  SQL Executed: {t.sql}")
            lines.append(f"  Retrieved Rows: {t.row_count} | Columns: {', '.join(t.columns)}")
            if t.student_ids:
                sample_ids = ", ".join(t.student_ids[:15])
                suffix = f" (+{len(t.student_ids) - 15} more)" if len(t.student_ids) > 15 else ""
                lines.append(f"  Retrieved student_ids: {sample_ids}{suffix}")
            if t.departments:
                lines.append(f"  Departments in result: {', '.join(t.departments)}")
            if t.admission_years:
                lines.append(
                    "  Admission years in result: "
                    + ", ".join(str(year) for year in t.admission_years)
                )
            if t.answer_summary:
                lines.append(f"  Summary: {t.answer_summary[:300]}")
        return "\n".join(lines)
