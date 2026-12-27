import hmac
from contextlib import suppress
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from telegram.error import BadRequest, TelegramError
from telegram.ext import ApplicationHandlerStop

import backup
import config
import keyboards as k
from db import utc_iso
from logic import (estimate, next_messages, nice_date, parse_date, parse_int,
                   parse_time,
                   validate_period)
from scheduler import skip_current, tell_owner

HOME = ("Hello, Mammam! \U0001F337\nLet's take care of you today.\n\n"
        "Anything you type here comes to me. Button taps and dates you add to "
        "the tracker don't.\n\n"
        "- tomar Shunu \u2764\ufe0f")
CONSENT = (
    "🌸 Before you start\n\n"
    "This tracker is optional. The bot never sends these dates to anyone else or "
    "to the AI service. But they are stored in a database on a server, and the "
    "person who runs that server could technically open it. A backup may also "
    "be kept as a pinned file in this chat.\n\n"
    "Shunu can suggest a date for you, but only you can save it, and the bot "
    "doesn't tell him your answer.\n\n"
    "Only add what you're comfortable with. You can delete it at any time."
)
ESTIMATE_NOTE = ("These are only estimates. Please don't use them as "
                 "contraception or medical advice.")
PROMPTS = {
    "water_start": "When should water reminders start? For example 9:00 AM",
    "water_end": "When should water reminders end? For example 9:00 PM",
    "morning_time": "What time for the good morning message? For example 8:00 AM",
    "wish_am_time": "What time for the day wish? For example 11:11 AM",
    "wish_pm_time": "What time for the night wish? For example 11:11 PM",
    "timezone": "Send your timezone, for example Asia/Kolkata",
    "cycle_length": "Average days from one period start to the next? (15 to 90)",
    "period_duration": "How many days does your period usually last? (1 to 20)",
}
NUMBERS = {"cycle_length": (15, 90), "period_duration": (1, 20)}


def ctx_info(update, ctx):
    db = ctx.bot_data["db"]
    chat = update.effective_chat.id
    s = db.settings(chat)
    return db, chat, s, datetime.now(ZoneInfo(s["timezone"]))


async def show(update, text, markup=None):
    if update.callback_query:
        try:
            await update.callback_query.edit_message_text(text, reply_markup=markup)
        except BadRequest as e:
            if "not modified" not in str(e).lower():
                await update.effective_chat.send_message(text, reply_markup=markup)
    else:
        await update.effective_chat.send_message(text, reply_markup=markup)


# ---------- access ----------
OWNER = ("/status", "/log", "/next", "/period_add", "/period_end", "/say")


async def gate(update, ctx):
    """Runs before every handler. Only her private chat gets through."""
    chat, user = update.effective_chat, update.effective_user
    if not chat or not user or user.is_bot or chat.type != "private":
        raise ApplicationHandlerStop
    command = (update.message.text or "") if update.message else ""
    if (config.ADMIN_ID and user.id == config.ADMIN_ID
            and (command.split() or [""])[0].split("@")[0].lower() in OWNER):
        return
    registered = ctx.bot_data["db"].user()
    if registered and registered["chat_id"] == user.id:
        return
    text = (update.message.text or "") if update.message else ""
    if not registered and text.startswith("/start"):
        return
    if update.message:
        await update.message.reply_text("This is a private bot. 🌷")
    raise ApplicationHandlerStop


async def start(update, ctx):
    db, chat = ctx.bot_data["db"], update.effective_chat.id
    ctx.user_data.clear()
    if not db.user():
        code = ctx.args[0] if ctx.args else ""
        if not hmac.compare_digest(code.encode(), config.INVITE_CODE.encode()):
            await update.message.reply_text("Please open the private invite link. 🌷")
            return
        db.register(chat, update.effective_user.first_name)
        skip_current(db, chat)
        await tell_owner(ctx.bot, "Someone registered. On Render, set "
                                  f"HER_CHAT_ID to {chat}")
    await show(update, HOME, k.main_menu())


# ---------- owner commands ----------
IST = ZoneInfo("Asia/Kolkata")


