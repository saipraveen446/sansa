"""Weekly and monthly habit reports, laid out like a monthly tracker sheet:
Week 1 = days 1-7, Week 2 = 8-14, Week 3 = 15-21, Week 4 = 22-28, Week 5 = 29-end
(only in months that have it), then a month summary.

Numbers are computed from check-ins. Written reflections (wins, distraction, goals...)
are stored per period in habit_reviews; each comes with a suggestion drafted from data.
"""

import calendar
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.skills.habits.models import Habit, HabitReview
from app.skills.habits.schemas import HabitRate, MonthReport, ReportBlock
from app.skills.habits.service import _done_days, best_streak, habit_start, list_habits, scores_between, today_local

PRODUCTIVE_THRESHOLD = 0.7  # a "productive day" = at least 70% of habits done

WEEK_FIELDS = ("wins", "improved", "needs_improvement", "distraction", "learning", "goals")
MONTH_FIELDS = ("achievements", "learnings", "focus")


def _days(start: date, end: date):
    cursor = start
    while cursor <= end:
        yield cursor
        cursor += timedelta(days=1)


def _pct(rate: float) -> str:
    return f"{round(rate * 100)}%"


def _rates(habits: list[Habit], logs: dict[UUID, set[date]], starts: dict[UUID, date], start: date, end: date) -> list[HabitRate]:
    out = []
    for habit in habits:
        first = max(start, starts[habit.id])
        if first > end:
            continue
        possible = (end - first).days + 1
        done = sum(1 for day in logs.get(habit.id, set()) if first <= day <= end)
        out.append(HabitRate(name=habit.name, icon=habit.icon, done=done, possible=possible, rate=round(done / possible, 4)))
    return out


def _label(rate: HabitRate) -> str:
    return f"{rate.icon} {rate.name}".strip()


def _block(
    *,
    kind: str,
    index: int,
    label: str,
    start: date,
    end: date,
    prev: tuple[date, date],
    today: date,
    habits: list[Habit],
    logs: dict[UUID, set[date]],
    starts: dict[UUID, date],
    scores: dict[date, int],
    fields: dict[str, str],
) -> ReportBlock:
    eff_end = min(end, today)
    started = start <= today
    rates = _rates(habits, logs, starts, start, eff_end) if started else []
    done = sum(r.done for r in rates)
    possible = sum(r.possible for r in rates)

    productive = 0
    for day in _days(start, eff_end) if started else []:
        active = [h for h in habits if starts[h.id] <= day]
        if active:
            hit = sum(1 for h in active if day in logs.get(h.id, set()))
            if hit / len(active) >= PRODUCTIVE_THRESHOLD:
                productive += 1

    period_scores = [score for day, score in scores.items() if start <= day <= eff_end]
    ranked = sorted((r for r in rates if r.possible), key=lambda r: (r.rate, r.done), reverse=True)
    best = ranked[0] if ranked else None
    weakest = ranked[-1] if len(ranked) > 1 else None

    suggestions: dict[str, str] = {}
    if ranked:
        wins = [f"{_label(r)} {r.done}/{r.possible} ({_pct(r.rate)})" for r in ranked if r.rate >= 0.8][:6]
        weak = [f"{_label(r)} {_pct(r.rate)}" for r in reversed(ranked) if r.rate < 0.5][:6]
        prev_rates = {r.name: r for r in _rates(habits, logs, starts, prev[0], prev[1])}
        improved = [
            f"{_label(r)} {_pct(prev_rates[r.name].rate)} → {_pct(r.rate)}"
            for r in ranked
            if r.name in prev_rates and r.rate - prev_rates[r.name].rate >= 0.15
        ][:6]
        most_done = [f"{_label(r)} ×{r.done}" for r in sorted(ranked, key=lambda r: r.done, reverse=True) if r.done][:6]
        focus = [r.name for r in reversed(ranked) if r.rate < PRODUCTIVE_THRESHOLD][:3]
        if kind == "week":
            suggestions = {
                "wins": "; ".join(wins),
                "improved": "; ".join(improved),
                "needs_improvement": "; ".join(weak),
                "distraction": "",
                "learning": ("Practised: " + ", ".join(most_done)) if most_done else "",
                "goals": f"Get {', '.join(focus)} to 70%+" if focus else "",
            }
        else:
            streaks = sorted(
                ((best_streak({d for d in logs.get(h.id, set()) if start <= d <= eff_end}), h.name) for h in habits),
                reverse=True,
            )
            achievements = []
            if best:
                achievements.append(f"Best habit: {_label(best)} at {_pct(best.rate)}")
            if streaks and streaks[0][0] > 1:
                achievements.append(f"Longest streak: {streaks[0][0]} days of {streaks[0][1]}")
            achievements.append(f"{productive} productive days")
            suggestions = {
                "achievements": "; ".join(achievements),
                "learnings": ("Most practised: " + ", ".join(most_done)) if most_done else "",
                "focus": ", ".join(focus),
            }

    return ReportBlock(
        kind=kind,
        index=index,
        label=label,
        start=start,
        end=end,
        started=started,
        done=done,
        possible=possible,
        rate=round(done / possible, 4) if possible else None,
        productivity_avg=round(sum(period_scores) / len(period_scores), 1) if period_scores else None,
        productivity_days=len(period_scores),
        productive_days=productive,
        best_habit=best,
        weakest_habit=weakest,
        habits=ranked,
        suggestions=suggestions,
        fields=fields,
    )


