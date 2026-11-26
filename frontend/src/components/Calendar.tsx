import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { today } from "../lib/utils";
export function Calendar({
  selected = today(),
  onSelect,
  dates = [],
}: {
  selected?: string;
  onSelect: (date: string) => void;
  dates?: string[];
}) {
  const [month, setMonth] = useState(() => new Date(selected + "T12:00:00"));
  const year = month.getFullYear(),
    m = month.getMonth();
  const first = new Date(year, m, 1);
  const count = new Date(year, m + 1, 0).getDate();
  const leading = (first.getDay() + 6) % 7;
  return (
    <div className="calendar">
      <div className="calendar-heading">
        <strong>
          {month.toLocaleDateString("en-GB", {
            month: "long",
            year: "numeric",
          })}
        </strong>
        <div>
          <button
            className="icon-button"
            aria-label="Previous month"
            onClick={() => setMonth(new Date(year, m - 1, 1))}
          >
            <ChevronLeft size={15} />
          </button>
          <button
            className="icon-button"
            aria-label="Next month"
            onClick={() => setMonth(new Date(year, m + 1, 1))}
          >
            <ChevronRight size={15} />
          </button>
        </div>
      </div>
      <div className="calendar-grid">
        {["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((d) => (
          <span className="weekday" key={d}>
            {d}
          </span>
        ))}
        {Array.from({ length: leading }, (_, i) => (
          <span key={"blank" + i} />
        ))}
        {Array.from({ length: count }, (_, i) => {
          const date = `${year}-${String(m + 1).padStart(2, "0")}-${String(i + 1).padStart(2, "0")}`;
          return (
            <button
              key={date}
              className={`${selected === date ? "selected" : ""} ${date === today() ? "today" : ""} ${dates.includes(date) ? "has-event" : ""}`}
              aria-label={date}
              aria-pressed={selected === date}
              onClick={() => onSelect(date)}
            >
              {i + 1}
            </button>
          );
        })}
      </div>
    </div>
  );
}