async def status(update, ctx):
    if update.effective_user.id != config.ADMIN_ID:
        return
    minutes = int((datetime.now(IST) - ctx.bot_data["started"]).total_seconds() // 60)
    tick = ctx.bot_data.get("last_tick")
    await update.effective_chat.send_message(
        "\u2705 Shunu is running\n\n"
        f"Running for: {minutes // 60}h {minutes % 60}m\n"
        f"Last schedule check: {tick.strftime('%I:%M:%S %p') if tick else 'not yet'}\n"
        f"Someone registered: {'yes' if ctx.bot_data['db'].user() else 'no'}")


async def sent_log(update, ctx):
    if update.effective_user.id != config.ADMIN_ID:
        return
    # Period reminders are never stored here, so they can't appear.
    rows = ctx.bot_data["db"].c.execute(
        "SELECT category, message_text, sent_at FROM message_history "
        "ORDER BY id DESC LIMIT 10").fetchall()
    lines = [f"{datetime.fromisoformat(r['sent_at']).astimezone(IST):%d %b, %I:%M %p}"
             f" ({r['category']})\n{r['message_text']}" for r in rows]
    await update.effective_chat.send_message(
        "\U0001F4DC Last messages sent\n\n" + ("\n\n".join(lines) or "Nothing yet."))


NAMES = {"morning": "Good morning", "wish_am": "11:11 day wish",
         "wish_pm": "11:11 night wish", "water": "Water"}


async def next_up(update, ctx):
    if update.effective_user.id != config.ADMIN_ID:
        return
    db = ctx.bot_data["db"]
    user = db.user()
    if not user:
        await update.effective_chat.send_message("No one is registered yet.")
        return
    s = db.settings(user["chat_id"])
    found = next_messages(s, datetime.now(ZoneInfo(s["timezone"])))
    lines = [f"{t.astimezone(IST):%a %d %b, %I:%M %p} - {NAMES[c]}"
             for t, c in found]
    await update.effective_chat.send_message(
        "Next messages\n\n" + ("\n".join(lines) or "All messages are off."))


def suggestion_text(kind, day):
    what = "ended" if kind == "eend" else "started"
    return (f"\U0001F338 Shunu thinks your period {what} on "
            f"{nice_date(datetime.fromisoformat(day))}. Save it?")


async def suggest_period(update, ctx):
    """The owner can only suggest a date. He never sees her answer."""
    if update.effective_user.id != config.ADMIN_ID:
        return
    reply = update.effective_chat.send_message
    user = ctx.bot_data["db"].user()
    if not user:
        await reply("No one is registered yet.")
        return
    command = update.message.text.split()[0].split("@")[0].lower()
    today = datetime.now(IST).date()
    d = parse_date(ctx.args[0] if ctx.args else "", today)
    if not d or d > today or d < today - timedelta(days=730):
        await reply(f"Send a past date like this: {command} {today:%d-%m-%Y}")
        return
    kind, day = "eend" if command == "/period_end" else "start", d.isoformat()
    try:
        await ctx.bot.send_message(user["chat_id"], suggestion_text(kind, day),
                                   reply_markup=k.suggestion(kind, day))
    except TelegramError:
        await reply("Could not send it. Please try again.")
        return
    await reply("Sent to her. Only she can save it, and I won't show her answer.")


async def answer_suggestion(update, ctx, part):
    db, chat, s, now = ctx_info(update, ctx)
    kind, day, choice = part[1:]
    if choice == "no":
        await show(update, "Okay, nothing was saved. \U0001F337")
        return
    if not s["period_consent"]:
        ctx.user_data["suggested"] = (kind, day)
        await show(update, CONSENT, k.consent())
        return
    pid = 0
    if kind == "eend":
        p = next((p for p in db.periods(chat) if p.end is None), None)
        if not p:
            await show(update, "There's no open period to end.", k.period())
            return
        pid = p.id
    _, msg = save_date(db, chat, kind, pid, parse_date(day, now.date()), now.date())
    await show(update, msg, k.period())


# ---------- screens ----------
async def home(update, ctx):
    ctx.user_data.clear()
    await show(update, HOME, k.main_menu())


async def water_settings(update, ctx):
    db, chat, s, now = ctx_info(update, ctx)
    status = "on" if s["water_enabled"] else "off"
    until = s["water_paused_until"]
    if until:
        t = datetime.fromisoformat(until).astimezone(now.tzinfo)
        if t > now:
            status += f", paused until {t:%d %b, %I:%M %p}"
        else:
            db.set(chat, "water_paused_until", None)
            s = db.settings(chat)
    await show(update, f"💧 Water settings\n\nReminders are {status}.",
               k.water_settings(s))


async def settings(update, ctx):
    s = ctx_info(update, ctx)[2]
    await show(update, "⚙️ Settings\n\nTap a time to change it.", k.settings(s))


async def notifications(update, ctx):
    s = ctx_info(update, ctx)[2]
    await show(update, "🔔 What should I send you?", k.notifications(s))


async def period(update, ctx):
    s = ctx_info(update, ctx)[2]
    if not s["period_consent"]:
        await show(update, CONSENT, k.consent())
    else:
        await show(update, "🌸 Period Tracker\n\nPrivate, and only what you "
                           "choose to add.", k.period())


async def period_settings(update, ctx):
    s = ctx_info(update, ctx)[2]
    length = f"{s['cycle_length']} days" if s["cycle_length"] else "not set"
    duration = f"{s['period_duration']} days" if s["period_duration"] else "not set"
    await show(update,
               f"🌸 Period settings\n\nAverage cycle: {length}\n"
               f"Average period: {duration}\n\nBoth are optional, and your recorded "
               "history is used first. Reminders come at 10 AM, 2 days before and on "
               "the estimated date, and don't show any dates.", k.period_settings(s))


async def period_info(update, ctx):
    db, chat, s, now = ctx_info(update, ctx)
    e = estimate(db.periods(chat), s["cycle_length"], s["period_duration"])
    lines = ["🌸 Cycle information\n"]
    if e["next"]:
        lines.append(f"Estimated next period: around {nice_date(e['next'])}")
        if e["next"] < now.date():
            lines.append("That date has passed. Cycles naturally vary, but a doctor "
                         "can help if something worries you.")
    else:
        lines.append("Add a period start plus your average cycle length, or record "
                     "two period starts, to see an estimate.")
    if e["cycle"]:
        source = "from your history" if e["from_history"] else "from your settings"
        lines.append(f"Estimated cycle length: {e['cycle']} days ({source})")
    if e["duration"]:
        lines.append(f"Average period: {e['duration']} days")
    lines.append("\n" + ESTIMATE_NOTE)
    await show(update, "\n".join(lines), k.period())


def entry_text(p):
    return f"{nice_date(p.start)} to {nice_date(p.end) if p.end else 'not ended yet'}"


async def period_history(update, ctx):
    db, chat, _, _ = ctx_info(update, ctx)
    entries = db.periods(chat)
    body = "\n".join("• " + entry_text(p) for p in entries[:12]) or "Nothing yet."
    await show(update, f"🌸 Cycle history\n\n{body}\n\nTap an entry to change it.",
               k.history(entries))


async def show_entry(update, ctx, pid):
    db, chat, _, _ = ctx_info(update, ctx)
    p = next((p for p in db.periods(chat) if p.id == pid), None)
    if p:
        await show(update, "🌸 " + entry_text(p), k.entry(p))
    else:
        await period_history(update, ctx)


async def my_data(update, ctx):
    db, chat, s, now = ctx_info(update, ctx)
    entries = db.periods(chat)
    periods = "\n".join("• " + entry_text(p) for p in entries[:40]) or "None"
    await show(update,
               f"🔒 Your data\n\nName: {db.user()['first_name']}\n"
               f"Timezone: {s['timezone']}\n"
               f"Average cycle: {s['cycle_length'] or 'not set'}\n"
               f"Average period: {s['period_duration'] or 'not set'}\n"
               f"Period entries ({len(entries)}):\n{periods}\n\nI also keep your "
               "settings and the messages I've sent you.", k.privacy())


# ---------- period dates ----------
def save_date(db, chat, kind, pid, d, today):
    """Return (saved, message)."""
    entries = db.periods(chat)
    if kind == "start":
        if any(p.end is None and p.start < d for p in entries):
            return False, "Your last period has no end date yet. Please add that first."
        error = validate_period(entries, d, None, today)
        if error:
            return False, error
        db.add_period(chat, d)
        return True, f"Saved. Period started {nice_date(d)}. Take it easy, mammam. 🌷"
    p = next((p for p in entries if p.id == pid), None)
    if not p:
        return False, "I couldn't find that entry."
    new_start, new_end = (d, p.end) if kind == "estart" else (p.start, d)
    error = validate_period(entries, new_start, new_end, today, ignore_id=p.id)
    if error:
        return False, error
    db.update_period(chat, p.id, new_start, new_end)
    return True, "Saved. 🌷"


async def ask_date(update, kind, pid=0):
    await show(update, "Which date?", k.dates(kind, pid))


# ---------- buttons ----------
SCREENS = {"home": home, "water": water_settings, "progress": water_settings,
           "ws": water_settings,
           "settings": settings, "notif": notifications, "period": period,
           "p:settings": period_settings, "p:info": period_info,
           "p:history": period_history, "data": my_data}
TOGGLES = {"water_enabled", "morning_enabled", "wish_am_enabled",
           "wish_pm_enabled", "period_reminders"}


async def on_button(update, ctx):
    q = update.callback_query
    with suppress(TelegramError):  # the tap may be old if the bot was offline
        await q.answer()
    ctx.user_data.pop("await", None)
    db, chat, s, now = ctx_info(update, ctx)
    data = q.data
    part = data.split(":")

    needs_consent = part[0] in ("p", "d", "e", "ed", "x")
    if needs_consent and data not in ("p:consent", "p:wipe", "p:wipe_yes") \
            and not s["period_consent"]:
        await period(update, ctx)
    elif data in SCREENS:
        await SCREENS[data](update, ctx)

    # water
    elif part[0] in ("r", "w"):  # buttons on old messages
        await water_settings(update, ctx)
    elif part[0] == "wi":
        db.set(chat, "water_interval", int(part[1]))
        skip_current(db, chat)
        await water_settings(update, ctx)
    elif part[0] == "wp":
        until = None
        if part[1] == "2h":
            until = utc_iso(now + timedelta(hours=2))
        elif part[1] == "today":
            until = utc_iso((now + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0))
        db.set(chat, "water_paused_until", until)
        skip_current(db, chat)
        await water_settings(update, ctx)

    # settings
    elif part[0] == "t" and part[1] in TOGGLES:
        db.set(chat, part[1], 0 if s[part[1]] else 1)
        skip_current(db, chat)
        await SCREENS[":".join(part[2:])](update, ctx)
    elif part[0] == "ask" and part[1] in PROMPTS:
        ctx.user_data["await"] = part[1]
        await show(update, PROMPTS[part[1]], k.kb([("Cancel", "home")]))
    elif data == "privacy":
        await show(update, "🔒 Privacy and data\n\nOnly your Telegram account can "
                           "use this bot. The person who runs it can see which "
                           "daily messages were sent, but the bot never shows "
                           "them your period details. Messages you type "
                           "here are sent to Shunu.", k.privacy())
    elif data == "wipe":
        await show(update, "Delete everything? Your cycle, settings and "
                           "message history will be removed, and all messages will "
                           "stop. This can't be undone.",
                   k.confirm("wipe_yes", "privacy"))
    elif data == "wipe_yes":
        db.delete_user(chat)
        await backup.forget(ctx.bot, chat)
        ctx.user_data.clear()
        await show(update, "Everything is deleted. To come back, open your invite "
                           "link again. Take care. 🌷")

    # period
    elif data == "p:consent":
        db.set(chat, "period_consent", 1)
        pending = ctx.user_data.pop("suggested", None)
        if pending:
            await show(update, suggestion_text(*pending), k.suggestion(*pending))
        else:
            await period(update, ctx)
    elif part[0] == "s":
        await answer_suggestion(update, ctx, part)
    elif data == "p:start":
        await ask_date(update, "start")
    elif data == "p:end":
        p = next((p for p in db.periods(chat) if p.end is None), None)
        if p:
            await ask_date(update, "eend", p.id)
        else:
            await show(update, "There's no open period to end. You can edit older "
                               "ones from Cycle history.", k.period())
    elif data == "p:last":
        entries = db.periods(chat)
        if entries:
            await show_entry(update, ctx, entries[0].id)
        else:
            await period_history(update, ctx)
    elif data == "p:wipe":
        await show(update, "Delete all your cycle data? This can't be undone.",
                   k.confirm("p:wipe_yes", "home"))
    elif data == "p:wipe_yes":
        db.wipe_cycle(chat)
        await show(update, "All your cycle data is deleted. 🌷", k.main_menu())
    elif part[0] == "e":
        await show_entry(update, ctx, int(part[1]))
    elif part[0] == "ed":
        await ask_date(update, part[1], int(part[2]))
    elif part[0] == "x":
        db.delete_period(chat, int(part[1]))
        await period_history(update, ctx)
    elif part[0] == "d":
        kind, pid, when = part[1], int(part[2]), part[3]
        if when == "other":
            ctx.user_data["await"] = ("date", kind, pid)
            await show(update, "Send the date as DD-MM-YYYY, for example "
                               f"{now:%d-%m-%Y}", k.kb([("Cancel", "period")]))
        else:
            _, msg = save_date(db, chat, kind, pid, parse_date(when, now.date()),
                               now.date())
            await show(update, msg, k.period())


# ---------- messages between them ----------
async def say(update, ctx):
    if update.effective_user.id != config.ADMIN_ID:
        return
    reply = update.effective_chat.send_message
    user = ctx.bot_data["db"].user()
    parts = update.message.text.split(maxsplit=1)
    if not user:
        await reply("No one is registered yet.")
    elif len(parts) < 2:
        await reply("Write it like this: /say love you")
    else:
        try:
            await ctx.bot.send_message(
                user["chat_id"], f"{parts[1]}\n- tomar {config.MY_NAME}")
        except TelegramError:
            await reply("Could not send it. Please try again.")
            return
        await reply("Sent to her. \u2764\ufe0f")


async def pass_to_owner(update, ctx):
    """Send what she typed to the owner, and tell her that it was sent."""
    text = update.message.text
    # A lone date, time or number may be a tracker answer, so keep it private.
    if (not config.ADMIN_ID or parse_date(text, datetime.now(IST).date())
            or parse_time(text) or text.strip().isdigit()):
        await home(update, ctx)
        return
    # Quote only daily messages, never period screens.
    quoted, about = update.message.reply_to_message, ""
    if quoted and quoted.text and ctx.bot_data["db"].c.execute(
            "SELECT 1 FROM message_history WHERE message_text = ?",
            (quoted.text,)).fetchone():
        about = f"\n\n(reply to: {quoted.text})"
    try:
        await ctx.bot.send_message(
            config.ADMIN_ID, f"\U0001F48C {config.NICKNAME}: {text}{about}"[:4000])
    except TelegramError:
        await update.message.reply_text("I couldn't send that. Please try again.")
        return
    await update.message.reply_text("Sent to Shunu \u2764\ufe0f",
                                    reply_markup=k.kb([k.HOME]))


# ---------- typed replies ----------
async def on_text(update, ctx):
    waiting = ctx.user_data.get("await")
    if not waiting:
        await pass_to_owner(update, ctx)
        return
    db, chat, s, now = ctx_info(update, ctx)
    text = update.message.text
    reply = update.message.reply_text

    if isinstance(waiting, tuple):
        d = parse_date(text, now.date())
        if not d:
            await reply("I couldn't read that date. Try DD-MM-YYYY.")
            return
        saved, msg = save_date(db, chat, waiting[1], waiting[2], d, now.date())
        if saved:
            ctx.user_data.pop("await")
        await reply(msg, reply_markup=k.period())
        return

    if waiting in NUMBERS:
        value = parse_int(text, *NUMBERS[waiting])
    elif waiting == "timezone":
        try:
            value = ZoneInfo(text.strip()).key
        except Exception:  # invalid names raise several different errors
            value = None
    else:
        value = parse_time(text)
    if value is None:
        await reply("Hmm, that doesn't look right. " + PROMPTS[waiting])
        return
    first = value if waiting == "water_start" else s["water_start"]
    last = value if waiting == "water_end" else s["water_end"]
    if first >= last:
        await reply("The start time must be earlier than the end time. Try again.")
        return
    ctx.user_data.pop("await")
    db.set(chat, waiting, value)
    skip_current(db, chat)
    await reply("Saved. 🌷")
    if waiting in ("cycle_length", "period_duration"):
        await period_settings(update, ctx)
    elif waiting.startswith("water"):
        await water_settings(update, ctx)
    else:
        await settings(update, ctx)