-- pipeflow-mcp v4 schema (3 tables, v3.2 §3.1 + RFC-004 DCP-2/3).
-- v0.5.0: reports merged into entries; entries gains iteration_num + report_type.
-- v0.4.0: events + annotations merged into unified `entries` table.
-- v0.2.0: stages gains reads/writes/executor; entries gains source.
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
    reads            TEXT,                              -- JSON: [FieldSpec, ...] — RFC-004 DCP-2 (NULL = [])
    writes           TEXT,                              -- JSON: [FieldSpec, ...] — RFC-004 DCP-2 (NULL = [])
    executor         TEXT,                              -- JSON: StageExecutor | null — RFC-004 DCP-2
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_stages_pipeline_id ON stages(pipeline_id);
CREATE INDEX IF NOT EXISTS idx_stages_state ON stages(state);

-- v0.5.0: unified events + annotations + reports table.
-- entry_type distinguishes: create|transition|annotate|reset|append_stage|
--   delete|report|warning|annotation
-- FSM-event rows use action/from_state/to_state; annotation rows use key;
-- report rows use report_type/iteration_num.
CREATE TABLE IF NOT EXISTS entries (
    entry_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_id   TEXT NOT NULL,
    stage_id      TEXT,                    -- nullable (pipeline-scope events)
    entry_type    TEXT NOT NULL,
    action        TEXT,                    -- FSM action (NULL for annotation/report)
    from_state    TEXT,                    -- FSM state (NULL for annotation/report)
    to_state      TEXT,                    -- FSM state (NULL for annotation/report)
    key           TEXT,                    -- annotation key (NULL for non-annotation)
    iteration_num INTEGER,                -- report iteration (NULL for non-report)
    report_type   TEXT,                    -- report type (NULL for non-report)
    payload       TEXT,                    -- JSON blob
    reasoning     TEXT,
    timestamp     TEXT NOT NULL,
    source        TEXT NOT NULL DEFAULT '',   -- RFC-004 DCP-3: event provenance (""=pipeflow)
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

-- Partial index: report type queries (v0.5.0).
CREATE INDEX IF NOT EXISTS idx_entries_report_type
    ON entries(pipeline_id, report_type)
    WHERE entry_type = 'report';

-- Partial index: report iteration queries (v0.5.0).
CREATE INDEX IF NOT EXISTS idx_entries_report_iter
    ON entries(pipeline_id, iteration_num)
    WHERE entry_type = 'report';
