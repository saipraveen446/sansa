from collections import defaultdict
from datetime import date, time, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.origin import record_origin
from app.skills.habits.models import Habit, HabitDay, HabitLog, HabitNote
from app.skills.habits.schemas import (
    BoardHabit,
    BoardOut,
    DayPoint,
    HabitCreate,
    HabitOut,
    HabitPeriodStat,
    HabitStatsOut,
    HabitUpdate,
)
from app.time import now_local

PERIOD_DAYS = {"week": 7, "month": 30, "quarter": 90, "year": 365}


def today_local() -> date:
    return now_local().date()


def _already_past(remind_at: time | None) -> bool:
    """True when today's reminder time has gone by. A habit created or re-timed
    after its time should not fire a nudge straight away."""
    return remind_at is not None and now_local().time().replace(tzinfo=None) >= remind_at


# ---------- pure helpers (no DB) ----------


def current_streak(days: set[date], today: date) -> int:
    """Consecutive done days ending today. If today is not done yet, the run
    ending yesterday still counts, so a streak does not drop to 0 at midnight."""
    cursor = today if today in days else today - timedelta(days=1)
    count = 0
    while cursor in days:
        count += 1
        cursor -= timedelta(days=1)
    return count


def best_streak(days: set[date]) -> int:
    best = run = 0
    previous: date | None = None
    for day in sorted(days):
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        best = max(best, run)
        previous = day
    return best


def habit_start(habit: Habit, days: set[date]) -> date:
    """First day a habit counts toward its rate: its creation day, or an earlier
    back-filled check-in."""
    created = habit.created_at.astimezone(now_local().tzinfo).date()
    return min([created, *days]) if days else created


def _rate(done: int, possible: int) -> float:
    return round(done / possible, 4) if possible else 0.0


def period_window(period: str, today: date) -> tuple[date, date]:
    """Rolling window ending today, inclusive: week = last 7 days, etc."""
    length = PERIOD_DAYS[period]
    return today - timedelta(days=length - 1), today


# ---------- habits ----------


async def create_habit(session: AsyncSession, payload: HabitCreate) -> Habit:
    source, telegram_user_id = record_origin(payload.telegram_user_id, payload.source)
    habit = Habit(
        source=source,
        telegram_user_id=telegram_user_id,
        name=payload.name.strip(),
        icon=(payload.icon or "").strip(),
        remind_at=payload.remind_at,
        last_nudged_on=today_local() if _already_past(payload.remind_at) else None,
        raw_message=payload.raw_message,
    )
    session.add(habit)
    await session.commit()
    await session.refresh(habit)
    return habit


async def list_habits(session: AsyncSession, *, include_archived: bool = False) -> list[Habit]:
    query = select(Habit).order_by(Habit.created_at)
    if not include_archived:
        query = query.where(Habit.is_archived.is_(False))
    result = await session.execute(query)
    return list(result.scalars().all())


async def update_habit(session: AsyncSession, habit_id: UUID, payload: HabitUpdate) -> Habit | None:
    habit = await session.get(Habit, habit_id)
    if not habit:
        return None
    if payload.name is not None:
        habit.name = payload.name.strip()
    if payload.icon is not None:
        habit.icon = payload.icon.strip()
    if payload.is_archived is not None:
        habit.is_archived = payload.is_archived
    if "remind_at" in payload.model_fields_set:
        habit.remind_at = payload.remind_at
        habit.last_nudged_on = today_local() if _already_past(payload.remind_at) else None
    await session.commit()
    await session.refresh(habit)
    return habit


async def delete_habit(session: AsyncSession, habit_id: UUID) -> Habit | None:
    habit = await session.get(Habit, habit_id)
    if not habit:
        return None
    await session.execute(delete(HabitLog).where(HabitLog.habit_id == habit_id))
    await session.execute(delete(HabitNote).where(HabitNote.habit_id == habit_id))
    await session.delete(habit)
    await session.commit()
    return habit


async def find_habit(session: AsyncSession, query_text: str) -> Habit | None:
    """Match by list number (1-based) or by name: exact first, then substring."""
    habits = await list_habits(session)
    needle = query_text.strip().lower()
    if not needle:
        return None
    if needle.isdigit():
        index = int(needle) - 1
        return habits[index] if 0 <= index < len(habits) else None
    exact = next((item for item in habits if item.name.lower() == needle), None)
    if exact:
        return exact
    return next(
        (item for item in habits if needle in item.name.lower() or item.name.lower() in needle),
        None,
    )


# ---------- check-ins ----------


