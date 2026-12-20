-- Optional remark per habit per day (done or not), e.g. "skipped: travelling".
CREATE TABLE IF NOT EXISTS habit_notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    habit_id UUID NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    day DATE NOT NULL,
    note TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_habit_notes_habit_day UNIQUE (habit_id, day)
);

CREATE INDEX IF NOT EXISTS ix_habit_notes_habit_id ON habit_notes (habit_id);
CREATE INDEX IF NOT EXISTS ix_habit_notes_day ON habit_notes (day);
