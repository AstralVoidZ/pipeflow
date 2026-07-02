-- pipeflow-mcp v2 schema (4 tables, v3.2 §3.1 alignment).
-- v0.4.0: events + annotations merged into unified `entries` table.
-- All FKs use ON DELETE CASCADE; soft-delete via `pipelines.deleted_at`.

CREATE TABLE IF NOT EXISTS pipelines (
    pipeline_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    state       TEXT NOT NULL,
    metadata    TEXT NOT NULL DEFAULT '{}',  -- JSON blob; v3.2 §3.6 convention fields
    deleted_at  TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stages (
    stage_id        TEXT PRIMARY KEY,
    pipeline_id     TEXT NOT NULL,
    name            TEXT NOT NULL,
    state           TEXT NOT NULL,
    ordinal         INTEGER NOT NULL,                 -- §3.1: position in pipeline
    result          TEXT,                              -- JSON blob; complete 时落 result
    error           TEXT,                              -- fail 时落 error
    started_at      TEXT,                              -- start 事件时间戳
    completed_at    TEXT,                              -- complete 事件时间戳
    prompt          TEXT,                              -- 任务 prompt (§3.5)
    artifact_path   TEXT,                              -- 产物路径
    result_schema   TEXT,                              -- JSON Schema 字符串
    max_retries     INTEGER NOT NULL DEFAULT 0,       -- §3.5: default 0 (no retry)
    expected_reports TEXT NOT NULL DEFAULT '{}',      -- JSON blob; advisory (§3.5)
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_stages_pipeline_id ON stages(pipeline_id);
CREATE INDEX IF NOT EXISTS idx_stages_state ON stages(state);

-- v0.4.0: unified events + annotations table.
-- entry_type distinguishes: create|transition|annotate|reset|append_stage|
--   delete|report|warning|annotation
-- FSM-event rows use action/from_state/to_state; annotation rows use key.
CREATE TABLE IF NOT EXISTS entries (
    entry_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_id TEXT NOT NULL,
    stage_id    TEXT,                    -- nullable (pipeline-scope events)
    entry_type  TEXT NOT NULL,
    action      TEXT,                    -- FSM action (NULL for annotation)
    from_state  TEXT,                    -- FSM state (NULL for annotation)
    to_state    TEXT,                    -- FSM state (NULL for annotation)
    key         TEXT,                    -- annotation key (NULL for event)
    payload     TEXT,                    -- JSON blob
    reasoning   TEXT,
    timestamp   TEXT NOT NULL,
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_entries_pipeline_id ON entries(pipeline_id);
CREATE INDEX IF NOT EXISTS idx_entries_pipeline_stage ON entries(pipeline_id, stage_id);
CREATE INDEX IF NOT EXISTS idx_entries_pipeline_type ON entries(pipeline_id, entry_type);

-- Partial unique index: annotation UPSERT constraint (v0.4.0).
-- Only applies to entry_type='annotation' rows.
CREATE UNIQUE INDEX IF NOT EXISTS idx_entries_annotation_uniq
    ON entries(pipeline_id, stage_id, key)
    WHERE entry_type = 'annotation';

CREATE TABLE IF NOT EXISTS reports (
    report_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_id    TEXT NOT NULL,
    stage_id       TEXT,
    iteration_num  INTEGER,                 -- §3.1: NULL 允许; server 从 pipeline.metadata.iteration 继承
    report_type    TEXT NOT NULL,           -- §3.7: decision|reflection|metric_report|deliverable|iteration_summary
    payload        TEXT NOT NULL,           -- JSON blob
    created_at     TEXT NOT NULL,
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_reports_pipeline_id ON reports(pipeline_id);
CREATE INDEX IF NOT EXISTS idx_reports_pipeline_stage ON reports(pipeline_id, stage_id);
CREATE INDEX IF NOT EXISTS idx_reports_pipeline_type ON reports(pipeline_id, report_type);
CREATE INDEX IF NOT EXISTS idx_reports_pipeline_iter ON reports(pipeline_id, iteration_num);
