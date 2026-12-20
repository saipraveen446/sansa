-- Daily reminder time per habit: nudge on Telegram if not done by then (once per day).
ALTER TABLE habits ADD COLUMN IF NOT EXISTS remind_at TIME;
ALTER TABLE habits ADD COLUMN IF NOT EXISTS last_nudged_on DATE;

-- Per-day Productivity Score (/10).
CREATE TABLE IF NOT EXISTS habit_days (
    day DATE PRIMARY KEY,
    productivity_score SMALLINT CHECK (productivity_score BETWEEN 0 AND 10),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Written reflections for weekly / monthly reports.
CREATE TABLE IF NOT EXISTS habit_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kind VARCHAR(8) NOT NULL,
    period_start DATE NOT NULL,
    fields JSON NOT NULL DEFAULT '{}',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_habit_reviews_kind_start UNIQUE (kind, period_start)
);

CREATE INDEX IF NOT EXISTS idx_habit_reviews_period_start ON habit_reviews (period_start);
