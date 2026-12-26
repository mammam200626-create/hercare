import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TelegramError, TimedOut

import config
from logic import due_slots, estimate
from messages import generate

log = logging.getLogger(__name__)
PERIOD_TEXT = "🌸 A little private note: have a look at your tracker when you're free."
_ready = {}  # text kept between retries, so retries don't call the AI again


def current_slots(db, s, now):
    upcoming = None
    if s["period_reminders"]:
        upcoming = estimate(db.periods(s["chat_id"]), s["cycle_length"],
                            s["period_duration"])["next"]
    return due_slots(s, now, upcoming)


def skip_current(db, chat_id):
    """After a settings change, don't instantly send something for the past."""
    s = db.settings(chat_id)
    for _, slot in current_slots(db, s, datetime.now(ZoneInfo(s["timezone"]))):
        db.claim(chat_id, slot)


async def tick(ctx):
    db = ctx.bot_data["db"]
    ctx.bot_data["last_tick"] = datetime.now(ZoneInfo("Asia/Kolkata"))
    user = db.user()
    if not user:
        return
    chat = user["chat_id"]
    s = db.settings(chat)
    now = datetime.now(ZoneInfo(s["timezone"]))
    for category, slot in current_slots(db, s, now):
        if db.claim(chat, slot):
            await deliver(ctx.bot, db, chat, category, slot)


async def tell_owner(bot, text):
    if config.ADMIN_ID:
        try:
            await bot.send_message(config.ADMIN_ID, text)
        except TelegramError as e:
            log.warning("Owner notice failed: %s", type(e).__name__)


async def deliver(bot, db, chat, category, slot):
    if slot not in _ready:
        _ready.clear()
        _ready[slot] = (PERIOD_TEXT if category == "period"
                        else await generate(db, chat, category))
    text = _ready[slot]
    if not db.user():  # she deleted her data while we were generating
        return
    try:
        await bot.send_message(chat, text)
    except (Forbidden, BadRequest) as e:
        log.error("Cannot deliver %s: %s", category, type(e).__name__)
        if category != "period":
            await tell_owner(bot, f"\u26a0\ufe0f Could not send {category}: "
                                  f"{type(e).__name__}")
        return
    except TimedOut as e:
        if isinstance(e.__cause__, httpx.ConnectTimeout):
            db.release(chat, slot)  # never reached Telegram, safe to retry
            return
        # It may have arrived, so don't risk sending it twice.
        log.warning("Timed out delivering %s", category)
    except (RetryAfter, NetworkError) as e:
        log.warning("Will retry %s: %s", category, type(e).__name__)
        db.release(chat, slot)
        return
    _ready.pop(slot, None)
    if category != "period" and db.user():
        db.add_message(chat, category, text)


async def cleanup(ctx):
    ctx.bot_data["db"].prune()