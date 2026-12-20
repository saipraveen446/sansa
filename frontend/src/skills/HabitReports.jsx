import { useEffect, useState } from "react";
import { fetchHabitReport, saveHabitReview } from "../api";

const WEEK_FIELDS = [
  { key: "wins", label: "Weekly Wins" },
  { key: "improved", label: "What Improved" },
  { key: "needs_improvement", label: "What Needs Improvement" },
  { key: "distraction", label: "Biggest Distraction" },
  { key: "learning", label: "Learning Summary" },
  { key: "goals", label: "Goals for Next Week" },
];

const MONTH_FIELDS = [
  { key: "achievements", label: "Key Achievements" },
  { key: "learnings", label: "Major Learnings" },
  { key: "focus", label: "Next Month Focus Areas" },
];

const pct = (rate) => (rate === null || rate === undefined ? "—" : `${(rate * 100).toFixed(1)}%`);

function shortDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(undefined, { timeZone: "UTC", day: "numeric", month: "short" });
}

function HabitName({ item }) {
  if (!item) return <>—</>;
  return (
    <>
      {item.icon ? `${item.icon} ` : ""}
      {item.name} <small>{Math.round(item.rate * 100)}%</small>
    </>
  );
}

function ReportCard({ block, fieldsDef, onError, title }) {
  const [values, setValues] = useState(block.fields || {});
  const [saved, setSaved] = useState("");

  useEffect(() => setValues(block.fields || {}), [block]);

  async function save(next) {
    try {
      await saveHabitReview(block.kind, block.start, next);
      setSaved("Saved");
      window.setTimeout(() => setSaved(""), 1500);
    } catch {
      onError("Could not save the review.");
    }
  }

  function fillFromData() {
    const filled = { ...values };
    for (const { key } of fieldsDef) {
      if (!filled[key]?.trim() && block.suggestions?.[key]) filled[key] = block.suggestions[key];
    }
    setValues(filled);
    save(filled);
  }

  const isMonth = block.kind === "month";
  const hasSuggestions = fieldsDef.some(({ key }) => block.suggestions?.[key] && !values[key]?.trim());

  if (!block.started) {
    return (
      <article className="report-card upcoming">
        <h3>{title}</h3>
        <p className="subtitle">Starts {shortDate(block.start)}</p>
      </article>
    );
  }

  return (
    <article className={`report-card ${isMonth ? "month" : ""}`}>
      <header className="report-head">
        <h3>{title}</h3>
        <div className="report-actions">
          {saved ? <span className="report-saved">{saved}</span> : null}
          {hasSuggestions ? (
            <button type="button" className="ghost-btn" onClick={fillFromData}>
              Fill from data
            </button>
          ) : null}
        </div>
      </header>

      <dl className="report-metrics">
        <div className="hero">
          <dt>{isMonth ? "Total Completion Rate" : "Weekly Completion %"}</dt>
          <dd>{pct(block.rate)}</dd>
          <small>
            {block.done}/{block.possible} check-ins
          </small>
        </div>
        <div>
          <dt>{isMonth ? "Average Productivity Score" : "Weekly Productivity Score"}</dt>
          <dd>{block.productivity_avg ?? "N/A"}</dd>
          <small>{block.productivity_days ? `avg of ${block.productivity_days} day${block.productivity_days === 1 ? "" : "s"}` : "rate days in Today tab"}</small>
        </div>
        <div>
          <dt>{isMonth ? "Total Productive Days" : "Productive days"}</dt>
          <dd>{block.productive_days}</dd>
          <small>≥70% of habits done</small>
        </div>
        <div>
          <dt>Best Performing Habit</dt>
          <dd className="name">
            <HabitName item={block.best_habit} />
          </dd>
        </div>
        <div>
          <dt>Weakest Habit</dt>
          <dd className="name">
            <HabitName item={block.weakest_habit} />
          </dd>
        </div>
      </dl>

      <div className="report-fields">
        {fieldsDef.map(({ key, label }) => (
          <label key={key} className="report-field">
            {label}
            <textarea
              rows={3}
              value={values[key] || ""}
              placeholder={block.suggestions?.[key] ? `Suggestion: ${block.suggestions[key]}` : "Write here…"}
              onChange={(event) => setValues((current) => ({ ...current, [key]: event.target.value }))}
              onBlur={(event) => {
                if ((block.fields?.[key] || "") !== event.target.value) save({ [key]: event.target.value });
              }}
            />
          </label>
        ))}
      </div>

      {block.habits?.length ? (
        <details className="report-habits">
          <summary>All habits ({block.habits.length})</summary>
          {block.habits.map((item) => (
            <div className="spend-bar habit-bar" key={item.name}>
              <div className="spend-bar-meta">
                <strong>
                  {item.icon ? `${item.icon} ` : ""}
                  {item.name}
                </strong>
                <span>
                  {Math.round(item.rate * 100)}% · {item.done}/{item.possible}
                </span>
              </div>
              <div className="spend-bar-track">
                <i
                  className={item.rate >= 0.8 ? "good" : item.rate < 0.4 ? "low" : ""}
                  style={{ width: `${Math.max(item.rate ? 4 : 0, item.rate * 100)}%` }}
                />
              </div>
            </div>
          ))}
        </details>
      ) : null}
    </article>
  );
}

