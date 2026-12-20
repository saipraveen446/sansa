import re
from datetime import time
from html import escape

from app.database import SessionLocal
from app.origin import record_origin
from app.skills.base import Skill, SkillResult
from app.skills.habits.schemas import HabitCreate, HabitUpdate
from app.skills.habits.service import (
    create_habit,
    delete_habit,
    find_habit,
    habit_stats,
    habits_with_progress,
    set_done,
    set_score,
    today_local,
    update_habit,
)

_PERIOD_WORDS = {
    "week": "week",
    "weekly": "week",
    "7": "week",
    "month": "month",
    "monthly": "month",
    "30": "month",
    "quarter": "quarter",
    "quarterly": "quarter",
    "90": "quarter",
    "year": "year",
    "yearly": "year",
    "annual": "year",
    "365": "year",
}
_PERIOD_LABELS = {"week": "last 7 days", "month": "last 30 days", "quarter": "last 90 days", "year": "last 365 days"}
_LIST_WORDS = {"", "list", "today", "habits", "my habits", "show", "check", "checkin", "check-in", "status"}
_ADD_PREFIX = re.compile(r"^(add|new|create|track|start)\s+(habit\s+)?", re.IGNORECASE)
_DONE_PREFIX = re.compile(r"^(done|did|completed?|finished|tick|check)\s+", re.IGNORECASE)
_DONE_SUFFIX = re.compile(r"\s+(done|completed|finished|✅)$", re.IGNORECASE)
_UNDO_PREFIX = re.compile(r"^(undo|uncheck|untick|missed)\s+", re.IGNORECASE)
_DELETE_PREFIX = re.compile(r"^(delete|remove|drop|stop)\s+(habit\s+)?", re.IGNORECASE)
_REMIND = re.compile(r"^(?:remind|reminder|alert|nudge)\s+(.+?)\s+(?:at\s+)?(off|none|\d{1,2}(?::\d{2})?\s*(?:am|pm)?)$", re.IGNORECASE)
_SCORE = re.compile(r"^(?:score|productivity|productivity score|rate my day)\s*(?:is\s*)?(\d{1,2})(?:\s*/\s*10)?$", re.IGNORECASE)
_CLOCK = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", re.IGNORECASE)


def parse_clock(text: str) -> time | None:
    """'18:00', '6pm', '6:30 pm', '7' (7am) -> time. Returns None if invalid."""
    match = _CLOCK.match(text.strip())
    if not match:
        return None
    hour, minute, meridiem = int(match.group(1)), int(match.group(2) or 0), (match.group(3) or "").lower()
    if meridiem == "pm" and hour < 12:
        hour += 12
    if meridiem == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def clock(value: time | None) -> str:
    return value.strftime("%I:%M %p").lstrip("0") if value else "no reminder"


def report_text(block) -> str:
    title = f"<b>📊 {escape(block.label)}</b>"
    if not block.started:
        return f"{title}\nThis week has not started yet."
    if block.rate is None:
        return f"{title}\nNo habits were being tracked this week yet."
    rate = round((block.rate or 0) * 100)
    lines = [
        title,
        f"Weekly completion: {bar(block.rate or 0)} <b>{rate}%</b> ({block.done}/{block.possible})",
        f"Productive days (≥70%): {block.productive_days}",
        f"Productivity score: {block.productivity_avg if block.productivity_avg is not None else 'N/A'}"
        + (f" (avg of {block.productivity_days} days)" if block.productivity_days else ""),
    ]
    if block.best_habit:
        lines.append(f"Best: {escape(block.best_habit.name)} {round(block.best_habit.rate * 100)}%")
    if block.weakest_habit:
        lines.append(f"Weakest: {escape(block.weakest_habit.name)} {round(block.weakest_habit.rate * 100)}%")
    names = {"wins": "Wins", "improved": "Improved", "needs_improvement": "Needs improvement", "learning": "Learning", "goals": "Goals"}
    for key, name in names.items():
        text = block.fields.get(key) or block.suggestions.get(key)
        if text:
            lines.append(f"\n<b>{name}</b>: {escape(text)}")
    lines.append("\nWrite your reflections in the dashboard → Habits → Reports.")
    return "\n".join(lines)


