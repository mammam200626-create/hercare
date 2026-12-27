import logging
from datetime import datetime

import httpx
from telegram import BotCommand, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          MessageHandler, TypeHandler, filters)

from telegram.request import HTTPXRequest

import backup
import config
import handlers as h
import scheduler
import web
from db import DB

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # its URLs contain the token
logging.getLogger("apscheduler").setLevel(logging.WARNING)
log = logging.getLogger("hercare")


async def setup(app):
    await app.bot.set_my_commands([
        BotCommand("menu", "Main menu"),
        BotCommand("water", "Water reminders"),
        BotCommand("period", "Period tracker"),
        BotCommand("settings", "Settings"),
        BotCommand("cancel", "Cancel"),
    ])
    state = await backup.restore(app.bot, app.bot_data["db"])
    app.bot_data["saved"] = app.bot_data["db"].c.total_changes
    app.bot_data["started"] = datetime.now(h.IST)
    log.info("HerCare is running")
    await scheduler.tell_owner(app.bot, "\U0001F7E2 Shunu server started: " + state)


async def on_error(update, ctx):
    # Log the error only, never her message or records.
    log.error("Unhandled error", exc_info=ctx.error)


def main():
    config.check()
    web.start()
    # Reuse connections, and retry when connecting to Telegram fails.
    transport = httpx.AsyncHTTPTransport(retries=2, limits=httpx.Limits(
        max_connections=20, max_keepalive_connections=10, keepalive_expiry=60))
    request = HTTPXRequest(connect_timeout=5, read_timeout=15,
                           httpx_kwargs={'transport': transport})
    app = (Application.builder().token(config.BOT_TOKEN).request(request)
           .post_init(setup).build())
    app.bot_data["db"] = DB(config.DB_PATH)

    app.add_handler(TypeHandler(Update, h.gate), group=-1)
    app.add_handler(CommandHandler("start", h.start))
    for name, fn in {"menu": h.home, "cancel": h.home, "water": h.water_settings, "period": h.period,
                     "settings": h.settings, "status": h.status,
                     "log": h.sent_log, "next": h.next_up, "say": h.say,
                     "period_add": h.suggest_period,
                     "period_end": h.suggest_period}.items():
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(h.on_button))
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND & filters.UpdateType.MESSAGE, h.on_text))
    app.add_error_handler(on_error)

    app.job_queue.run_repeating(
        scheduler.tick, interval=15, first=5,
        job_kwargs={"max_instances": 1, "coalesce": True})
    app.job_queue.run_repeating(
        backup.job, interval=15, first=10,
        job_kwargs={"max_instances": 1, "coalesce": True})
    app.job_queue.run_repeating(scheduler.cleanup, interval=86400, first=60)
    app.run_polling(allowed_updates=["message", "callback_query"],
                    bootstrap_retries=-1)


if __name__ == "__main__":
    main()