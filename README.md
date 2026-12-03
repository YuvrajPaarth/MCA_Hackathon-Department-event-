# ALLIANCE UNIVERSITY INTELLIGENCE

**Autonomous University Intelligence System**  
*YANTRIX 2026 – THE AGENTIC AI CHALLENGE*  
*"Imagine. Engineer. Autonomize."*

## Overview

Alliance University Intelligence is a read-only, autonomous AI-powered analytics and natural-language SQL intelligence platform built for **YANTRIX 2026**. It inspects the university SQLite database automatically, understands natural-language questions, plans and validates strictly read-only SQLite `SELECT` queries via AST parsing, executes them safely, verifies results, and renders interactive visualizations.

## Technologies Used

- **Python 3.11+**
- **Streamlit** (Multi-section interactive UI with custom Alliance dark-navy & gold glassmorphic theme)
- **SQLite** (Strictly read-only `mode=ro` URI connections + `PRAGMA query_only = ON`)
- **SQLGlot** (AST-level SQL parsing, allowlist enforcement, and mutation/multi-statement rejection)
- **Pandas & Plotly** (Real-time aggregations and interactive charts)
- **Groq API** (LLM-powered NL-to-SQL planning, repair, and grounded synthesis, with automatic local schema-aware fallback when `GROQ_API_KEY` is unset)
- **python-dotenv & logging** (Safe environment loading and local execution logging without exposing secrets)

## Folder Structure

```text
alliance/
├── app.py                        # Main Streamlit application & routing
├── config.py                     # App settings, paths, and safe logging
├── database.py                   # Read-only SQLite URI connector & query runner
├── sql_validator.py              # SQLGlot AST security validator
├── query_engine.py               # Local schema-aware NL-to-SQL engine
├── agent.py                      # 10-step autonomous agent orchestrator
├── analytics.py                  # Live SQL analytics & KPI queries
├── visualizations.py             # Plotly visualization engine
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── assets/
│   ├── campus.webp
│   └── alliance_logo.webp
├── services/
│   ├── llm_service.py            # Groq LLM integration & SQL self-repair
│   ├── schema_service.py         # Automatic schema & FK discovery
│   └── context_manager.py        # Session conversation memory
├── components/
│   ├── dashboard.py              # Main executive KPI & chart dashboard
│   ├── chat_interface.py         # AI Intelligence natural-language workspace
│   ├── agent_monitor.py          # 10-step Agent Activity Monitor
│   ├── database_explorer.py      # Read-only 6-table explorer with pagination
│   ├── sql_inspector.py          # Generated SQL syntax inspector & copy action
│   ├── analytics_dashboard.py    # Cross-dimensional analytics tabs
│   └── query_history.py          # Session query history viewer
├── tests/
│   ├── test_database.py
│   ├── test_sql_validator.py
│   └── test_agent.py
└── university_intelligence.db
```

## Windows Installation & Setup

1. Open PowerShell in the project folder:
   ```powershell
   cd C:\Users\dell\OneDrive\Desktop\alliance
   ```

2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```

3. Configure environment variables (optional for Groq LLM mode; local schema-aware fallback works out of the box):
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` and set your `GROQ_API_KEY`:
   ```env
   GROQ_API_KEY=your_actual_groq_api_key_here
   ```

4. Start the application:
   ```powershell
   streamlit run app.py
   ```

## Example Natural-Language Questions

1. How many students are enrolled in each department?
2. Which department has the highest number of students?
3. Show students whose attendance is below 75%.
4. Which students have outstanding fee balances?
5. What is the average examination mark for each department?
6. Find students who have low attendance and low academic performance.
7. Which courses have the highest average examination marks?
8. Compare student performance across departments.
9. Show the total fees, amount paid and pending balance for students.
10. Which faculty members handle the courses in the MCA department?
11. Follow-up example: *"Which of them belong to MCA?"*

## Running Automated Tests

```powershell
pytest -v
```

## Troubleshooting

- **Groq Fallback Mode Warning:** If `GROQ_API_KEY` is not set in `.env`, the app clearly indicates Fallback Mode and uses the local schema-aware query engine against the real SQLite database.
- **Database Not Found:** Ensure `university_intelligence.db` is present in the project root directory.
- **Port In Use:** Run `streamlit run app.py --server.port 8502`.
