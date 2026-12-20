from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Period = Literal["week", "month", "quarter", "year"]


class HabitCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    icon: str = Field(default="", max_length=16)
    remind_at: time | None = None
    source: str = "web"
    telegram_user_id: str = ""
    raw_message: str | None = None


class HabitUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    icon: str | None = Field(default=None, max_length=16)
    is_archived: bool | None = None
    remind_at: time | None = None  # send null explicitly to turn the reminder off


class HabitCheck(BaseModel):
    day: date | None = None  # defaults to today in APP_TIMEZONE
    done: bool = True


class HabitOut(BaseModel):
    id: UUID
    source: str
    telegram_user_id: str
    name: str
    icon: str
    is_archived: bool
    remind_at: time | None = None
    created_at: datetime
    done_today: bool = False
    recent_days: list[date] = []  # done days in the last 7 days, today included
    note_today: str = ""
    current_streak: int = 0
    best_streak: int = 0
    total_done: int = 0


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=500)  # empty clears the remark


BoardView = Literal["week", "month"]


class BoardHabit(BaseModel):
    id: UUID
    done_days: list[date]
    notes: dict[date, str]
    done: int
    possible: int


class BoardOut(BaseModel):
    view: BoardView
    start: date
    end: date
    today: date
    days: list[date]
    habits: list[BoardHabit]


class HabitListOut(BaseModel):
    today: date
    productivity_score: int | None = None
    habits: list[HabitOut]


class HabitDayIn(BaseModel):
    productivity_score: int | None = Field(default=None, ge=0, le=10)


class HabitDayOut(BaseModel):
    day: date
    productivity_score: int | None


class ReviewIn(BaseModel):
    kind: Literal["week", "month"]
    period_start: date
    fields: dict[str, str]


class HabitRate(BaseModel):
    name: str
    icon: str
    done: int
    possible: int
    rate: float


class ReportBlock(BaseModel):
    kind: Literal["week", "month"]
    index: int
    label: str
    start: date
    end: date
    started: bool
    done: int
    possible: int
    rate: float | None
    productivity_avg: float | None
    productivity_days: int
    productive_days: int
    best_habit: HabitRate | None
    weakest_habit: HabitRate | None
    habits: list[HabitRate]
    suggestions: dict[str, str]
    fields: dict[str, str]


class MonthReport(BaseModel):
    month: str
    productive_threshold: float
    weeks: list[ReportBlock]
    summary: ReportBlock


class HabitPeriodStat(BaseModel):
    id: UUID
    name: str
    icon: str
    done: int
    possible: int
    rate: float
    current_streak: int
    best_streak: int
    days: list[date]


class DayPoint(BaseModel):
    day: date
    done: int
    total: int
    rate: float


class HabitStatsOut(BaseModel):
    period: Period
    start: date
    end: date
    today: date
    habit_count: int
    total_done: int
    total_possible: int
    rate: float
    perfect_days: int
    best_current_streak: int
    best_current_streak_habit: str | None
    previous_rate: float | None
    series: list[DayPoint]
    habits: list[HabitPeriodStat]
