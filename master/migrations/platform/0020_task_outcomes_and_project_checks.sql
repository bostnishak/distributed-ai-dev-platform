-- Task outcomes measured where they happen: the model's own generation time and the model that ran the task, kept apart
-- from the time between assignment and result (perf_ms). Project checks: each run of the built app's tests with its exit
-- code and summary, so the project record shows what was actually run.
ALTER TABLE tasks ADD COLUMN generation_ms INTEGER;
ALTER TABLE tasks ADD COLUMN performed_model TEXT;
ALTER TABLE tasks ADD COLUMN failures INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS project_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    round INTEGER NOT NULL DEFAULT 1,
    exit_code INTEGER,
    passed INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_project_checks_project ON project_checks(project_id, id);
