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

QUICK_PROMPTS = [
    ("📊 Attendance", "Show students whose attendance is below 75%."),
    ("💳 Fees", "Which students have outstanding fee balances?"),
    ("📚 Courses", "Which courses have the highest average examination marks?"),
    ("🔎 Compare", "Compare student performance across departments."),
]


def _queue_prompt(prompt: str) -> None:
    """Queue a starter prompt for the same render cycle."""
    st.session_state.pending_prompt = prompt


def _render_result_card(res: AgentRunResult, msg_index: int) -> None:
    """Render AI response, SQL preview, visualization, and tabular results."""
    if res.status == "general":
        agent_label = "Grok · General assistant"
    elif res.mode.startswith("Grok"):
        agent_label = "Grok · University data agent"
    else:
        agent_label = "University data agent"

    status_badge = {
        "completed": ("DATABASE ANSWER", "#38D399"),
        "general": ("GENERAL ANSWER", "#A78BFA"),
        "clarification": ("NEEDS DETAIL", "#FBBF24"),
        "unsupported": ("NOT SUPPORTED", "#F472B6"),
        "error": ("ERROR", "#F87171"),
    }.get(res.status, ("INFO", "#42B8FF"))

    st.markdown(
        f"""
        <div class="au-chat-ai">
            <div class="au-chat-meta">
                <span><strong>{html.escape(agent_label)}</strong></span>
                <span class="au-pill" style="border-color: {status_badge[1]}; color: {status_badge[1]};">{status_badge[0]} • {res.total_duration_ms:.0f} ms</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.container(border=True):
        st.markdown(res.answer)

    if res.status == "completed" and res.tables_accessed:
        table_list = ", ".join(res.tables_accessed)
        st.caption(f"Grounded in {len(res.tables_accessed)} database table(s): {table_list}")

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


def render_chat_interface(db_ok: bool, compact: bool = False) -> None:
    """Render the natural-language workspace, optionally inside the floating popover."""
    if compact:
        provider_text = (
            f"General questions use {CONFIG.llm_provider}."
            if CONFIG.llm_provider
            else "Add XAI_API_KEY for Grok or GROQ_API_KEY for general questions."
        )
        st.markdown(
            f"""
            <div class="au-ai-panel-intro">
                <div class="au-ai-panel-title">Ask AI anything</div>
                <div class="au-ai-panel-copy">University questions use verified, read-only database records. {html.escape(provider_text)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            """
            <div class="au-section-header">
                <h2>AI Intelligence Workspace</h2>
                <p>Ask anything. University questions use verified, read-only database records; general questions use Grok or Groq when configured.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if not db_ok:
        st.error("Database connection unavailable. Cannot run AI queries.")
        return

    provider_label = CONFIG.llm_provider or "Local database engine"
    provider_hint = (
        "General questions are enabled."
        if CONFIG.llm_provider
        else "University data questions are ready; add a Grok or Groq key for general questions."
    )
    st.markdown(
        f"""
        <div class="au-chat-mode">
            <span class="au-chat-mode-dot"></span>
            <strong>{html.escape(provider_label)}</strong>
            <span>{html.escape(provider_hint)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not st.session_state.chat_history:
        st.markdown(
            """
            <div class="au-ai-empty-state">
                <strong>Start with a question</strong>
                <div>Try a university question, a follow-up such as “Which of them belong to MCA?”, or a general question when Grok or Groq is enabled.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown('<div class="au-chat-quick-label">Start with a topic</div>', unsafe_allow_html=True)
    quick_cols = st.columns(2)
    for idx, (label, prompt) in enumerate(QUICK_PROMPTS):
        if quick_cols[idx % 2].button(label, key=f"quick_q_{idx}", use_container_width=True):
            _queue_prompt(prompt)

    # Quick example suggestions
    with st.expander("Example Questions", expanded=False):
        cols = st.columns(2)
        for idx, example in enumerate(EXAMPLE_QUESTIONS):
            col = cols[idx % 2]
            if col.button(example, key=f"ex_q_{idx}", use_container_width=True):
                _queue_prompt(example)

    # Controls bar
    ctrl_col1, ctrl_col2 = st.columns([4, 1])
    with ctrl_col1:
        if st.session_state.context_manager.last_turn is not None:
            st.markdown(
                f'<div class="au-chat-context"><strong>Context active</strong> · {len(st.session_state.context_manager.turns)} turn(s) · Follow up with “Which of them belong to MCA?”</div>',
                unsafe_allow_html=True,
            )
    with ctrl_col2:
        if st.button("New chat", use_container_width=True):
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
        input_col, send_col = st.columns([5, 1], vertical_alignment="bottom")
        with input_col:
            user_question = st.text_area(
                "Your question",
                placeholder="Ask about students, fees, attendance, courses…",
                height=72 if compact else 88,
                label_visibility="visible",
            )
        with send_col:
            submitted = st.form_submit_button("Send", type="primary", use_container_width=True)
        st.caption("Enter a question, then press Send. Follow-ups remember the previous answer.")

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
            elif result.status == "general":
                status_box.update(label="Grok answer ready", state="complete", expanded=False)
            elif result.status == "clarification":
                status_box.update(label="A little more detail is needed", state="complete", expanded=False)
            elif result.status == "unsupported":
                status_box.update(label="That request is outside the supported data scope", state="complete", expanded=False)
            else:
                status_box.update(label="Agent execution encountered an error", state="error", expanded=True)

        st.session_state.chat_history.append(result)
        st.session_state.query_history.append(result)
        st.session_state.latest_run = result
        st.rerun()
