# YANTRIX 2026 Presentation Outline

## Slide 1 - Title

- Alliance University Intelligence
- Autonomous University Intelligence System
- Team name and YANTRIX 2026 challenge context

## Slide 2 - Problem

- University data is split across academic and administrative tables.
- Users need insight without knowing SQL or table relationships.

## Slide 3 - Solution

- A read-only, autonomous university intelligence workspace.
- It understands, investigates, executes, analyses, and communicates evidence-backed answers.

## Slide 4 - Data foundation

- Primary source: supplied SQLite database.
- Tables: students, courses, enrollments, assessments, attendance, and fee_payments.
- Schema Explorer exposes columns, relationships, filters, and records.

## Slide 5 - Architecture

```text
Streamlit UX -> AutonomousUniversityAgent -> SQLGlot validator -> SQLite mode=ro
                   |                       |
                Groq or local           Pandas + Plotly
                query planner            result analysis
```

## Slide 6 - Ten-stage agent workflow

1. Inspect schema and context.
2. Interpret the request.
3. Plan tables, joins, filters, and aggregation.
4. Generate SQL.
5. Validate the AST and table allowlist.
6. Execute read-only SQL.
7. Verify records.
8. Extract insights.
9. Synthesize an answer.
10. Create a result-backed visualisation.

## Slide 7 - Reliability and recovery

- Groq mode uses LLM planning, one safe SQL-repair attempt, and grounded synthesis.
- The local schema-aware fallback works without an API key.
- Ambiguous questions request clarification, unsupported questions identify the scope, and writes are refused.

## Slide 8 - Safety and trust

- SQLite `mode=ro` plus `PRAGMA query_only`.
- SQLGlot allows a single SELECT/CTE over only the six university tables.
- No hardcoded results, no write controls, and no committed keys.

## Slide 9 - Dashboard and analytics demo

- Show live university KPIs and interactive Plotly charts.
- Compare departments, courses, attendance risk, fee collection, and student outcomes.
- Emphasise that displayed values are from executed SQLite reads.

## Slide 10 - Natural-language demo

- Ask: “List students with attendance below 70% and pending fees.”
- Show the response, chart, result table, and generated SQL.
- Follow with: “Which of them belong to MCA?”
- Ask: “How many students joined in 2024?” then “What about those students?”

## Slide 11 - Explainability demo

- Open Agent Activity for the live 10-step trace.
- Open SQL Inspector for the exact executed statement and output.
- Open Query History to revisit a previous response and chart.

## Slide 12 - Implementation and validation

- Python, Streamlit, SQLite, SQLGlot, Pandas, Plotly, and optional Groq.
- Automated coverage: schema, read-only behavior, SQL attacks, cross-domain joins, follow-ups, Groq repair/synthesis, and UI sections.
- Close: a functional, safe, engaging university intelligence application ready for demonstration.
