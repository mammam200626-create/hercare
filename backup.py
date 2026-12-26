"""Keeps a copy of the database pinned in her own chat, because free
servers lose their files on restart."""
import asyncio
import logging
import os
import sqlite3

from telegram import InputMediaDocument
from telegram.error import BadRequest, Forbidden, TelegramError

import config
import web

log = logging.getLogger(__name__)
FILE = "hercare-backup.db"
CAPTION = ("\U0001F512 HerCare's private backup. Please keep this pinned, so your "
           "settings are safe if the server restarts.")


def load(db, data):
    memory = sqlite3.connect(":memory:")
    memory.deserialize(data)
    memory.backup(db.c)
    memory.close()


async def _pinned(bot, chat):
    m = (await bot.get_chat(chat)).pinned_message
    if (m and m.document and m.document.file_name == FILE
            and m.from_user and m.from_user.id == bot.id):
        return m
    return None


async def restore(bot, db):
    if db.user():
        return "data is already here"
    if not config.HER_CHAT_ID:
        return "nobody is registered yet"
    for _ in range(5):
        try:
            m = await _pinned(bot, config.HER_CHAT_ID)
            if not m:
                return "no backup found, the invite link must be opened again"
            f = await bot.get_file(m.document.file_id)
            load(db, bytes(await f.download_as_bytearray()))
            return "saved data restored"
        except (BadRequest, Forbidden):
            return "could not open the chat in HER_CHAT_ID"
        except TelegramError as e:
            log.warning("Restore failed, retrying: %s", type(e).__name__)
            await asyncio.sleep(5)
    raise RuntimeError("Could not restore the backup")


async def save(bot, db):
    user = db.user()
    if not user:
        return
    chat = user["chat_id"]
    m = await _pinned(bot, chat)
    if not db.user():
        return
    data = db.c.serialize()
    if m:
        try:
            await bot.edit_message_media(
                InputMediaDocument(data, filename=FILE, caption=CAPTION),
                chat_id=chat, message_id=m.message_id)
            return
        except BadRequest:
            log.warning("Could not edit the backup, sending a new one")
    new = await bot.send_document(chat, data, filename=FILE, caption=CAPTION,
                                  disable_notification=True)
    await bot.pin_chat_message(chat, new.message_id, disable_notification=True)


async def forget(bot, chat):
    """Empty and remove the backup when she deletes everything."""
    try:
        m = await _pinned(bot, chat)
        if m:
            await bot.edit_message_media(
                InputMediaDocument(b"deleted", filename="deleted.txt"),
                chat_id=chat, message_id=m.message_id)
            await bot.unpin_chat_message(chat, m.message_id)
            await bot.delete_message(chat, m.message_id)
    except TelegramError as e:
        log.warning("Backup removal incomplete: %s", type(e).__name__)


async def job(ctx):
    web.beat()
    if not os.getenv("PORT"):  # only needed on the server
        return
    db = ctx.bot_data["db"]
    changes = db.c.total_changes
    if changes == ctx.bot_data.get("saved"):
        return
    try:
        await save(ctx.bot, db)
        ctx.bot_data["saved"] = changes
    except TelegramError as e:
        log.warning("Backup failed, will retry: %s", type(e).__name__)
