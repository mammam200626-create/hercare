import sqlite3
from datetime import date, datetime, timedelta, timezone

from logic import Period

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    chat_id INTEGER PRIMARY KEY,
    first_name TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    chat_id INTEGER PRIMARY KEY REFERENCES users(chat_id) ON DELETE CASCADE,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    water_enabled INTEGER NOT NULL DEFAULT 1,
    water_interval INTEGER NOT NULL DEFAULT 2,
    water_start TEXT NOT NULL DEFAULT '09:00',
    water_end TEXT NOT NULL DEFAULT '21:00',
    water_goal INTEGER NOT NULL DEFAULT 2000,
    water_paused_until TEXT,
    morning_enabled INTEGER NOT NULL DEFAULT 1,
    morning_time TEXT NOT NULL DEFAULT '08:00',
    wish_am_enabled INTEGER NOT NULL DEFAULT 1,
    wish_am_time TEXT NOT NULL DEFAULT '11:11',
    wish_pm_enabled INTEGER NOT NULL DEFAULT 1,
    wish_pm_time TEXT NOT NULL DEFAULT '23:11',
    period_consent INTEGER NOT NULL DEFAULT 0,
    period_reminders INTEGER NOT NULL DEFAULT 0,
    cycle_length INTEGER,
    period_duration INTEGER
);
CREATE TABLE IF NOT EXISTS water_logs (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL REFERENCES users(chat_id) ON DELETE CASCADE,
    amount_ml INTEGER NOT NULL CHECK (amount_ml > 0),
    logged_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS period_logs (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL REFERENCES users(chat_id) ON DELETE CASCADE,
    start_date TEXT NOT NULL,
    end_date TEXT,
    UNIQUE (chat_id, start_date)
);
CREATE TABLE IF NOT EXISTS message_history (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL REFERENCES users(chat_id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    message_text TEXT NOT NULL,
    sent_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sent_slots (
    chat_id INTEGER NOT NULL REFERENCES users(chat_id) ON DELETE CASCADE,
    slot TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    PRIMARY KEY (chat_id, slot)
);
CREATE INDEX IF NOT EXISTS idx_water ON water_logs(chat_id, logged_at);
CREATE INDEX IF NOT EXISTS idx_history ON message_history(chat_id, category, id);
"""

EDITABLE = {
    "timezone", "water_enabled", "water_interval", "water_start", "water_end",
    "water_goal", "water_paused_until", "morning_enabled", "morning_time",
    "wish_am_enabled", "wish_am_time", "wish_pm_enabled", "wish_pm_time",
    "period_consent", "period_reminders", "cycle_length", "period_duration",
}


def utc_iso(dt=None):
    dt = dt or datetime.now(timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path):
        self.c = sqlite3.connect(path)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA foreign_keys = ON")
        self.c.execute("PRAGMA secure_delete = ON")
        self.c.executescript(SCHEMA)

    def _write(self, sql, args=()):
        with self.c:
            return self.c.execute(sql, args)

    # users and settings
    def user(self):
        return self.c.execute("SELECT * FROM users LIMIT 1").fetchone()

    def register(self, chat_id, first_name):
        if self.user():
            return False
        with self.c:
            self.c.execute("INSERT INTO users VALUES (?, ?, ?)",
                           (chat_id, first_name, utc_iso()))
            self.c.execute("INSERT INTO settings (chat_id) VALUES (?)", (chat_id,))
        return True

    def delete_user(self, chat_id):
        self._write("DELETE FROM users WHERE chat_id = ?", (chat_id,))

    def settings(self, chat_id):
        return self.c.execute("SELECT * FROM settings WHERE chat_id = ?",
                              (chat_id,)).fetchone()

    def set(self, chat_id, key, value):
        if key not in EDITABLE:
            raise ValueError(f"Unknown setting: {key}")
        self._write(f"UPDATE settings SET {key} = ? WHERE chat_id = ?",
                    (value, chat_id))

    # water
    def add_water(self, chat_id, ml):
        self._write("INSERT INTO water_logs (chat_id, amount_ml, logged_at) "
                    "VALUES (?, ?, ?)", (chat_id, ml, utc_iso()))

    def water_today(self, chat_id, now):
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return self.c.execute(
            "SELECT COALESCE(SUM(amount_ml), 0) FROM water_logs "
            "WHERE chat_id = ? AND logged_at >= ?",
            (chat_id, utc_iso(midnight))).fetchone()[0]

    def undo_water(self, chat_id, now):
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        self._write(
            "DELETE FROM water_logs WHERE id = (SELECT id FROM water_logs "
            "WHERE chat_id = ? AND logged_at >= ? ORDER BY id DESC LIMIT 1)",
            (chat_id, utc_iso(midnight)))

    # periods
    def periods(self, chat_id):
        rows = self.c.execute("SELECT * FROM period_logs WHERE chat_id = ? "
                              "ORDER BY start_date DESC", (chat_id,))
        return [Period(r["id"], date.fromisoformat(r["start_date"]),
                       date.fromisoformat(r["end_date"]) if r["end_date"] else None)
                for r in rows]

    def add_period(self, chat_id, start):
        self._write("INSERT INTO period_logs (chat_id, start_date) VALUES (?, ?)",
                    (chat_id, start.isoformat()))

    def update_period(self, chat_id, pid, start, end):
        self._write("UPDATE period_logs SET start_date = ?, end_date = ? "
                    "WHERE id = ? AND chat_id = ?",
                    (start.isoformat(), end.isoformat() if end else None,
                     pid, chat_id))

    def delete_period(self, chat_id, pid):
        self._write("DELETE FROM period_logs WHERE id = ? AND chat_id = ?",
                    (pid, chat_id))

    def wipe_cycle(self, chat_id):
        with self.c:
            self.c.execute("DELETE FROM period_logs WHERE chat_id = ?", (chat_id,))
            self.c.execute("DELETE FROM sent_slots WHERE chat_id = ? "
                           "AND slot LIKE 'period:%'", (chat_id,))
            self.c.execute("UPDATE settings SET cycle_length = NULL, "
                           "period_duration = NULL, period_reminders = 0, "
                           "period_consent = 0 WHERE chat_id = ?", (chat_id,))

    # messages
    def recent_messages(self, chat_id, category, limit=30):
        rows = self.c.execute(
            "SELECT message_text FROM message_history WHERE chat_id = ? "
            "AND category = ? ORDER BY id DESC LIMIT ?", (chat_id, category, limit))
        return [r[0] for r in rows]

    def add_message(self, chat_id, category, text):
        self._write("INSERT INTO message_history "
                    "(chat_id, category, message_text, sent_at) VALUES (?, ?, ?, ?)",
                    (chat_id, category, text, utc_iso()))

    # delivery slots: the primary key stops duplicates, even across restarts
    def claim(self, chat_id, slot):
        return self._write("INSERT OR IGNORE INTO sent_slots VALUES (?, ?, ?)",
                           (chat_id, slot, utc_iso())).rowcount == 1

    def release(self, chat_id, slot):
        self._write("DELETE FROM sent_slots WHERE chat_id = ? AND slot = ?",
                    (chat_id, slot))

    def prune(self):
        now = datetime.now(timezone.utc)
        self._write("DELETE FROM sent_slots WHERE claimed_at < ?",
                    (utc_iso(now - timedelta(days=7)),))
        self._write("DELETE FROM message_history WHERE sent_at < ?",
                    (utc_iso(now - timedelta(days=120)),))