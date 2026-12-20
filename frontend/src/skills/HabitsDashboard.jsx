import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  addHabit,
  checkHabit,
  deleteHabit,
  fetchHabitBoard,
  fetchHabitStats,
  fetchHabits,
  saveHabitNote,
  setDayScore,
  updateHabit,
} from "../api";
import { useLiveRefresh } from "../useLiveRefresh";
import HabitReports from "./HabitReports";

const PERIODS = [
  { id: "week", label: "Week", hint: "Last 7 days" },
  { id: "month", label: "Month", hint: "Last 30 days" },
  { id: "quarter", label: "Quarter", hint: "Last 90 days" },
  { id: "year", label: "Year", hint: "Last 365 days" },
];

const PREVIOUS = { week: "7 days", month: "30 days", quarter: "90 days", year: "year" };

// Dates are plain YYYY-MM-DD strings in the server's timezone; do the math in UTC
// so the browser's own timezone never shifts a day.
function addDays(iso, n) {
  const [y, m, d] = iso.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d + n));
  return date.toISOString().slice(0, 10);
}

function dayLabel(iso, opts) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(undefined, { timeZone: "UTC", ...opts });
}

const pct = (rate) => `${Math.round((rate || 0) * 100)}%`;

/** Daily bars for week/month, weekly buckets for a quarter, monthly for a year. */
function chartData(series, period) {
  if (period === "week" || period === "month") {
    return series.map((p) => ({
      label: dayLabel(p.day, period === "week" ? { weekday: "short" } : { day: "numeric", month: "short" }),
      rate: Math.round(p.rate * 100),
      detail: `${p.done}/${p.total} done`,
    }));
  }
  const buckets = new Map();
  series.forEach((p, index) => {
    const key = period === "year" ? p.day.slice(0, 7) : series[Math.floor(index / 7) * 7].day;
    const bucket = buckets.get(key) || { key, done: 0, total: 0 };
    bucket.done += p.done;
    bucket.total += p.total;
    buckets.set(key, bucket);
  });
  return [...buckets.values()].map((b) => ({
    label:
      period === "year"
        ? dayLabel(`${b.key}-01`, { month: "short" })
        : dayLabel(b.key, { day: "numeric", month: "short" }),
    rate: b.total ? Math.round((b.done / b.total) * 100) : 0,
    detail: `${b.done}/${b.total} check-ins`,
  }));
}

/** Reminder time per habit. Keeps its own draft so the 4s live refresh never clobbers typing. */
function RemindInput({ habit, onSave }) {
  const stored = habit.remind_at ? habit.remind_at.slice(0, 5) : "";
  const [draft, setDraft] = useState(stored);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    if (!editing) setDraft(stored);
  }, [stored, editing]);

  function commit() {
    setEditing(false);
    if (draft !== stored) onSave(draft || null);
  }

  return (
    <label className={`hb-remind-edit ${stored ? "on" : ""}`} title="Telegram nudge if not done by this time">
      <input
        type="time"
        value={draft}
        onFocus={() => setEditing(true)}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
        aria-label={`Reminder time for ${habit.name}`}
      />
    </label>
  );
}

function ChartTip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="habit-tip">
      <strong>{row.label}</strong>
      <span>
        {row.rate}% · {row.detail}
      </span>
    </div>
  );
}

function prettyTime(value) {
  if (!value) return "";
  const [h, m] = value.split(":").map(Number);
  const suffix = h >= 12 ? "pm" : "am";
  const hour = h % 12 || 12;
  return m ? `${hour}:${String(m).padStart(2, "0")}${suffix}` : `${hour}${suffix}`;
}

const RANGES = [
  { id: "today", label: "Today" },
  { id: "week", label: "Week" },
  { id: "month", label: "Month" },
];

function rangeTitle(board) {
  if (board.view === "month") return dayLabel(board.start, { month: "long", year: "numeric" });
  const sameMonth = board.start.slice(0, 7) === board.end.slice(0, 7);
  return `${dayLabel(board.start, sameMonth ? { day: "numeric" } : { day: "numeric", month: "short" })} – ${dayLabel(board.end, {
    day: "numeric",
    month: "short",
  })}`;
}

