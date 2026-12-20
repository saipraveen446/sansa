import re
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.skills.habits.schemas import (
    BoardOut,
    BoardView,
    HabitCheck,
    HabitCreate,
    HabitDayIn,
    HabitDayOut,
    HabitListOut,
    HabitOut,
    HabitStatsOut,
    HabitUpdate,
    MonthReport,
    NoteIn,
    Period,
    ReviewIn,
)
from app.skills.habits.reports import month_report, save_review
from app.skills.habits.service import (
    create_habit,
    delete_habit,
    get_score,
    habit_board,
    habit_stats,
    habits_with_progress,
    set_done,
    set_note,
    set_score,
    today_local,
    update_habit,
)

router = APIRouter()


async def _one(db: AsyncSession, habit_id: UUID) -> HabitOut:
    _, items = await habits_with_progress(db, include_archived=True)
    found = next((item for item in items if item.id == habit_id), None)
    if not found:
        raise HTTPException(status_code=404, detail="Habit not found")
    return found


@router.get("/habits", response_model=HabitListOut)
async def get_habits(
    include_archived: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    today, items = await habits_with_progress(db, include_archived=include_archived)
    return HabitListOut(today=today, productivity_score=await get_score(db, today), habits=items)


@router.get("/habits/stats", response_model=HabitStatsOut)
async def get_habit_stats(
    period: Period = Query(default="week"),
    db: AsyncSession = Depends(get_db),
):
    return await habit_stats(db, period)


@router.get("/habits/board", response_model=BoardOut)
async def get_board(
    view: BoardView = Query(default="week"),
    day: date | None = Query(default=None, description="Any date inside the week / month to show"),
    db: AsyncSession = Depends(get_db),
):
    return await habit_board(db, view, day)


@router.get("/habits/days/{day}", response_model=HabitDayOut)
async def get_day(day: date, db: AsyncSession = Depends(get_db)):
    return HabitDayOut(day=day, productivity_score=await get_score(db, day))


@router.put("/habits/days/{day}", response_model=HabitDayOut)
async def put_day(day: date, payload: HabitDayIn, db: AsyncSession = Depends(get_db)):
    if day > today_local():
        raise HTTPException(status_code=400, detail="Cannot score a future day")
    row = await set_score(db, day, payload.productivity_score)
    return HabitDayOut(day=row.day, productivity_score=row.productivity_score)


@router.get("/habits/reports", response_model=MonthReport)
async def get_report(month: str | None = Query(default=None), db: AsyncSession = Depends(get_db)):
    if month is None:
        today = today_local()
        year, mon = today.year, today.month
    elif not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=422, detail="month must be YYYY-MM")
    else:
        year, mon = int(month[:4]), int(month[5:])
    return await month_report(db, year, mon)


@router.put("/habits/reviews")
async def put_review(payload: ReviewIn, db: AsyncSession = Depends(get_db)):
    valid = payload.period_start.day == 1 if payload.kind == "month" else payload.period_start.day in {1, 8, 15, 22, 29}
    if not valid:
        raise HTTPException(status_code=422, detail="period_start must be the first day of that week or month")
    return {"fields": await save_review(db, payload.kind, payload.period_start, payload.fields)}


@router.post("/habits", response_model=HabitOut)
async def add_habit(payload: HabitCreate, db: AsyncSession = Depends(get_db)):
    habit = await create_habit(db, payload)
    return await _one(db, habit.id)


@router.patch("/habits/{habit_id}", response_model=HabitOut)
async def edit_habit(habit_id: UUID, payload: HabitUpdate, db: AsyncSession = Depends(get_db)):
    if not await update_habit(db, habit_id, payload):
        raise HTTPException(status_code=404, detail="Habit not found")
    return await _one(db, habit_id)


@router.post("/habits/{habit_id}/check", response_model=HabitOut)
async def check_habit(habit_id: UUID, payload: HabitCheck, db: AsyncSession = Depends(get_db)):
    if payload.day and payload.day > today_local():
        raise HTTPException(status_code=400, detail="Cannot check off a future day")
    if not await set_done(db, habit_id, payload.day, payload.done):
        raise HTTPException(status_code=404, detail="Habit not found")
    return await _one(db, habit_id)


@router.put("/habits/{habit_id}/notes/{day}", response_model=HabitOut)
async def put_note(habit_id: UUID, day: date, payload: NoteIn, db: AsyncSession = Depends(get_db)):
    if day > today_local():
        raise HTTPException(status_code=400, detail="Cannot add a remark for a future day")
    if not await set_note(db, habit_id, day, payload.note):
        raise HTTPException(status_code=404, detail="Habit not found")
    return await _one(db, habit_id)


@router.delete("/habits/{habit_id}")
async def remove_habit(habit_id: UUID, db: AsyncSession = Depends(get_db)):
    if not await delete_habit(db, habit_id):
        raise HTTPException(status_code=404, detail="Habit not found")
    return {"ok": True}
