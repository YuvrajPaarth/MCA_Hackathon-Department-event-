"""Agent Activity Monitor displaying real execution trace and telemetry."""

from __future__ import annotations

import html
import streamlit as st

from agent import AgentRunResult


def render_agent_monitor() -> None:
    """Render live/latest autonomous agent execution steps and metrics."""
    st.markdown(
        """
        <div class="au-section-header">
            <h2>Autonomous Agent Activity Monitor</h2>
            <p>Real-time execution telemetry across all 10 reasoning, validation, database, and visualization stages.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    history: list[AgentRunResult] = st.session_state.get("query_history", [])
    if not history:
        st.info("No agent executions recorded in this session yet. Ask a question in **AI Intelligence** to inspect the live 10-step pipeline.")
        return

    options = [f"#{i + 1} [{r.timestamp}] {r.question[:75]}" for i, r in enumerate(reversed(history))]
    selected_label = st.selectbox("Select Agent Run to Inspect", options=options)
    rev_idx = options.index(selected_label)
    run: AgentRunResult = list(reversed(history))[rev_idx]

    # Top execution metrics
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Status", run.status.upper())
    m2.metric("Execution Time", f"{run.execution_ms:.2f} ms")
    m3.metric("Total Pipeline", f"{run.total_duration_ms:.0f} ms")
    m4.metric("Records Retrieved", f"{run.row_count}")
    provider_label = (
        "Grok (xAI)"
        if run.mode.startswith("Grok")
        else ("Groq LLM" if run.mode.startswith("Groq") else "Fallback")
    )
    m5.metric("Engine Mode", provider_label)

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    meta_col1, meta_col2 = st.columns(2)
    with meta_col1:
        tables_str = ", ".join(run.tables_accessed) if run.tables_accessed else "None"
        st.markdown(
            f"""
            <div class="au-glass-panel">
                <div class="au-panel-title">Execution Context</div>
                <p><strong>Question:</strong> {html.escape(run.question)}</p>
                <p><strong>Interpretation:</strong> {html.escape(run.interpretation)}</p>
                <p><strong>Tables Accessed:</strong> <code>{html.escape(tables_str)}</code></p>
                <p><strong>Mode:</strong> {html.escape(run.mode)}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with meta_col2:
        st.markdown('<div class="au-panel-title">Generated SQL</div>', unsafe_allow_html=True)
        if run.generated_sql:
            st.code(run.generated_sql, language="sql")
        else:
            st.caption("No SQL generated for this request.")
        if run.error_message:
            st.error(f"Error: {run.error_message}")

    st.markdown("### 10-Step Agent Execution Timeline")

    for step in run.trace_steps:
        badge_color = {
            "completed": "#38D399",
            "warning": "#FBBF24",
            "failed": "#F87171",
            "skipped": "#94A3B8",
        }.get(step.status, "#42B8FF")
        st.markdown(
            f"""
            <div class="au-trace-row" style="border-left: 4px solid {badge_color};">
                <div class="au-trace-header">
                    <span><strong>STEP {step.step_number} — {html.escape(step.stage_code)}</strong> • {html.escape(step.title)}</span>
                    <span class="au-pill" style="border-color: {badge_color}; color: {badge_color};">
                        {step.status.upper()} • {step.duration_ms:.2f} ms • {step.timestamp}
                    </span>
                </div>
                <div class="au-trace-detail">{html.escape(step.detail)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