/** One habit on the Today board: check, name, remark. */
function TodayRow({ habit, manage, editing, onToggle, onEditNote, onSaveNote, onRemind, onDelete }) {
  const [draft, setDraft] = useState(habit.note_today || "");

  useEffect(() => {
    if (!editing) setDraft(habit.note_today || "");
  }, [habit.note_today, editing]);

  function commit() {
    if (draft.trim() !== (habit.note_today || "")) onSaveNote(draft.trim());
    onEditNote();
  }

  return (
    <article className={`hb-row ${habit.done_today ? "done" : ""} ${editing ? "editing" : ""}`}>
      <button
        className={`habit-check ${habit.done_today ? "on" : ""}`}
        type="button"
        onClick={onToggle}
        aria-label={habit.done_today ? `Uncheck ${habit.name} for today` : `Check off ${habit.name} for today`}
      >
        {habit.done_today ? "✓" : ""}
      </button>
      <div className="hb-name">
        <strong title={habit.name}>
          {habit.icon ? <span className="habit-icon">{habit.icon}</span> : null}
          {habit.name}
        </strong>
        <small>
          {habit.current_streak ? <span className="streak">🔥 {habit.current_streak}</span> : null}
          {!manage && habit.remind_at ? <span>⏰ {prettyTime(habit.remind_at.slice(0, 5))}</span> : null}
          {habit.note_today && !editing ? (
            <span className="hb-note-text" title={habit.note_today}>
              📝 {habit.note_today}
            </span>
          ) : null}
        </small>
      </div>
      {manage ? (
        <div className="hb-manage-tools">
          <RemindInput habit={habit} onSave={onRemind} />
          <button className="hb-delete" type="button" onClick={onDelete} aria-label={`Delete ${habit.name}`}>
            Delete
          </button>
        </div>
      ) : (
        <button
          type="button"
          className={`hb-note-btn ${habit.note_today ? "has" : ""}`}
          onClick={onEditNote}
          title={habit.note_today ? "Edit remark" : "Add a remark"}
          aria-label={habit.note_today ? `Edit remark for ${habit.name}` : `Add remark for ${habit.name}`}
        >
          📝
        </button>
      )}
      {editing ? (
        <form
          className="hb-note-form"
          onSubmit={(event) => {
            event.preventDefault();
            commit();
          }}
        >
          <input
            autoFocus
            maxLength={500}
            value={draft}
            placeholder={habit.done_today ? "How did it go?" : "Why skipped? e.g. travelling"}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => event.key === "Escape" && onEditNote()}
          />
          <button type="submit" className="todo-add-btn">
            Save
          </button>
        </form>
      ) : null}
    </article>
  );
}

