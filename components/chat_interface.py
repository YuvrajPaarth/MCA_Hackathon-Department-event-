"""AI Intelligence Workspace: natural-language chat with live 10-step agent trace."""

from __future__ import annotations

import html
import streamlit as st

from agent import AgentRunResult, AgentTraceStep, AutonomousUniversityAgent
from config import CONFIG

EXAMPLE_QUESTIONS = [
    "How many students are enrolled in each department?",
    "Which department has the highest number of students?",
    "Show students whose attendance is below 75%.",
    "Which students have outstanding fee balances?",
    "What is the average examination mark for each department?",
    "Find students who have low attendance and low academic performance.",
    "Which courses have the highest average examination marks?",
    "Compare student performance across departments.",
    "Show the total fees, amount paid and pending balance for students.",
    "Which faculty members handle the courses in the MCA department?",
]


def _render_result_card(res: AgentRunResult, msg_index: int) -> None:
    """Render AI response, SQL preview, visualization, and tabular results."""
    status_badge = {
        "completed": ("VERIFIED", "#38D399"),
        "general": ("GROK ANSWER", "#A78BFA"),
        "clarification": ("CLARIFICATION", "#FBBF24"),
        "unsupported": ("OUT OF SCOPE", "#F472B6"),
        "error": ("ERROR", "#F87171"),
    }.get(res.status, ("INFO", "#42B8FF"))

    st.markdown(
        f"""
        <div class="au-chat-ai">
            <div class="au-chat-meta">
                <span><strong>Autonomous Intelligence Agent</strong> • {html.escape(res.mode)}</span>
                <span class="au-pill" style="border-color: {status_badge[1]}; color: {status_badge[1]};">{status_badge[0]} • {res.total_duration_ms:.0f} ms</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(res.answer)

    if res.generated_sql:
        with st.expander(
            f"Executed SQL & Telemetry ({res.row_count} rows • {res.execution_ms:.2f} ms • Tables: {', '.join(res.tables_accessed) or 'N/A'})",
            expanded=False,
        ):
            st.code(res.generated_sql, language="sql")

    if res.chart is not None:
        st.plotly_chart(res.chart, use_container_width=True, key=f"chat_chart_{msg_index}")

    if not res.dataframe.empty:
        with st.expander(f"Retrieved Database Records ({len(res.dataframe)} rows)", expanded=len(res.dataframe) <= 15):
            st.dataframe(res.dataframe, use_container_width=True, hide_index=True)
            csv_bytes = res.dataframe.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="Download Result CSV",
                data=csv_bytes,
                file_name=f"alliance_query_{msg_index + 1}.csv",
                mime="text/csv",
                key=f"dl_csv_{msg_index}",
            )


def render_chat_interface(db_ok: bool) -> None:
    """Render the main AI Intelligence natural-language workspace."""
    st.markdown(
        """
        <div class="au-section-header">
            <h2>AI Intelligence Workspace</h2>
            <p>Ask complex questions in plain English. The autonomous agent plans, validates, executes read-only SQLite queries, and synthesizes insights.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not CONFIG.has_llm_provider:
        st.info(
            "**Fallback Mode Active:** no `XAI_API_KEY`/`GROK_API_KEY` or `GROQ_API_KEY` is configured in `.env`. "
            "Questions are handled by the local schema-aware NL-to-SQL engine against the real SQLite database. "
            "Add `XAI_API_KEY` to enable Grok, including general questions, or `GROQ_API_KEY` for Groq database reasoning."
        )

    if not db_ok:
        st.error("Database connection unavailable. Cannot run AI queries.")
        return

    # Quick example suggestions
    with st.expander("Example Questions (Click any prompt to run)", expanded=len(st.session_state.chat_history) == 0):
        cols = st.columns(2)
        for idx, example in enumerate(EXAMPLE_QUESTIONS):
            col = cols[idx % 2]
            if col.button(example, key=f"ex_q_{idx}", use_container_width=True):
                st.session_state.pending_prompt = example

    # Controls bar
    ctrl_col1, ctrl_col2 = st.columns([4, 1])
    with ctrl_col1:
        if st.session_state.context_manager.last_turn is not None:
            st.caption(
                f"Context Memory Active ({len(st.session_state.context_manager.turns)} turn(s)) — "
                "Follow-up tip: try *'Which of them belong to MCA?'* or *'How many of them have pending fees?'*"
            )
    with ctrl_col2:
        if st.button("Clear Conversation", use_container_width=True):
            st.session_state.chat_history = []
            st.session_state.context_manager.clear()
            st.rerun()

    # Render conversation history
    for idx, entry in enumerate(st.session_state.chat_history):
        st.markdown(
            f"""
            <div class="au-chat-user">
                <div class="au-chat-meta"><span><strong>You</strong> • {html.escape(entry.timestamp)}</span></div>
                <div>{html.escape(entry.question)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        _render_result_card(entry, idx)
        st.markdown("<hr class='au-divider'/>", unsafe_allow_html=True)

    # Query input form
    with st.form("ai_query_form", clear_on_submit=True):
        user_question = st.text_area(
            "Ask Alliance University Intelligence",
            placeholder="e.g., Find students who have low attendance and low academic performance, or follow up on the previous answer...",
            height=95,
            label_visibility="collapsed",
        )
        btn_col1, btn_col2 = st.columns([5, 1])
        with btn_col2:
            submitted = st.form_submit_button("Send Query", type="primary", use_container_width=True)

    prompt_to_run = None
    if submitted and user_question.strip():
        prompt_to_run = user_question.strip()
    elif st.session_state.get("pending_prompt"):
        prompt_to_run = st.session_state.pop("pending_prompt")

    if prompt_to_run:
        st.markdown(
            f"""
            <div class="au-chat-user">
                <div class="au-chat-meta"><span><strong>You</strong> • Executing now</span></div>
                <div>{html.escape(prompt_to_run)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        agent = AutonomousUniversityAgent()
        live_steps: list[AgentTraceStep] = []

        with st.status("Autonomous Agent executing 10-step intelligence pipeline...", expanded=True) as status_box:
            step_placeholder = st.empty()

            def on_step(step: AgentTraceStep) -> None:
                live_steps.append(step)
                lines = []
                for s in live_steps:
                    icon = {"completed": "✅", "warning": "⚠️", "failed": "❌", "skipped": "⏭️"}.get(s.status, "•")
                    lines.append(f"{icon} **Step {s.step_number} — {s.stage_code}**: {s.detail} *({s.duration_ms:.1f} ms)*")
                step_placeholder.markdown("\n\n".join(lines))

            result = agent.run(
                question=prompt_to_run,
                context_manager=st.session_state.context_manager,
                schema_snapshot=st.session_state.get("schema_snapshot"),
                progress_callback=on_step,
            )

            if result.status == "completed":
                status_box.update(
                    label=f"Agent completed 10/10 stages in {result.total_duration_ms:.0f} ms ({result.row_count} rows)",
                    state="complete",
                    expanded=False,
                )
            elif result.status in {"clarification", "unsupported", "general"}:
                status_box.update(label="Agent completed with clarification/scope notice", state="complete", expanded=False)
            else:
                status_box.update(label="Agent execution encountered an error", state="error", expanded=True)

        st.session_state.chat_history.append(result)
        st.session_state.query_history.append(result)
        st.session_state.latest_run = result
        st.rerun()
