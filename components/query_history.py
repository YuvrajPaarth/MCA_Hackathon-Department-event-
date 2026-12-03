"""Session Query History viewer."""

from __future__ import annotations

import html
import pandas as pd
import streamlit as st

from agent import AgentRunResult


def render_query_history() -> None:
    """Render session query history and allow inspecting any prior query result."""
    st.markdown(
        """
        <div class="au-section-header">
            <h2>Session Query History</h2>
            <p>Review all natural-language requests, generated SQL queries, execution statuses, and retrieved outputs from this session.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    history: list[AgentRunResult] = st.session_state.get("query_history", [])
    if not history:
        st.info("Your session query history is empty. Ask questions in **AI Intelligence** to build your session log.")
        return

    summary_rows = [
        {
            "#": idx + 1,
            "Timestamp": item.timestamp,
            "Question": item.question,
            "Status": item.status.upper(),
            "Mode": item.mode,
            "Rows": item.row_count,
            "SQL Time (ms)": item.execution_ms,
        }
        for idx, item in enumerate(history)
    ]
    st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)

    labels = [f"#{i + 1} [{r.timestamp}] {r.question}" for i, r in enumerate(reversed(history))]
    selected_label = st.selectbox("Inspect Previous Query & Result", options=labels)
    selected_run = list(reversed(history))[labels.index(selected_label)]

    st.markdown(
        f"""
        <div class="au-glass-panel">
            <div class="au-panel-title">Query Snapshot • {html.escape(selected_run.timestamp)}</div>
            <p><strong>Question:</strong> {html.escape(selected_run.question)}</p>
            <p><strong>Interpretation:</strong> {html.escape(selected_run.interpretation)}</p>
            <p><strong>Status:</strong> {html.escape(selected_run.status.upper())} • <strong>Mode:</strong> {html.escape(selected_run.mode)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(selected_run.answer)

    if selected_run.generated_sql:
        st.markdown("**Generated SQL**")
        st.code(selected_run.generated_sql, language="sql")

    if selected_run.chart is not None:
        st.plotly_chart(selected_run.chart, use_container_width=True, key=f"hist_chart_{labels.index(selected_label)}")

    if not selected_run.dataframe.empty:
        st.markdown(f"**Retrieved Records ({len(selected_run.dataframe)})**")
        st.dataframe(selected_run.dataframe, use_container_width=True, hide_index=True)
