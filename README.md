**Live deployment:** [Open the Streamlit app](https://t3lwdu8mf9spu324e7vpbh.streamlit.app)

# ALLIANCE UNIVERSITY INTELLIGENCE

**Autonomous University Intelligence System** - *YANTRIX 2026: The Agentic AI Challenge*

**Live deployment:** [Open the Streamlit app](https://t3lwdu8mf9spu324e7vpbh.streamlit.app)

Alliance University Intelligence is a Streamlit application for exploring the supplied university SQLite database in plain English. It turns a question into an audited, read-only `SELECT`, runs it against the real database, analyses the result, and exposes the records, chart, SQL, and agent trace.

## Capabilities

- Discovers the six supplied tables and their relationships: `students`, `courses`, `enrollments`, `assessments`, `attendance`, and `fee_payments`.
- Handles multi-table questions, aggregates, filters, and session follow-ups.
- Uses xAI Grok (or Groq) for planning, one safe SQL-repair attempt, and result-grounded synthesis when a key is configured. Grok also answers general questions without claiming they are database results.
- Works without a key through the local schema-aware fallback engine, which is visibly identified in the UI.
- Provides a live dashboard, analytics, student-wise analysis, query workspace, agent activity timeline, schema explorer, SQL inspector, and session history.

## Architecture and workflow

```text
Streamlit UI -> AutonomousUniversityAgent -> SQLGlot SELECT-only validation
     |                 |                            |
Dashboard/Explorer  Grok/Groq or local planner  SQLite mode=ro
     |                 |                            |
Plotly/Pandas <--- verified query result <--- supplied database
```

For every question, the agent inspects schema/context, plans, generates SQL, validates it, executes it read-only, verifies the returned rows, derives insights, selects a chart, and saves safe context for a follow-up. If Groq SQL fails validation or execution, the replacement is re-validated before use.

No dashboard metric, answer value, chart, or table is a mock result: each comes from an executed database query. The database file is never modified.

## How staff refresh the data

The app is intentionally a read-only intelligence layer, so teachers and staff do not edit records from the dashboard or chatbot. The university SIS/ERP remains the system of record. An authorized data owner should export a refreshed SQLite database (with the same six required tables), validate it offline, back up the current file, and then either replace the local `university_intelligence.db` while Streamlit is stopped or set `DB_PATH=/absolute/path/to/approved.db` in `.env`. Restart Streamlit after the refresh; all metrics, charts, tables, and AI answers then use the new file. A production deployment can automate this approved export-and-restart process without granting the AI write access.

## Setup

### macOS

```bash
cd /path/to/MCA_Hackathon-Department-event-
python3 -m pip install -r requirements.txt
cp .env.example .env
python3 -m pytest -q
python3 -m streamlit run app.py
```

## Sign in and roles

The first screen is a sign-in gate with a **Create account** tab. A new account captures a name, email, role (`Teacher`, `Staff`, `Administrator`, or `Analyst`), and password. Passwords are salted and PBKDF2-hashed; the prototype keeps account records in the current Streamlit browser session only. Use the sign-out button in the workspace header to end the session. For production, replace this local gate with the university's SSO or an approved identity provider before enabling persistent accounts.

### Windows (PowerShell)

```powershell
cd C:\path\to\MCA_Hackathon-Department-event-
py -m pip install -r requirements.txt
Copy-Item .env.example .env
py -m pytest -q
py -m streamlit run app.py
```

## Optional Grok or Groq mode

The app starts in **Local Schema-Aware Engine** mode when no provider key is configured, and remains fully functional for university-database questions. To enable **Grok** for database intelligence and general questions, add a real xAI key only to local `.env`:

```env
XAI_API_KEY=your_xai_key_here
GROK_MODEL=grok-4.7
```

`GROK_API_KEY` is accepted as an alias. `GROQ_API_KEY` is also supported; either configured provider can answer general questions, while xAI Grok is preferred when both are present.

Never commit `.env`, keys, logs, or bytecode. `.gitignore` excludes them.

## Demonstration prompts

- `List students with attendance below 70% and pending fees.`
- `Which MCA students have attendance below 75% and marks below 50?`
- `How many students joined in 2024?` followed by `What about those students?`
- `Show course performance with faculty and enrollments.`

## Safety and testing

- SQLite uses `mode=ro` and `PRAGMA query_only`.
- SQLGlot allows a single allowlisted `SELECT`/CTE only and blocks writes, DDL, system tables, and multi-statements.
- Internal dashboard and explorer reads use the same validator.
- Write requests receive an explicit read-only refusal; vague requests seek clarification; out-of-domain requests are rejected without SQL.

Run the complete test suite with:

```bash
python3 -m pytest -q
```

Tests cover database integrity, read-only enforcement, malicious SQL rejection, fallback queries, cross-domain conditions, follow-up context, mocked Groq planning/repair/synthesis, and all Streamlit sections.

See [docs/PRESENTATION.md](docs/PRESENTATION.md) for the slide-by-slide hackathon presentation outline.
