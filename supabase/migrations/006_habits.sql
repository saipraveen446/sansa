CREATE TABLE IF NOT EXISTS habits (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source VARCHAR(16) NOT NULL DEFAULT 'web',
    telegram_user_id VARCHAR(64) NOT NULL DEFAULT '',
    name VARCHAR(120) NOT NULL,
    icon VARCHAR(16) NOT NULL DEFAULT '',
    is_archived BOOLEAN NOT NULL DEFAULT FALSE,
    raw_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_habits_source ON habits (source);
CREATE INDEX IF NOT EXISTS idx_habits_user ON habits (telegram_user_id);
CREATE INDEX IF NOT EXISTS idx_habits_archived ON habits (is_archived);

-- One row per habit per day it was done. No row = not done that day.
CREATE TABLE IF NOT EXISTS habit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    habit_id UUID NOT NULL REFERENCES habits (id) ON DELETE CASCADE,
    day DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_habit_logs_habit_day UNIQUE (habit_id, day)
);

CREATE INDEX IF NOT EXISTS idx_habit_logs_habit ON habit_logs (habit_id);
CREATE INDEX IF NOT EXISTS idx_habit_logs_day ON habit_logs (day);