export default function HabitReports({ onError, today }) {
  const [month, setMonth] = useState(today ? today.slice(0, 7) : "");
  const [report, setReport] = useState(null);
  const [selected, setSelected] = useState(null); // week index, or "month"

  useEffect(() => {
    if (!month && today) setMonth(today.slice(0, 7));
  }, [today]);

  useEffect(() => {
    fetchHabitReport(month || undefined)
      .then((data) => {
        setReport(data);
        if (!month) setMonth(data.month);
        // Open the week containing today, else the last week that has started.
        const current = data.weeks.findIndex((w) => today && w.start <= today && today <= w.end);
        const lastStarted = data.weeks.reduce((found, w, i) => (w.started ? i : found), -1);
        setSelected(current >= 0 ? current : lastStarted >= 0 ? lastStarted : "month");
      })
      .catch(() => onError("Could not load the habit report."));
  }, [month]);

  if (!report) return <p className="empty">Loading report…</p>;

  const block = selected === "month" ? report.summary : report.weeks[selected] || report.summary;
  const isMonth = selected === "month" || !report.weeks[selected];

  return (
    <section className="habit-reports">
      <div className="report-toolbar">
        <input
          type="month"
          aria-label="Month"
          value={month}
          max={today ? today.slice(0, 7) : undefined}
          onChange={(e) => e.target.value && setMonth(e.target.value)}
        />
        <nav className="report-chips">
          {report.weeks.map((week, index) => (
            <button
              key={week.start}
              type="button"
              disabled={!week.started}
              className={selected === index ? "active" : ""}
              title={week.label}
              onClick={() => setSelected(index)}
            >
              Week {index + 1}
              {week.started && week.possible ? <small>{Math.round((week.rate || 0) * 100)}%</small> : null}
            </button>
          ))}
          <button type="button" className={`month ${isMonth ? "active" : ""}`} onClick={() => setSelected("month")}>
            🏆 Month
          </button>
        </nav>
      </div>

      <ReportCard
        key={`${report.month}-${isMonth ? "month" : block.start}`}
        block={block}
        fieldsDef={isMonth ? MONTH_FIELDS : WEEK_FIELDS}
        onError={onError}
        title={isMonth ? `🏆 ${report.summary.label}` : `📊 ${block.label.replace(/^Week (\d+) \(/, "Week $1 Summary (")}`}
      />
      <p className="subtitle report-note">Numbers update from your check-ins. Reflections save when you leave a box.</p>
    </section>
  );
}