def bar(rate: float, width: int = 10) -> str:
    filled = round(rate * width)
    return "▓" * filled + "░" * (width - filled)


def _label(item) -> str:
    return escape(f"{item.icon} {item.name}".strip())


def stats_text(stats) -> str:
    title = f"<b>Habit stats — {_PERIOD_LABELS[stats.period]}</b>"
    if not stats.habit_count:
        return f"{title}\nNo habits yet. Add one: <code>habit add drink water</code>"
    lines = [
        title,
        f"{bar(stats.rate)} <b>{round(stats.rate * 100)}%</b> ({stats.total_done}/{stats.total_possible} check-ins)",
    ]
    if stats.previous_rate is not None:
        delta = round((stats.rate - stats.previous_rate) * 100)
        arrow = "▲" if delta > 0 else "▼" if delta < 0 else "＝"
        lines.append(f"{arrow} {abs(delta)} pts vs previous period")
    lines.append(f"Perfect days: {stats.perfect_days}")
    if stats.best_current_streak_habit:
        lines.append(f"Top streak: 🔥 {stats.best_current_streak} days — {stats.best_current_streak_habit}")
    lines.append("")
    for item in stats.habits:
        lines.append(
            f"{_label(item)}\n  {bar(item.rate, 8)} {round(item.rate * 100)}% · "
            f"{item.done}/{item.possible} · 🔥 {item.current_streak} (best {item.best_streak})"
        )
    return "\n".join(lines)


def today_text(items) -> str:
    if not items:
        return "No habits yet. Add one: <code>habit add drink water</code>"
    done = sum(1 for item in items if item.done_today)
    lines = [f"<b>Habits today</b> — {done}/{len(items)} done"]
    for item in items:
        mark = "✅" if item.done_today else "⬜"
        streak = f" · 🔥 {item.current_streak}" if item.current_streak else ""
        lines.append(f"{mark} {_label(item)}{streak}")
    return "\n".join(lines)