async def set_done(session: AsyncSession, habit_id: UUID, day: date | None, done: bool) -> Habit | None:
    habit = await session.get(Habit, habit_id)
    if not habit:
        return None
    day = day or today_local()
    existing = await session.execute(
        select(HabitLog).where(HabitLog.habit_id == habit_id, HabitLog.day == day)
    )
    log = existing.scalars().first()
    if done and not log:
        session.add(HabitLog(habit_id=habit_id, day=day))
    elif not done and log:
        await session.delete(log)
    await session.commit()
    return habit


async def toggle_today(session: AsyncSession, habit_id: UUID) -> tuple[Habit | None, bool]:
    today = today_local()
    existing = await session.execute(
        select(HabitLog.id).where(HabitLog.habit_id == habit_id, HabitLog.day == today)
    )
    now_done = existing.first() is None
    habit = await set_done(session, habit_id, today, now_done)
    return habit, now_done


async def _done_days(session: AsyncSession, habit_ids: list[UUID]) -> dict[UUID, set[date]]:
    days: dict[UUID, set[date]] = defaultdict(set)
    if not habit_ids:
        return days
    result = await session.execute(
        select(HabitLog.habit_id, HabitLog.day).where(HabitLog.habit_id.in_(habit_ids))
    )
    for habit_id, day in result.all():
        days[habit_id].add(day)
    return days


async def set_note(session: AsyncSession, habit_id: UUID, day: date, note: str) -> Habit | None:
    """Save a remark for one habit on one day; an empty note removes it."""
    habit = await session.get(Habit, habit_id)
    if not habit:
        return None
    note = note.strip()
    existing = await session.execute(
        select(HabitNote).where(HabitNote.habit_id == habit_id, HabitNote.day == day)
    )
    row = existing.scalars().first()
    if note and row:
        row.note = note
    elif note:
        session.add(HabitNote(habit_id=habit_id, day=day, note=note))
    elif row:
        await session.delete(row)
    await session.commit()
    return habit


async def _notes(session: AsyncSession, habit_ids: list[UUID], start: date, end: date) -> dict[UUID, dict[date, str]]:
    notes: dict[UUID, dict[date, str]] = defaultdict(dict)
    if not habit_ids:
        return notes
    result = await session.execute(
        select(HabitNote.habit_id, HabitNote.day, HabitNote.note).where(
            HabitNote.habit_id.in_(habit_ids), HabitNote.day >= start, HabitNote.day <= end
        )
    )
    for habit_id, day, note in result.all():
        notes[habit_id][day] = note
    return notes


# ---------- read models ----------


async def habits_with_progress(session: AsyncSession, *, include_archived: bool = False) -> tuple[date, list[HabitOut]]:
    today = today_local()
    habits = await list_habits(session, include_archived=include_archived)
    logs = await _done_days(session, [item.id for item in habits])
    notes = await _notes(session, [item.id for item in habits], today, today)
    week_start = today - timedelta(days=6)
    out = []
    for habit in habits:
        days = logs.get(habit.id, set())
        out.append(
            HabitOut(
                id=habit.id,
                source=habit.source,
                telegram_user_id=habit.telegram_user_id,
                name=habit.name,
                icon=habit.icon,
                is_archived=habit.is_archived,
                remind_at=habit.remind_at,
                created_at=habit.created_at,
                done_today=today in days,
                recent_days=sorted(day for day in days if week_start <= day <= today),
                note_today=notes.get(habit.id, {}).get(today, ""),
                current_streak=current_streak(days, today),
                best_streak=best_streak(days),
                total_done=len(days),
            )
        )
    return today, out


def board_window(view: str, anchor: date) -> tuple[date, date]:
    """Calendar week (Mon–Sun) or calendar month that contains anchor."""
    if view == "month":
        start = anchor.replace(day=1)
        next_month = (start + timedelta(days=32)).replace(day=1)
        return start, next_month - timedelta(days=1)
    start = anchor - timedelta(days=anchor.weekday())
    return start, start + timedelta(days=6)


async def habit_board(session: AsyncSession, view: str = "week", anchor: date | None = None) -> BoardOut:
    today = today_local()
    start, end = board_window(view, anchor or today)
    habits = await list_habits(session)
    ids = [item.id for item in habits]
    logs = await _done_days(session, ids)
    notes = await _notes(session, ids, start, end)
    last = min(end, today)
    rows = []
    for habit in habits:
        days = logs.get(habit.id, set())
        first = max(start, habit_start(habit, days))
        in_range = sorted(day for day in days if start <= day <= end)
        rows.append(
            BoardHabit(
                id=habit.id,
                done_days=in_range,
                notes=notes.get(habit.id, {}),
                done=len(in_range),
                possible=max(0, (last - first).days + 1),
            )
        )
    return BoardOut(
        view=view,
        start=start,
        end=end,
        today=today,
        days=[start + timedelta(days=i) for i in range((end - start).days + 1)],
        habits=rows,
    )


