# Utilization Agent

An automated workforce utilization analytics pipeline built with Python, LangGraph, and FastAPI. Ingests RIS allocation data, timesheet dumps, and utilization dumps to compute historical utilization, trend analysis, forecasting, risk detection, and LLM-generated improvement insights.

---

## Features

| Module | Description |
|--------|-------------|
| **M1 — Historical Utilization** | Computes utilization % per employee per period from approved timesheet hours |
| **M2 — Trend Analysis** | Derives Improving / Stable / Declining trend per RM, SSL, Location, Grade |
| **M3 — Utilization Forecast** | Projects utilization for next 30 / 60 / 90 days via linear extrapolation + allocation proxy |
| **M4 — Risk Detection** | Flags underutilization risk, upcoming roll-offs, and likely bench transitions |
| **M5 — Improvement Insights** | LLM-generated (GPT) improvement narratives using anonymised, group-level data only |

---

## Project Structure

```
utilization_agent/
├── agents/
│   └── utilization_agent/
│       ├── agent.py          # LangGraph pipeline wiring
│       ├── prompts.py        # LLM prompt templates
│       └── schema.py         # Pydantic state and entity models
├── core/
│   ├── calculator.py         # M1 and M2 computation engine
│   ├── config_loader.py      # Loads formula_config.yaml (halts if absent)
│   ├── data_ingester.py      # Reads and normalises Excel source files
│   ├── forecaster.py         # M3 and M4 forecast and risk engine
│   ├── insights.py           # M5 LLM improvement opportunities
│   └── validator.py          # Data validation rules (V001–V007)
├── db/
│   ├── models.py             # SQLAlchemy ORM models
│   ├── schema.sql            # PostgreSQL DDL (ready to run)
│   └── store.py              # DB read/write helpers
├── ui/                       # Next.js frontend dashboard
├── api.py                    # FastAPI backend
├── run_pipeline.py           # CLI entry point
├── formula_config.yaml       # Formula parameters (required)
├── requirements.txt
└── .env
```

---

## Prerequisites

- Python 3.9+
- Node.js 18+ (for the UI)
- PostgreSQL 12+ **or** SQLite (for local development)

---

## Setup

### 1. Clone and install dependencies

```bash
git clone <your-repo-url>
cd utilization_agent
pip install -r requirements.txt
```

### 2. Configure environment

Copy `.env` and fill in your values:

```bash
cp .env .env.local
```

```env
# Active database (SQLite for local dev, no setup needed)
DATABASE_URL=sqlite:///./utilization_agent.db

# Switch to PostgreSQL when ready:
# DATABASE_URL=postgresql://user:password@localhost:5432/utilization_db

# LLM (required for M5 insights only)
OPENROUTER_API_KEY=your-key-here
LLM_MODEL=openai/gpt-4o-mini
```

### 3. Place source Excel files

Put these files in the project root (or parent directory):

```
RIS_Synthetic.xlsx
ts_master_Synthetic.xlsx
utl_Synthetic.xlsx
```

### 4. Run the pipeline

```bash
python run_pipeline.py
```

---

## PostgreSQL Setup (Production)

Create the database and run the DDL:

```bash
createdb -U postgres utilization_db
psql -U postgres -d utilization_db -f db/schema.sql
```

Then update `DATABASE_URL` in `.env`:

```env
DATABASE_URL=postgresql://postgres:yourpassword@localhost:5432/utilization_db
```

---

## Running the API

```bash
uvicorn api:app --reload --host 0.0.0.0 --port 8000
```

API docs available at: `http://localhost:8000/docs`

---

## Running the UI

```bash
cd ui
npm install
npm run dev
```

Dashboard available at: `http://localhost:3000`

---

## Formula Configuration

All formula parameters are loaded from `formula_config.yaml`. The agent halts with a structured error if this file is absent. Key parameters:

```yaml
formula_version: "1.0"
underutilization_pct: 75
over_utilization_pct: 110
working_hours_per_day: 8
approved_status_value: "Approved"
delta_alert_threshold_pct: 5.0
forecast_periods: 3
llm_model: "gpt-4o-mini"
```

---

## Utilization Formula

```
Utilization % = ((Approved Billable Hours + Approved Non-Billable Hours)
                 / Available Capacity Hours) × 100

Available Capacity Hours = (Working Days in Month × 8) - Approved Leave Hours
```

- Only rows with `Approval Status == Approved` are counted
- Multi-assignment employees: all projects aggregated before formula
- Bench employees: numerator = 0, capacity computed normally
- Source files are **read-only** — never written or modified

---

## Data Privacy

- Employee names and IDs are **never sent to the LLM**
- Only anonymised, group-level aggregates (SSL | Grade) are used for M5 insights
- All utilization outputs are labelled as *"based on submitted timesheet data — not verified actuals"*

---

## Database Schema

See [`db/schema.sql`](db/schema.sql) for the full PostgreSQL DDL.

Key tables:

| Table | Description |
|-------|-------------|
| `utilization_analytics` | One row per employee per period |
| `trend_summary` | M2 trend direction per org slice |
| `utilization_forecast` | M3/M4 projected utilization and risk flags |
| `audit_log` | Validation rejections, delta alerts, pipeline events |
| `insight_record` | M5 improvement opportunities |

---

## Tech Stack

- **Python 3.9+** — pipeline, API, rule engine
- **LangGraph / LangChain** — M5 LLM workflow orchestration
- **SQLAlchemy** — ORM (PostgreSQL + SQLite compatible)
- **FastAPI + Uvicorn** — REST API
- **Next.js** — frontend dashboard
- **pandas / numpy / openpyxl** — data processing