class HabitsSkill(Skill):
    id = "habits"
    name = "Habits"
    description = "Track daily habits: add habits, check them off each day, and see weekly / monthly streaks and completion rates."
    ready = True
    keywords = ("habit", "habits", "streak", "streaks")
    examples = ("habit add drink water", "habit done meditate", "habit remind workout 6pm", "habit score 8", "habit report")
    commands = ("/habits",)

    async def parse(self, text: str) -> SkillResult:
        raw = text.strip()
        lowered = raw.lower()

        def result(action: str, **data) -> SkillResult:
            return SkillResult(skill_id=self.id, ok=True, message=action, data={"action": action, **data})

        if lowered in _LIST_WORDS:
            return result("list")

        words = lowered.replace(":", " ").split()
        if "report" in words or "review" in words:
            return result("report")
        score = _SCORE.match(raw)
        if score:
            value = int(score.group(1))
            if value > 10:
                return SkillResult(skill_id=self.id, ok=False, message="Productivity score is out of 10. Try: habit score 8")
            return result("score", score=value)
        remind = _REMIND.match(raw)
        if remind:
            when = remind.group(2).lower()
            parsed_time = None if when in {"off", "none"} else parse_clock(when)
            if when not in {"off", "none"} and parsed_time is None:
                return SkillResult(skill_id=self.id, ok=False, message="I could not read that time. Try: habit remind workout 6:30pm")
            return result("remind", query=remind.group(1).strip(), remind_at=parsed_time.isoformat() if parsed_time else None)
        if words and words[0] in {"stats", "stat", "summary", "dashboard", "progress"} | set(_PERIOD_WORDS):
            period = next((_PERIOD_WORDS[word] for word in words if word in _PERIOD_WORDS), "week")
            return result("stats", period=period)

        if _ADD_PREFIX.match(raw):
            name = _ADD_PREFIX.sub("", raw).strip()
            if not name:
                return SkillResult(skill_id=self.id, ok=False, message="Tell me the habit. Try: habit add drink water")
            return result("create", name=name[:120])
        if _DELETE_PREFIX.match(raw):
            return result("delete", query=_DELETE_PREFIX.sub("", raw).strip())
        if _UNDO_PREFIX.match(raw):
            return result("undo", query=_UNDO_PREFIX.sub("", raw).strip())
        if _DONE_PREFIX.match(raw):
            return result("done", query=_DONE_PREFIX.sub("", raw).strip())
        if _DONE_SUFFIX.search(raw):
            return result("done", query=_DONE_SUFFIX.sub("", raw).strip())
        # A bare name: check it off if it exists, otherwise create it.
        return result("auto", query=raw[:120])

    async def execute(self, parsed: SkillResult, *, telegram_user_id: str | None = None) -> SkillResult:
        data = parsed.data or {}
        action = data.get("action")

        def reply(message: str, ok: bool = True) -> SkillResult:
            return SkillResult(skill_id=self.id, ok=ok, message=message, data=data)

        async with SessionLocal() as session:
            if action == "list":
                _, items = await habits_with_progress(session)
                return reply(today_text(items))
            if action == "stats":
                return reply(stats_text(await habit_stats(session, data.get("period") or "week")))
            if action == "create":
                return await self._create(session, data["name"], telegram_user_id, parsed)
            if action == "score":
                await set_score(session, today_local(), data["score"])
                return reply(f"📝 Productivity score for today: <b>{data['score']}/10</b>")
            if action == "report":
                from app.skills.habits.reports import month_report

                today = today_local()
                report = await month_report(session, today.year, today.month)
                block = next((w for w in report.weeks if w.start <= today <= w.end), report.weeks[-1])
                return reply(report_text(block))

            query = data.get("query") or ""
            habit = await find_habit(session, query)
            if action == "auto" and not habit:
                return await self._create(session, query, telegram_user_id, parsed)
            if not habit:
                return reply(f"I could not find a habit matching “{escape(query)}”.", ok=False)
            if action == "delete":
                await delete_habit(session, habit.id)
                return reply(f"Deleted habit: {escape(habit.name)}")
            if action == "undo":
                await set_done(session, habit.id, None, False)
                return reply(f"Unchecked today: {escape(habit.name)}")
            if action == "remind":
                value = time.fromisoformat(data["remind_at"]) if data.get("remind_at") else None
                await update_habit(session, habit.id, HabitUpdate(remind_at=value))
                if value is None:
                    return reply(f"Reminder off for {escape(habit.name)}.")
                return reply(f"⏰ {escape(habit.name)}: I'll nudge you at <b>{clock(value)}</b> if it is not done.")

            await set_done(session, habit.id, None, True)
            _, items = await habits_with_progress(session)
        current = next((item for item in items if item.id == habit.id), None)
        streak = f"\n🔥 {current.current_streak}-day streak" if current and current.current_streak > 1 else ""
        left = sum(1 for item in items if not item.done_today)
        tail = "\nAll habits done today 🎉" if not left else f"\n{left} left today"
        return reply(f"✅ {escape(habit.name)}{streak}{tail}")

    async def _create(self, session, name: str, telegram_user_id: str | None, parsed: SkillResult) -> SkillResult:
        source, tid = record_origin(telegram_user_id)
        habit = await create_habit(
            session,
            HabitCreate(name=name, source=source, telegram_user_id=tid, raw_message=name),
        )
        return SkillResult(
            skill_id=self.id,
            ok=True,
            message=f"Habit added: <b>{escape(habit.name)}</b>\nCheck it off daily with <code>habit done {escape(habit.name)}</code>.",
            data={"id": str(habit.id), **(parsed.data or {})},
            payload=habit,
        )


habits_skill = HabitsSkill()