def _window_totals(habits: list[Habit], logs: dict[UUID, set[date]], start: date, end: date) -> tuple[int, int]:
    done = possible = 0
    for habit in habits:
        days = logs.get(habit.id, set())
        first = max(start, habit_start(habit, days))
        if first > end:
            continue
        possible += (end - first).days + 1
        done += sum(1 for day in days if first <= day <= end)
    return done, possible


async def habit_stats(session: AsyncSession, period: str = "week") -> HabitStatsOut:
    today = today_local()
    start, end = period_window(period, today)
    habits = await list_habits(session)
    logs = await _done_days(session, [item.id for item in habits])

    starts = {habit.id: habit_start(habit, logs.get(habit.id, set())) for habit in habits}

    per_habit: list[HabitPeriodStat] = []
    for habit in habits:
        days = logs.get(habit.id, set())
        first = max(start, starts[habit.id])
        possible = (end - first).days + 1 if first <= end else 0
        in_window = sorted(day for day in days if start <= day <= end)
        per_habit.append(
            HabitPeriodStat(
                id=habit.id,
                name=habit.name,
                icon=habit.icon,
                done=len(in_window),
                possible=possible,
                rate=_rate(len(in_window), possible),
                current_streak=current_streak(days, today),
                best_streak=best_streak(days),
                days=in_window,
            )
        )

    series: list[DayPoint] = []
    perfect = 0
    cursor = start
    while cursor <= end:
        active = [habit for habit in habits if starts[habit.id] <= cursor]
        done = sum(1 for habit in active if cursor in logs.get(habit.id, set()))
        total = len(active)
        if total and done == total:
            perfect += 1
        series.append(DayPoint(day=cursor, done=done, total=total, rate=_rate(done, total)))
        cursor += timedelta(days=1)

    total_done = sum(item.done for item in per_habit)
    total_possible = sum(item.possible for item in per_habit)

    length = PERIOD_DAYS[period]
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=length - 1)
    prev_done, prev_possible = _window_totals(habits, logs, prev_start, prev_end)

    leader = max(per_habit, key=lambda item: item.current_streak, default=None)
    return HabitStatsOut(
        period=period,
        start=start,
        end=end,
        today=today,
        habit_count=len(habits),
        total_done=total_done,
        total_possible=total_possible,
        rate=_rate(total_done, total_possible),
        perfect_days=perfect,
        best_current_streak=leader.current_streak if leader else 0,
        best_current_streak_habit=leader.name if leader and leader.current_streak else None,
        previous_rate=_rate(prev_done, prev_possible) if prev_possible else None,
        series=series,
        habits=sorted(per_habit, key=lambda item: item.rate, reverse=True),
    )


# ---------- productivity score ----------


async def get_score(session: AsyncSession, day: date) -> int | None:
    row = await session.get(HabitDay, day)
    return row.productivity_score if row else None


async def set_score(session: AsyncSession, day: date, score: int | None) -> HabitDay:
    row = await session.get(HabitDay, day)
    if not row:
        row = HabitDay(day=day)
        session.add(row)
    row.productivity_score = score
    await session.commit()
    await session.refresh(row)
    return row


async def scores_between(session: AsyncSession, start: date, end: date) -> dict[date, int]:
    result = await session.execute(
        select(HabitDay.day, HabitDay.productivity_score).where(
            HabitDay.day >= start, HabitDay.day <= end, HabitDay.productivity_score.is_not(None)
        )
    )
    return {day: score for day, score in result.all()}


# ---------- reminders ----------


async def habits_to_nudge(session: AsyncSession) -> list[Habit]:
    """Active habits whose reminder time has passed today, not done today, not yet nudged today."""
    current = now_local()
    today = current.date()
    result = await session.execute(
        select(Habit)
        .where(
            Habit.is_archived.is_(False),
            Habit.remind_at.is_not(None),
            Habit.remind_at <= current.time().replace(tzinfo=None),
            (Habit.last_nudged_on.is_(None)) | (Habit.last_nudged_on < today),
        )
        .order_by(Habit.remind_at, Habit.created_at)
    )
    habits = list(result.scalars().all())
    if not habits:
        return []
    done = await session.execute(
        select(HabitLog.habit_id).where(HabitLog.day == today, HabitLog.habit_id.in_([h.id for h in habits]))
    )
    done_ids = {row[0] for row in done.all()}
    return [habit for habit in habits if habit.id not in done_ids]


async def mark_nudged(session: AsyncSession, habits: list[Habit]) -> None:
    today = today_local()
    for habit in habits:
        habit.last_nudged_on = today
    await session.commit()
