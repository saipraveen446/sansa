"""Telegram nudges for habits not done by their reminder time. One alert per habit per day."""

import logging
from collections import defaultdict
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from app.database import SessionLocal
from app.skills.habits.service import habits_to_nudge, mark_nudged
from app.skills.reminders.notify import send_telegram

logger = logging.getLogger(__name__)


def nudge_markup(habits) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"✅ {h.name[:30]}", callback_data=f"habit:ok:{h.id}")] for h in habits[:20]]
    )


async def dispatch_habit_nudges() -> None:
    async with SessionLocal() as session:
        habits = await habits_to_nudge(session)
        if not habits:
            return
        # One message per chat; habits due at the same time are grouped together.
        by_chat: dict[str, list] = defaultdict(list)
        for habit in habits:
            by_chat[habit.telegram_user_id or ""].append(habit)
        for chat, items in by_chat.items():
            lines = ["⏰ <b>Habit check</b> — not done yet today:"]
            for habit in items:
                when = habit.remind_at.strftime("%I:%M %p").lstrip("0")
                lines.append(f"• {escape(f'{habit.icon} {habit.name}'.strip())} <i>({when})</i>")
            lines.append("\nTap to mark done.")
            try:
                sent = await send_telegram("\n".join(lines), chat or None, reply_markup=nudge_markup(items))
            except Exception:
                logger.exception("Failed to send habit nudge")
                sent = False
            if not sent:
                logger.warning("Habit nudge not delivered for %d habits", len(items))
        # Mark even if delivery failed (e.g. bot offline) so a restart does not spam a backlog.
        await mark_nudged(session, habits)
