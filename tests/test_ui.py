"""Automated UI smoke tests across all 7 Streamlit navigation sections."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_streamlit_app_all_sections_render_without_exceptions() -> None:
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception, f"Dashboard raised exception: {at.exception}"

    # Trigger an example question in AI Intelligence
    at.sidebar.radio[0].set_value("AI Intelligence").run()
    assert not at.exception, f"AI Intelligence raised exception: {at.exception}"

    # Click the first example question button
    ex_btns = [b for b in at.button if b.key and b.key.startswith("ex_q_")]
    assert len(ex_btns) == 10
    ex_btns[2].click().run()  # "Show students whose attendance is below 75%."
    assert not at.exception, f"Example query execution raised exception: {at.exception}"
    assert len(at.session_state["query_history"]) >= 1

    # Check Agent Activity, Database Explorer, SQL Inspector, Analytics, Query History
    for section in [
        "Agent Activity",
        "Database Explorer",
        "SQL Inspector",
        "Analytics",
        "Query History",
    ]:
        at.sidebar.radio[0].set_value(section).run()
        assert not at.exception, f"Section '{section}' raised exception: {at.exception}"