/** Week or month table: one header row of dates, one row of cells per habit. */
function PeriodGrid({ board, habits, range, onToggle }) {
  const rows = new Map(board.habits.map((row) => [row.id, row]));
  return (
    <div className={`hb-table-wrap ${range}`}>
      <table className={`hb-table ${range}`}>
        <thead>
          <tr>
            <th className="hb-table-name">Habit</th>
            {board.days.map((day) => (
              <th key={day} className={day === board.today ? "today" : ""}>
                <span>{dayLabel(day, { weekday: "narrow" })}</span>
                {dayLabel(day, { day: "numeric" })}
              </th>
            ))}
            <th className="hb-table-count">Done</th>
          </tr>
        </thead>
        <tbody>
          {habits.map((habit) => {
            const row = rows.get(habit.id);
            const done = new Set(row?.done_days || []);
            const notes = row?.notes || {};
            return (
              <tr key={habit.id}>
                <td className="hb-table-name" title={habit.name}>
                  {habit.icon ? <span className="habit-icon">{habit.icon}</span> : null}
                  {habit.name}
                </td>
                {board.days.map((day) => {
                  const on = done.has(day);
                  const future = day > board.today;
                  const note = notes[day];
                  const label = dayLabel(day, { weekday: "short", day: "numeric", month: "short" });
                  return (
                    <td key={day}>
                      <button
                        type="button"
                        disabled={future}
                        className={`hb-cell ${on ? "on" : ""} ${day === board.today ? "today" : ""} ${note ? "noted" : ""}`}
                        title={`${label} — ${future ? "upcoming" : on ? "done" : "not done"}${note ? `\n📝 ${note}` : ""}`}
                        aria-label={`${habit.name}, ${label}: ${on ? "done" : "not done"}`}
                        aria-pressed={on}
                        onClick={() => onToggle(habit, day, !on)}
                      />
                    </td>
                  );
                })}
                <td className="hb-table-count">
                  {row ? `${row.done}/${row.possible}` : "–"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const VIEWS = [
  { id: "today", label: "Tracker" },
  { id: "stats", label: "Stats" },
  { id: "reports", label: "Reports" },
];

export default function HabitsDashboard({ onError }) {
  const [today, setToday] = useState("");
  const [habits, setHabits] = useState([]);
  const [stats, setStats] = useState(null);
  const [period, setPeriod] = useState("week");
  const [form, setForm] = useState({ name: "", icon: "", remind_at: "" });
  const [adding, setAdding] = useState(false);
  const [view, setView] = useState("today");
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [manage, setManage] = useState(false);
  const [score, setScore] = useState(null);
  const [pending, setPending] = useState(null);
  const [loaded, setLoaded] = useState(false);
  const [range, setRange] = useState("today");
  const [board, setBoard] = useState(null);
  const [noteFor, setNoteFor] = useState(null);

  async function load(nextPeriod = period) {
    const [list, summary] = await Promise.all([fetchHabits(), fetchHabitStats(nextPeriod)]);
    setToday(list.today);
    setHabits(list.habits);
    setScore(list.productivity_score);
    setStats(summary);
    setLoaded(true);
  }

  useEffect(() => {
    load().catch(() => onError("Could not load habits."));
  }, []);

  useLiveRefresh(() => Promise.all([load(), range !== "today" && view === "today" ? loadBoard() : null]));

  async function loadBoard(nextRange = range, day = board?.view === nextRange ? board.start : null) {
    if (nextRange === "today") return;
    try {
      setBoard(await fetchHabitBoard(nextRange, day));
    } catch {
      onError("Could not load the habit board.");
    }
  }

  function changeRange(next) {
    setRange(next);
    setNoteFor(null);
    if (next !== "today" && board?.view !== next) setBoard(null);
    if (next !== "today") loadBoard(next, board?.view === next ? board.start : null);
  }

  function shiftBoard(step) {
    if (!board) return;
    const day = board.view === "month" ? addDays(board.start, step > 0 ? 32 : -1) : addDays(board.start, step * 7);
    loadBoard(board.view, day);
  }

  async function saveNote(habit, day, note) {
    onError("");
    setHabits((items) => items.map((item) => (item.id === habit.id && day === today ? { ...item, note_today: note } : item)));
    try {
      await saveHabitNote(habit.id, day, note);
    } catch {
      onError("Could not save that remark.");
      load().catch(() => {});
    }
  }

  async function changePeriod(next) {
    setPeriod(next);
    try {
      setStats(await fetchHabitStats(next));
    } catch {
      onError("Could not load habit stats.");
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (!form.name.trim()) return;
    onError("");
    try {
      await addHabit({
        name: form.name.trim(),
        icon: form.icon.trim(),
        remind_at: form.remind_at || null,
        source: "web",
        telegram_user_id: "",
      });
      setForm({ name: "", icon: "", remind_at: "" });
      setAdding(false);
      await load();
    } catch {
      onError("Could not add that habit.");
    }
  }

  async function toggle(habit, day, done) {
    onError("");
    // Optimistic: flip it right away so the click feels instant.
    setHabits((items) =>
      items.map((item) => {
        if (item.id !== habit.id) return item;
        const recent = new Set(item.recent_days);
        if (done) recent.add(day);
        else recent.delete(day);
        return { ...item, recent_days: [...recent], done_today: day === today ? done : item.done_today };
      }),
    );
    setBoard((current) =>
      current
        ? {
            ...current,
            habits: current.habits.map((row) => {
              if (row.id !== habit.id) return row;
              const days = new Set(row.done_days);
              if (done) days.add(day);
              else days.delete(day);
              return { ...row, done_days: [...days], done: days.size };
            }),
          }
        : current,
    );
    try {
      await checkHabit(habit.id, day, done);
      await load();
      if (range !== "today") await loadBoard();
    } catch {
      onError("Could not update that habit.");
      load().catch(() => {});
    }
  }

  async function saveRemind(habit, value) {
    onError("");
    try {
      await updateHabit(habit.id, { remind_at: value });
      await load();
    } catch {
      onError("Could not save that reminder time.");
    }
  }

  async function saveScore(value) {
    onError("");
    const next = value === score ? null : value;
    setScore(next);
    try {
      await setDayScore(today, next);
    } catch {
      onError("Could not save the productivity score.");
    }
  }

  async function remove(id) {
    onError("");
    try {
      await deleteHabit(id);
      await load();
    } catch {
      onError("Could not delete that habit.");
    }
  }

  const doneToday = habits.filter((h) => h.done_today).length;
  const progress = habits.length ? Math.round((doneToday / habits.length) * 100) : 0;
  const data = useMemo(() => (stats ? chartData(stats.series, period) : []), [stats, period]);
  const periodHint = PERIODS.find((p) => p.id === period)?.hint;
  const delta =
    stats && stats.previous_rate !== null && stats.previous_rate !== undefined
      ? Math.round((stats.rate - stats.previous_rate) * 100)
      : null;

  const visible = habits.filter((habit) => {
    if (filter === "todo" && habit.done_today) return false;
    if (filter === "done" && !habit.done_today) return false;
    if (search && !habit.name.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });
  const byHabit = stats ? [...stats.habits].sort((a, b) => b.rate - a.rate) : [];

  return (
    <div className="habits-page">
      <header className="hb-head">
        <div>
          <h2>Habits</h2>
          <p className="subtitle">
            {!loaded
              ? "Loading…"
              : habits.length
              ? `${doneToday} of ${habits.length} done today${habits.length && doneToday === habits.length ? " 🎉" : ""}`
              : "Add a habit, then check it off every day."}
          </p>
        </div>
        <nav className="habit-view-tabs">
          {VIEWS.map((item) => (
            <button key={item.id} type="button" className={view === item.id ? "active" : ""} onClick={() => setView(item.id)}>
              {item.label}
            </button>
          ))}
        </nav>
      </header>

      {view === "reports" ? <HabitReports onError={onError} today={today} /> : null}

      {view === "today" ? (
        <>
          <section className="hb-strip">
            <div className="hb-progress">
              <div className="hb-ring" style={{ "--p": progress }}>
                <span>{progress}%</span>
              </div>
              <div>
                <strong>
                  {doneToday}/{habits.length}
                </strong>
                <small>done today</small>
              </div>
            </div>
            <div className="hb-score">
              <span>Productivity</span>
              <div className="hb-score-buttons" role="group" aria-label="Productivity score out of 10">
                {Array.from({ length: 10 }, (_, i) => i + 1).map((n) => (
                  <button
                    key={n}
                    type="button"
                    className={score === n ? "active" : score && n < score ? "fill" : ""}
                    aria-pressed={score === n}
                    title={`${n}/10`}
                    onClick={() => saveScore(n)}
                  >
                    {n}
                  </button>
                ))}
              </div>
            </div>
            <button type="button" className="todo-add-btn hb-new" onClick={() => setAdding((v) => !v)}>
              {adding ? "Close" : "+ New habit"}
            </button>
          </section>

          {adding ? (
            <form className="hb-add" onSubmit={submit}>
              <input
                className="hb-add-icon"
                placeholder="💧"
                maxLength={4}
                value={form.icon}
                aria-label="Icon"
                onChange={(event) => setForm((current) => ({ ...current, icon: event.target.value }))}
              />
              <input
                autoFocus
                placeholder="Drink 2L water, Meditate 10 min…"
                value={form.name}
                aria-label="Habit name"
                onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
                required
              />
              <input
                type="time"
                value={form.remind_at}
                aria-label="Remind at"
                title="Telegram reminder time (optional)"
                onChange={(event) => setForm((current) => ({ ...current, remind_at: event.target.value }))}
              />
              <button className="todo-add-btn" type="submit">
                Add
              </button>
            </form>
          ) : null}

          <section className="hb-board">
            <div className="hb-toolbar">
              <div className="hb-filters hb-range">
                {RANGES.map((item) => (
                  <button key={item.id} type="button" className={range === item.id ? "active" : ""} onClick={() => changeRange(item.id)}>
                    {item.label}
                  </button>
                ))}
              </div>
              <div className="hb-filters">
                {[
                  ["all", "All", habits.length],
                  ["todo", "To do", habits.length - doneToday],
                  ["done", "Done", doneToday],
                ].map(([id, label, count]) => (
                  <button key={id} type="button" className={filter === id ? "active" : ""} onClick={() => setFilter(id)}>
                    {label} <span>{count}</span>
                  </button>
                ))}
              </div>
              <input
                className="hb-search"
                placeholder="Search habits…"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
              {range === "today" ? (
                <button type="button" className={`hb-manage ${manage ? "active" : ""}`} onClick={() => setManage((v) => !v)}>
                  {manage ? "Done" : "Manage"}
                </button>
              ) : null}
            </div>

            {range !== "today" && board ? (
              <div className="hb-period-nav">
                <button type="button" onClick={() => shiftBoard(-1)} aria-label="Previous">‹</button>
                <strong>{rangeTitle(board)}</strong>
                <button type="button" disabled={board.end >= board.today} onClick={() => shiftBoard(1)} aria-label="Next">›</button>
                {board.end < board.today ? (
                  <button type="button" className="hb-period-now" onClick={() => loadBoard(range, null)}>
                    {range === "week" ? "This week" : "This month"}
                  </button>
                ) : null}
              </div>
            ) : null}

            {!loaded ? (
              <p className="hb-empty">Loading habits…</p>
            ) : !habits.length ? (
              <div className="todo-empty">
                <strong>No habits yet</strong>
                <p>Tap “+ New habit”, or send “habit add meditate” to the Telegram bot.</p>
              </div>
            ) : !visible.length ? (
              <p className="hb-empty">{filter === "todo" ? "Everything is done today 🎉" : "Nothing matches."}</p>
            ) : null}

            {range === "today" ? (
              <div className="hb-grid">
                {visible.map((habit) => (
                  <TodayRow
                    key={habit.id}
                    habit={habit}
                    manage={manage}
                    editing={noteFor === habit.id}
                    onToggle={() => toggle(habit, today, !habit.done_today)}
                    onEditNote={() => setNoteFor(noteFor === habit.id ? null : habit.id)}
                    onSaveNote={(note) => saveNote(habit, today, note)}
                    onRemind={(value) => saveRemind(habit, value)}
                    onDelete={() => setPending(habit)}
                  />
                ))}
              </div>
            ) : board ? (
              <PeriodGrid
                board={board}
                habits={visible}
                range={range}
                onToggle={(habit, day, on) => toggle(habit, day, on)}
              />
            ) : (
              <p className="hb-empty">Loading…</p>
            )}
          </section>
        </>
      ) : null}

      {view === "stats" ? (
        <>
          <nav className="todo-filters habit-periods">
            {PERIODS.map((item) => (
              <button key={item.id} className={period === item.id ? "active" : ""} type="button" onClick={() => changePeriod(item.id)}>
                {item.label}
              </button>
            ))}
          </nav>

          {stats ? (
            <>
              <section className="hb-kpis">
                <article>
                  <span>Completion</span>
                  <strong>{pct(stats.rate)}</strong>
                  <small>
                    {delta === null ? periodHint : (
                      <span className={`habit-delta ${delta > 0 ? "up" : delta < 0 ? "down" : ""}`}>
                        {delta > 0 ? "▲" : delta < 0 ? "▼" : "="} {Math.abs(delta)} pts vs prev {PREVIOUS[period]}
                      </span>
                    )}
                  </small>
                </article>
                <article>
                  <span>Check-ins</span>
                  <strong>
                    {stats.total_done}
                    <em>/{stats.total_possible}</em>
                  </strong>
                  <small>{periodHint}</small>
                </article>
                <article>
                  <span>Perfect days</span>
                  <strong>{stats.perfect_days}</strong>
                  <small>Every habit done</small>
                </article>
                <article>
                  <span>Top streak</span>
                  <strong>🔥 {stats.best_current_streak}</strong>
                  <small title={stats.best_current_streak_habit || ""}>{stats.best_current_streak_habit || "Start one today"}</small>
                </article>
              </section>

              <section className="panel">
                <div className="panel-head">
                  <h3>Completion over time</h3>
                  <span className="subtitle">
                    {dayLabel(stats.start, { day: "numeric", month: "short" })} –{" "}
                    {dayLabel(stats.end, { day: "numeric", month: "short", year: "numeric" })}
                  </span>
                </div>
                {stats.habit_count ? (
                  <ResponsiveContainer width="100%" height={180}>
                    <BarChart data={data} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke="#eef2f8" />
                      <XAxis dataKey="label" tickLine={false} axisLine={false} fontSize={12} interval="preserveStartEnd" minTickGap={8} />
                      <YAxis domain={[0, 100]} ticks={[0, 50, 100]} tickFormatter={(v) => `${v}%`} tickLine={false} axisLine={false} fontSize={12} />
                      <Tooltip content={<ChartTip />} cursor={{ fill: "#f1f5ff" }} />
                      <Bar dataKey="rate" fill="#3b6cff" radius={[6, 6, 0, 0]} maxBarSize={36} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <p className="empty">Add a habit to see your progress.</p>
                )}
              </section>

              <section className="panel">
                <div className="panel-head">
                  <h3>By habit</h3>
                  <span className="subtitle">{periodHint} · best first</span>
                </div>
                {!byHabit.length ? <p className="empty">No habits yet.</p> : null}
                <div className="hb-bars">
                  {byHabit.map((h) => (
                    <div className="hb-bar" key={h.id} title={`${h.done}/${h.possible} · best streak ${h.best_streak}`}>
                      <span className="hb-bar-name">
                        {h.icon ? `${h.icon} ` : ""}
                        {h.name}
                      </span>
                      <span className="hb-bar-track">
                        <i
                          className={h.rate >= 0.8 ? "good" : h.rate < 0.4 ? "low" : ""}
                          style={{ width: `${Math.max(h.rate ? 4 : 0, h.rate * 100)}%` }}
                        />
                      </span>
                      <span className="hb-bar-num">{pct(h.rate)}</span>
                    </div>
                  ))}
                </div>
              </section>
            </>
          ) : null}
        </>
      ) : null}

      {pending ? (
        <div className="confirm-overlay" onClick={() => setPending(null)} role="presentation">
          <div
            className="confirm-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="habit-remove-title"
            onClick={(event) => event.stopPropagation()}
          >
            <h3 id="habit-remove-title">Delete this habit?</h3>
            <p>
              {pending.name} and its {pending.total_done} check-ins will be removed. This cannot be undone.
            </p>
            <div className="confirm-actions">
              <button className="ghost-btn" type="button" onClick={() => setPending(null)}>
                Cancel
              </button>
              <button
                className="danger-btn"
                type="button"
                onClick={() => {
                  const id = pending.id;
                  setPending(null);
                  remove(id);
                }}
              >
                Delete
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