def week_ranges(year: int, month: int) -> list[tuple[int, date, date]]:
    last = calendar.monthrange(year, month)[1]
    ranges = []
    for index, first_day in enumerate(range(1, last + 1, 7), start=1):
        ranges.append((index, date(year, month, first_day), date(year, month, min(first_day + 6, last))))
    return ranges


async def month_report(session: AsyncSession, year: int, month: int) -> MonthReport:
    today = today_local()
    month_start = date(year, month, 1)
    month_end = date(year, month, calendar.monthrange(year, month)[1])
    prev_month_end = month_start - timedelta(days=1)
    prev_month_start = prev_month_end.replace(day=1)

    habits = await list_habits(session)
    logs = await _done_days(session, [h.id for h in habits])
    starts = {h.id: habit_start(h, logs.get(h.id, set())) for h in habits}
    scores = await scores_between(session, prev_month_start, month_end)

    reviews = await session.execute(
        select(HabitReview).where(HabitReview.period_start >= month_start, HabitReview.period_start <= month_end)
    )
    saved = {(r.kind, r.period_start): r.fields or {} for r in reviews.scalars().all()}

    common = dict(today=today, habits=habits, logs=logs, starts=starts, scores=scores)
    weeks = []
    for index, start, end in week_ranges(year, month):
        length = (end - start).days + 1
        prev = (start - timedelta(days=length), start - timedelta(days=1))
        weeks.append(
            _block(
                kind="week",
                index=index,
                label=f"Week {index} (Days {start.day}–{end.day})",
                start=start,
                end=end,
                prev=prev,
                fields=saved.get(("week", start), {}),
                **common,
            )
        )
    summary = _block(
        kind="month",
        index=1,
        label=f"{calendar.month_name[month]} {year} summary",
        start=month_start,
        end=month_end,
        prev=(prev_month_start, prev_month_end),
        fields=saved.get(("month", month_start), {}),
        **common,
    )
    return MonthReport(
        month=f"{year:04d}-{month:02d}",
        productive_threshold=PRODUCTIVE_THRESHOLD,
        weeks=weeks,
        summary=summary,
    )


async def save_review(session: AsyncSession, kind: str, period_start: date, fields: dict[str, str]) -> dict[str, str]:
    allowed = WEEK_FIELDS if kind == "week" else MONTH_FIELDS
    clean = {key: (value or "").strip()[:4000] for key, value in fields.items() if key in allowed}
    result = await session.execute(
        select(HabitReview).where(HabitReview.kind == kind, HabitReview.period_start == period_start)
    )
    review = result.scalars().first()
    if not review:
        review = HabitReview(kind=kind, period_start=period_start, fields={})
        session.add(review)
    review.fields = {**(review.fields or {}), **clean}
    await session.commit()
    return review.fields
