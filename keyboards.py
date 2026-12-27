from telegram import InlineKeyboardButton as B
from telegram import InlineKeyboardMarkup

from logic import nice_date, nice_time


def kb(*rows):
    return InlineKeyboardMarkup([[B(t, callback_data=d) for t, d in row]
                                 for row in rows])


HOME = ("🏠 Home", "home")


def main_menu():
    return kb([("\U0001F4A7 Water Reminders", "ws")],
              [("\U0001F338 Period Tracker", "period")],
              [("\u2699\ufe0f Settings", "settings")])


def water_settings(s):
    paused = s["water_paused_until"]
    return kb(
        [("🔔 Turn off" if s["water_enabled"] else "🔕 Turn on", "t:water_enabled:ws")],
        [(f"Every {h}h" + (" ✓" if h == s["water_interval"] else ""), f"wi:{h}")
         for h in (1, 2, 3, 4)],
        [(f"Start {nice_time(s['water_start'])}", "ask:water_start"),
         (f"End {nice_time(s['water_end'])}", "ask:water_end")],
        [("▶️ Resume", "wp:resume")] if paused else
        [("⏸ Pause 2 hours", "wp:2h"), ("⏸ Pause today", "wp:today")],
        [HOME])


def period():
    return kb([("Start period", "p:start"), ("End period", "p:end")],
              [("Cycle information", "p:info"), ("Cycle history", "p:history")],
              [("✏️ Edit last entry", "p:last")],
              [("Period settings", "p:settings")],
              [("🗑 Delete cycle data", "p:wipe")], [HOME])


def consent():
    return kb([("Okay, continue", "p:consent")], [("Not now", "home")])


def dates(kind, pid):
    return kb([("Today", f"d:{kind}:{pid}:today"),
               ("Yesterday", f"d:{kind}:{pid}:yesterday")],
              [("Another date", f"d:{kind}:{pid}:other")],
              [("⬅️ Back", "period")])


def history(entries):
    rows = [[(f"✏️ {nice_date(p.start)}", f"e:{p.id}")] for p in entries[:12]]
    return kb(*rows, [("⬅️ Back", "period")])


def entry(p):
    return kb([("Change start", f"ed:estart:{p.id}"),
               ("Change end", f"ed:eend:{p.id}")],
              [("🗑 Delete entry", f"x:{p.id}")], [("⬅️ History", "p:history")])


def period_settings(s):
    on = s["period_reminders"]
    return kb([("🔔 Turn reminders off" if on else "🔕 Turn reminders on",
                "t:period_reminders:p:settings")],
              [("Average cycle length", "ask:cycle_length")],
              [("Average period duration", "ask:period_duration")],
              [("⬅️ Back", "period")])


def settings(s):
    return kb([("💧 Water reminders", "ws")],
              [(f"☀️ Morning {nice_time(s['morning_time'])}", "ask:morning_time")],
              [(f"✨ Day wish {nice_time(s['wish_am_time'])}", "ask:wish_am_time")],
              [(f"🌙 Night wish {nice_time(s['wish_pm_time'])}", "ask:wish_pm_time")],
              [(f"🌍 {s['timezone']}", "ask:timezone")],
              [("🔔 Notifications", "notif")],
              [("🔒 Privacy and data", "privacy")], [HOME])


def notifications(s):
    def row(label, key):
        return [(f"{'✅' if s[key] else '⬜'} {label}", f"t:{key}:notif")]
    return kb(row("Water", "water_enabled"), row("Good morning", "morning_enabled"),
              row("Day wish", "wish_am_enabled"),
              row("Night wish", "wish_pm_enabled"), [("⬅️ Settings", "settings")])


def privacy():
    return kb([("View my data", "data")], [("🗑 Delete cycle data", "p:wipe")],
              [("🗑 Delete everything", "wipe")], [("⬅️ Settings", "settings")])


def confirm(yes, back):
    return kb([("Yes, delete", yes)], [("No, go back", back)])


def suggestion(kind, day):
    return kb([("Yes, save", f"s:{kind}:{day}:yes"), ("No", f"s:{kind}:{day}:no")])
