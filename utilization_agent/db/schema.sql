-- ============================================================
-- schema.sql — PostgreSQL-compatible DDL
-- Agent 10 | Utilization Agent | Historical Analytics
-- TC5: All outputs labelled as 'based on submitted timesheet data'
-- ============================================================

-- Primary analytics table: one row per employee per period
CREATE TABLE IF NOT EXISTS utilization_analytics (
    id                              SERIAL PRIMARY KEY,
    employee_id                     VARCHAR(64)  NOT NULL,
    employee_name                   VARCHAR(256),
    period                          VARCHAR(7)   NOT NULL,  -- YYYY-MM
    period_label                    VARCHAR(32),            -- "Jan 2025"

    -- M1: Historical Utilization
    utilization_pct                 NUMERIC(6,2),
    billable_utilization_pct        NUMERIC(6,2),
    billable_hours_approved         NUMERIC(10,2) DEFAULT 0,
    non_billable_hours_approved     NUMERIC(10,2) DEFAULT 0,
    available_capacity_hours        NUMERIC(10,2),
    low_utilization_flag            BOOLEAN DEFAULT FALSE,
    over_utilization_flag           BOOLEAN DEFAULT FALSE,
    utilization_gap                 NUMERIC(6,2) DEFAULT 0,

    -- M2: Trend
    trend_direction                 VARCHAR(16),    -- Improving / Stable / Declining
    trend_basis_periods             INTEGER DEFAULT 0,

    -- Org Context
    sl                              VARCHAR(128),
    ssl                             VARCHAR(128),
    rm                              VARCHAR(256),
    location_category               VARCHAR(128),
    country                         VARCHAR(128),
    city                            VARCHAR(128),
    grade                           VARCHAR(64),

    -- Project Context
    project_id                      VARCHAR(128),
    project_name                    VARCHAR(256),
    project_role                    VARCHAR(128),
    project_status                  VARCHAR(64),
    billing_type                    VARCHAR(64),

    -- Allocation
    allocation_pct                  NUMERIC(6,2),
    bench_flag                      BOOLEAN DEFAULT FALSE,
    bench_aging                     VARCHAR(64),

    -- M5 Insight (future)
    improvement_opportunity_category VARCHAR(256) DEFAULT 'N/A',

    -- Audit
    run_date                        VARCHAR(32),
    formula_version                 VARCHAR(16) DEFAULT '1.0',
    data_source                     TEXT DEFAULT 'Based on submitted timesheet data — not verified actuals',
    created_at                      TIMESTAMP DEFAULT NOW(),

    UNIQUE (employee_id, period)
);

-- Audit log: validation rejections, delta alerts, errors
CREATE TABLE IF NOT EXISTS audit_log (
    id            SERIAL PRIMARY KEY,
    run_id        VARCHAR(64),
    event_type    VARCHAR(32),    -- REJECTION / DELTA_ALERT / PERIOD_MISMATCH / ERROR
    employee_id   VARCHAR(64),
    period        VARCHAR(7),
    rule_id       VARCHAR(16),
    description   TEXT,
    severity      VARCHAR(16) DEFAULT 'WARNING',
    created_at    TIMESTAMP DEFAULT NOW()
);

-- Trend summary: M2 per org slice
CREATE TABLE IF NOT EXISTS trend_summary (
    id                      SERIAL PRIMARY KEY,
    period                  VARCHAR(7),
    dimension               VARCHAR(32),    -- rm / ssl / location / grade
    dimension_value         VARCHAR(256),
    trend_direction         VARCHAR(16),    -- Improving / Stable / Declining
    latest_avg_utilization  NUMERIC(6,2),
    prior_avg_utilization   NUMERIC(6,2),
    basis_periods           INTEGER,
    run_date                VARCHAR(32),
    created_at              TIMESTAMP DEFAULT NOW()
);

-- Indexes for dashboard query performance
CREATE INDEX IF NOT EXISTS idx_ua_period       ON utilization_analytics(period);
CREATE INDEX IF NOT EXISTS idx_ua_employee     ON utilization_analytics(employee_id);
CREATE INDEX IF NOT EXISTS idx_ua_rm           ON utilization_analytics(rm);
CREATE INDEX IF NOT EXISTS idx_ua_ssl          ON utilization_analytics(ssl);
CREATE INDEX IF NOT EXISTS idx_ua_grade        ON utilization_analytics(grade);
CREATE INDEX IF NOT EXISTS idx_ua_bench        ON utilization_analytics(bench_flag);
CREATE INDEX IF NOT EXISTS idx_al_run          ON audit_log(run_id);
CREATE INDEX IF NOT EXISTS idx_ts_period       ON trend_summary(period);
