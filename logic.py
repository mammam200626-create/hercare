"""Pure functions: parsing, water progress, cycle estimates, due reminders."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta


@dataclass
class Period:
    id: int
    start: date
    end: date | None


# ---------- parsing ----------
def parse_time(text):
    t = text.strip().upper().replace(".", ":")
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            return datetime.strptime(t, fmt).strftime("%H:%M")
        except ValueError:
            pass
    return None


def parse_date(text, today):
    t = text.strip().lower()
    if t == "today":
        return today
    if t == "yesterday":
        return today - timedelta(days=1)
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    return None


def parse_int(text, low, high):
    t = text.strip().lower().removesuffix("ml").removesuffix("days").strip()
    if not (t.isascii() and t.isdigit()):
        return None
    n = int(t)
    return n if low <= n <= high else None


def nice_time(hhmm):
    return datetime.strptime(hhmm, "%H:%M").strftime("%I:%M %p").lstrip("0")


def nice_date(d):
    return d.strftime("%d %b %Y")


# ---------- water ----------
def progress_text(total, goal):
    pct = round(total * 100 / goal)
    filled = min(10, pct // 10)
    bar = "💧" * filled + "▫️" * (10 - filled)
    left = max(0, goal - total)
    tail = "Goal reached! So proud of you. ❤️" if left == 0 else f"Remaining: {left} ml"
    return f"Today: {total} ml of {goal} ml ({pct}%)\n{bar}\n{tail}"


# ---------- cycle ----------
def validate_period(entries, start, end, today, ignore_id=None):
    """Return an error message, or None when the dates are fine."""
    if start > today or (end and end > today):
        return "That date is in the future."
    if start < today - timedelta(days=730):
        return "That's more than 2 years ago. Please check the date."
    if end and end < start:
        return "The end date can't be before the start date."
    if end and (end - start).days > 45:
        return "Those dates are more than 45 days apart. Please check them."
    for p in entries:
        if p.id == ignore_id:
            continue
        if abs((start - p.start).days) < 7:
            return (f"There's already an entry starting {nice_date(p.start)}. "
                    "You can edit it from Cycle history.")
        if start <= (p.end or p.start) and (end or start) >= p.start:
            return f"That overlaps the entry starting {nice_date(p.start)}."
    return None


def estimate(entries, set_cycle=None, set_duration=None):
    """Average recent history, falling back to the values she entered."""
    ps = sorted(entries, key=lambda p: p.start)
    gaps = [(b.start - a.start).days for a, b in zip(ps, ps[1:])]
    gaps = [g for g in gaps if 15 <= g <= 90][-6:]  # skip gaps from missed logs
    durations = [(p.end - p.start).days + 1 for p in ps if p.end][-6:]
    cycle = round(sum(gaps) / len(gaps)) if gaps else set_cycle
    duration = round(sum(durations) / len(durations)) if durations else set_duration
    upcoming = ps[-1].start + timedelta(days=cycle) if ps and cycle else None
    return {"cycle": cycle, "duration": duration, "next": upcoming,
            "from_history": bool(gaps)}


# ---------- scheduling ----------
GRACE = {"morning": 15, "wish_am": 4, "wish_pm": 4, "water": 15, "period": 60}
PERIOD_REMINDER_TIME = "10:00"


def _at(now, hhmm):
    h, m = map(int, hhmm.split(":"))
    return now.replace(hour=h, minute=m, second=0, microsecond=0)


def _due(now, when, category):
    return timedelta(0) <= now - when < timedelta(minutes=GRACE[category])


def due_slots(s, now, next_period=None):
    """Slots due right now. Older ones are ignored, so downtime never
    causes a batch of late messages."""
    day = now.date().isoformat()
    due = []
    for cat in ("morning", "wish_am", "wish_pm"):
        if s[f"{cat}_enabled"] and _due(now, _at(now, s[f"{cat}_time"]), cat):
            due.append((cat, f"{cat}:{day}"))

    paused = (s["water_paused_until"]
              and now < datetime.fromisoformat(s["water_paused_until"]))
    if s["water_enabled"] and not paused:
        slot, end = _at(now, s["water_start"]), _at(now, s["water_end"])
        while slot <= end:
            if _due(now, slot, "water"):
                due.append(("water", f"water:{day}:{slot:%H:%M}"))
            slot += timedelta(hours=s["water_interval"])

    if s["period_reminders"] and next_period:
        days_left = (next_period - now.date()).days
        if days_left in (0, 2) and _due(now, _at(now, PERIOD_REMINDER_TIME), "period"):
            due.append(("period", f"period:{day}"))
    return due


def next_messages(s, now, count=5):
    """The next daily messages. Period reminders are left out on purpose."""
    until = s["water_paused_until"]
    paused = datetime.fromisoformat(until) if until else None
    found = []
    for day in (now, now + timedelta(days=1)):
        for cat in ("morning", "wish_am", "wish_pm"):
            if s[f"{cat}_enabled"]:
                found.append((_at(day, s[f"{cat}_time"]), cat))
        slot, end = _at(day, s["water_start"]), _at(day, s["water_end"])
        while s["water_enabled"] and slot <= end:
            if not paused or slot >= paused:
                found.append((slot, "water"))
            slot += timedelta(hours=s["water_interval"])
    return sorted(f for f in found if f[0] > now)[:count]
