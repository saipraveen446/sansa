from html import escape
from uuid import UUID

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from app.database import SessionLocal
from app.skills.habits.service import (
    delete_habit,
    habit_stats,
    habits_with_progress,
    set_done,
    set_score,
    today_local,
    toggle_today,
)
from app.skills.habits.skill import report_text, stats_text, today_text


def _today_markup(items) -> InlineKeyboardMarkup | None:
    if not items:
        return None
    rows = [
        [
            InlineKeyboardButton(
                f"{'✅' if item.done_today else '⬜'} {item.name[:28]}",
                callback_data=f"habit:tog:{item.id}",
            )
        ]
        for item in items[:12]
    ]
    return InlineKeyboardMarkup(rows)


async def show_habits(update: Update, context: ContextTypes.DEFAULT_TYPE, *, deleting: bool = False) -> None:
    async with SessionLocal() as session:
        _, items = await habits_with_progress(session)
    target = update.effective_message
    if deleting:
        if not items:
            await target.reply_text("No habits yet.")
            return
        keyboard = [
            [InlineKeyboardButton(f"🗑 {item.name[:28]}", callback_data=f"habit:del:{item.id}")]
            for item in items[:12]
        ]
        await target.reply_text("Tap a habit to delete it and its history.", reply_markup=InlineKeyboardMarkup(keyboard))
        return
    await target.reply_text(today_text(items), parse_mode=ParseMode.HTML, reply_markup=_today_markup(items))


async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE, period: str) -> None:
    async with SessionLocal() as session:
        stats = await habit_stats(session, period)
    await update.effective_message.reply_text(stats_text(stats), parse_mode=ParseMode.HTML)


async def toggle_habit(update: Update, habit_id: str) -> None:
    async with SessionLocal() as session:
        habit, _ = await toggle_today(session, UUID(habit_id))
        _, items = await habits_with_progress(session)
    message = update.effective_message
    if not habit:
        await message.reply_text("That habit is already gone.")
        return
    # Refresh the same message so the checklist stays in one place.
    try:
        await message.edit_text(today_text(items), parse_mode=ParseMode.HTML, reply_markup=_today_markup(items))
    except Exception:
        await message.reply_text(today_text(items), parse_mode=ParseMode.HTML, reply_markup=_today_markup(items))


async def remove_habit_by_id(update: Update, habit_id: str) -> None:
    async with SessionLocal() as session:
        deleted = await delete_habit(session, UUID(habit_id))
    target = update.effective_message
    if not deleted:
        await target.reply_text("That habit is already gone.")
        return
    await target.reply_text(f"Deleted habit: {escape(deleted.name)}")


async def done_from_nudge(update: Update, habit_id: str) -> None:
    """✅ button under a reminder: mark done (never un-mark) and drop that button."""
    async with SessionLocal() as session:
        habit = await set_done(session, UUID(habit_id), None, True)
        _, items = await habits_with_progress(session)
    message = update.effective_message
    if not habit:
        await message.reply_text("That habit is already gone.")
        return
    markup = message.reply_markup
    if markup:
        rows = [row for row in markup.inline_keyboard if not any(b.callback_data == f"habit:ok:{habit_id}" for b in row)]
        try:
            await message.edit_reply_markup(InlineKeyboardMarkup(rows) if rows else None)
        except Exception:
            pass
    current = next((item for item in items if item.id == habit.id), None)
    streak = f" · 🔥 {current.current_streak}" if current and current.current_streak > 1 else ""
    left = sum(1 for item in items if not item.done_today)
    tail = "All habits done today 🎉" if not left else f"{left} left today"
    await message.reply_text(f"✅ {escape(habit.name)}{streak}\n{tail}", parse_mode=ParseMode.HTML)


def score_markup() -> InlineKeyboardMarkup:
    numbers = [InlineKeyboardButton(str(n), callback_data=f"habit:score:{n}") for n in range(1, 11)]
    return InlineKeyboardMarkup([numbers[:5], numbers[5:]])


async def ask_score(update: Update) -> None:
    await update.effective_message.reply_text("📝 Rate today's productivity (/10):", reply_markup=score_markup())


async def save_score(update: Update, value: str) -> None:
    score = max(0, min(10, int(value)))
    async with SessionLocal() as session:
        await set_score(session, today_local(), score)
    message = update.effective_message
    try:
        await message.edit_text(f"📝 Productivity score for today: <b>{score}/10</b>", parse_mode=ParseMode.HTML)
    except Exception:
        await message.reply_text(f"📝 Productivity score for today: {score}/10")


async def show_report(update: Update) -> None:
    from app.skills.habits.reports import month_report

    today = today_local()
    async with SessionLocal() as session:
        report = await month_report(session, today.year, today.month)
    block = next((w for w in report.weeks if w.start <= today <= w.end), report.weeks[-1])
    await update.effective_message.reply_text(report_text(block), parse_mode=ParseMode.HTML)


def register_handlers(application) -> None:
    return None
