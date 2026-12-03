"""Automated UI smoke tests across the top navigation and floating AI chat."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_streamlit_app_all_sections_render_without_exceptions() -> None:
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    assert (app_path.parent / ".streamlit" / "config.toml").exists()
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception, f"Sign-in page raised exception: {at.exception}"

    # AppTest has no browser cookie jar, so seed a non-sensitive session identity
    # before exercising the authenticated workspace pages.
    at.session_state["_auth_user"] = {
        "full_name": "Test User",
        "email": "test@example.edu",
        "role": "Analyst",
    }
    at.run()
    assert not at.exception, f"Dashboard raised exception: {at.exception}"
    assert any(select.label == "Theme" for select in at.selectbox)
    assert at.session_state["site_theme"] == "Light glass"

    # The chatbot is available from the floating top-level AI popover.
    quick_btns = [b for b in at.button if b.key and b.key.startswith("quick_q_")]
    assert len(quick_btns) == 4
    assert any(b.label == "Send" for b in at.button)
    quick_btns[0].click().run()
    assert not at.exception, f"Quick prompt execution raised exception: {at.exception}"
    ex_btns = [b for b in at.button if b.key and b.key.startswith("ex_q_")]
    assert len({b.key for b in ex_btns}) == 10
    assert at.text_area[0].label == "Your question"
    next(b for b in ex_btns if b.key == "ex_q_2").click().run()  # "Show students whose attendance is below 75%."
    assert not at.exception, f"Example query execution raised exception: {at.exception}"
    assert len(at.session_state["query_history"]) >= 1

    # Check every top navigation section.
    for section in [
        "Agent Activity",
        "Database Explorer",
        "SQL Inspector",
        "Analytics",
        "Student Analysis",
        "Query History",
    ]:
        at.radio[0].set_value(section).run()
        assert not at.exception, f"Section '{section}' raised exception: {at.exception}"
