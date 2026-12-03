"""SQL Query Inspector showing actual generated and executed queries."""

from __future__ import annotations

import json
import streamlit as st
import streamlit.components.v1 as components

from agent import AgentRunResult


def _copy_button(sql_text: str, button_id: str) -> None:
    """Render a clean client-side copy-to-clipboard button for the executed SQL."""
    escaped_js = json.dumps(sql_text)
    components.html(
        f"""
        <button id="{button_id}" onclick='
            navigator.clipboard.writeText({escaped_js}).then(() => {{
                const b = document.getElementById("{button_id}");
                b.innerText = "Copied SQL ✓";
                setTimeout(() => b.innerText = "Copy SQL", 1800);
            }});
        ' style="
            background: linear-gradient(135deg, #173054, #0F223D);
            color: #D8B66A;
            border: 1px solid rgba(216, 182, 106, 0.55);
            border-radius: 8px;
            padding: 8px 16px;
            font-family: Inter, Segoe UI, sans-serif;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
        ">Copy SQL</button>
        """,
        height=44,
    )


def render_sql_inspector() -> None:
    """Render SQL Query Inspector exclusively from real agent-generated SQL runs."""
    st.markdown(
        """
        <div class="au-section-header">
            <h2>SQL Query Inspector</h2>
            <p>Audit the exact SQLite SELECT statements generated, AST-validated, and executed by the autonomous agent.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    executed_runs: list[AgentRunResult] = [
        r for r in st.session_state.get("query_history", []) if r.generated_sql
    ]

    if not executed_runs:
        st.info("No SQL queries have been executed in this session yet. Submit a natural-language question in **AI Intelligence** first.")
        return

    labels = [f"#{i + 1} [{r.timestamp}] {r.question[:75]}" for i, r in enumerate(reversed(executed_runs))]
    choice = st.selectbox("Select Executed Query", options=labels)
    run = list(reversed(executed_runs))[labels.index(choice)]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Execution Status", run.status.upper())
    c2.metric("Execution Time", f"{run.execution_ms:.2f} ms")
    c3.metric("Retrieved Rows", f"{run.row_count}")
    c4.metric("Tables Involved", f"{len(run.tables_accessed)}")

    st.markdown(f"**Tables Involved:** {', '.join(f'`{t}`' for t in run.tables_accessed) or 'None'}")
    st.code(run.generated_sql, language="sql")
    _copy_button(run.generated_sql, button_id=f"copy_sql_{abs(hash(run.timestamp + run.generated_sql)) % 100000}")

    if run.error_message:
        st.error(f"Execution Error: {run.error_message}")

    st.markdown("### Actual Query Output")
    if run.dataframe.empty:
        st.info("Query returned 0 rows.")
    else:
        st.dataframe(run.dataframe, use_container_width=True, hide_index=True)
