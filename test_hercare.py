import asyncio
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import config
import messages
from db import DB, utc_iso
from handlers import save_date
from logic import (Period, due_slots, estimate, parse_date, parse_int, parse_time,
                   progress_text, validate_period)

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 12, 26)


@pytest.fixture
def db(tmp_path):
    d = DB(str(tmp_path / "t.db"))
    d.register(1, "Test")
    yield d
    d.c.close()


def at(h, m):
    return datetime(2026, 12, 26, h, m, 5, tzinfo=IST)


def cats(db, now):
    return {c for c, _ in due_slots(db.settings(1), now)}


def test_parsing():
    assert parse_time("11:11 PM") == "23:11"
    assert parse_time("25:00") is None
    assert parse_date("31-02-2026", TODAY) is None
    assert parse_int("300 ml", 1, 3000) == 300
    assert parse_int("-5", 1, 3000) is None


def test_schedule(db):
    assert cats(db, at(8, 0)) == {"morning"}
    assert cats(db, at(11, 11)) == {"water", "wish_am"}
    assert cats(db, at(23, 11)) == {"wish_pm"}
    assert cats(db, at(21, 0)) == {"water"}
    assert cats(db, at(10, 0)) == set()
    assert cats(db, at(8, 40)) == set()  # too late, so not sent


def test_pause_and_disable(db):
    db.set(1, "water_paused_until", utc_iso(at(14, 0)))
    assert "water" not in cats(db, at(13, 0))
    assert "water" in cats(db, at(15, 0))
    db.set(1, "water_enabled", 0)
    assert "water" not in cats(db, at(15, 0))


def test_no_duplicates_after_restart(tmp_path):
    path = str(tmp_path / "r.db")
    a = DB(path)
    a.register(1, "Test")
    assert a.claim(1, "morning:2026-12-26")
    a.c.close()
    b = DB(path)
    assert not b.claim(1, "morning:2026-12-26")
    assert b.settings(1)["water_goal"] == 2000
    b.c.close()


def test_water_and_daily_reset(db):
    now = datetime.now(IST)
    db.add_water(1, 250)
    db.add_water(1, 500)
    assert db.water_today(1, now) == 750
    assert db.water_today(1, now + timedelta(days=1)) == 0
    db.undo_water(1, now)
    assert db.water_today(1, now) == 250
    assert "50%" in progress_text(1000, 2000)


def test_period_validation():
    old = [Period(1, date(2026, 12, 1), date(2026, 12, 5))]
    assert validate_period(old, date(2026, 12, 1), None, TODAY)
    assert validate_period(old, date(2026, 12, 27), None, TODAY)
    assert validate_period([], date(2026, 12, 5), date(2026, 12, 1), TODAY)
    assert validate_period(old, date(2026, 12, 26), None, TODAY) is None


def test_estimate():
    ps = [Period(1, date(2026, 11, 1), date(2026, 11, 5)),
          Period(2, date(2026, 11, 29), date(2026, 12, 3))]
    e = estimate(ps)
    assert (e["cycle"], e["duration"], e["next"]) == (28, 5, date(2026, 12, 27))
    assert estimate([])["next"] is None


def test_period_record_edit_delete(db):
    assert save_date(db, 1, "start", 0, date(2026, 12, 20), TODAY)[0]
    p = db.periods(1)[0]
    assert save_date(db, 1, "eend", p.id, date(2026, 12, 24), TODAY)[0]
    assert save_date(db, 1, "estart", p.id, date(2026, 12, 19), TODAY)[0]
    assert db.periods(1)[0].start == date(2026, 12, 19)
    assert db.periods(999) == []  # another account sees nothing
    db.delete_period(1, p.id)
    assert db.periods(1) == []


def test_one_user_and_full_delete(db):
    assert not db.register(2, "Stranger")
    db.add_water(1, 250)
    db.add_period(1, date(2026, 12, 20))
    db.delete_user(1)
    for table in ("users", "settings", "water_logs", "period_logs"):
        assert db.c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_wish_is_always_the_same(db):
    for category in ("wish_am", "wish_pm"):
        text = asyncio.run(messages.generate(db, 1, category))
        assert text == "11:11 \u2728\ufe0f\nStay forever Mammam \U0001F9FF\u2764\ufe0f"


def test_morning_lines_do_not_repeat(db):
    seen = []
    for _ in range(5):
        text = asyncio.run(messages.generate(db, 1, "morning"))
        assert text.startswith("Good morning lokkhi \u2764\ufe0f")
        seen.append(text)
        db.add_message(1, "morning", text)
    assert len(set(seen)) == 5


def test_backup_and_restore(db, tmp_path):
    import backup
    db.set(1, "morning_time", "07:30")
    db.add_period(1, date(2026, 12, 20))
    fresh = DB(str(tmp_path / "fresh.db"))
    backup.load(fresh, db.c.serialize())
    assert fresh.settings(1)["morning_time"] == "07:30"
    assert len(fresh.periods(1)) == 1
    fresh.c.close()


def test_next_messages(db):
    from logic import next_messages
    found = next_messages(db.settings(1), at(21, 30), 3)
    assert [c for _, c in found] == ["wish_pm", "morning", "water"]


def test_suggested_period_needs_her_yes(db):
    from types import SimpleNamespace as NS

    import handlers

    async def edit(text, reply_markup=None):
        pass
    update = NS(callback_query=NS(edit_message_text=edit), effective_chat=NS(id=1))
    ctx = NS(bot_data={"db": db}, user_data={})
    day = (datetime.now(IST).date() - timedelta(days=2)).isoformat()

    def tap(choice):
        asyncio.run(handlers.answer_suggestion(
            update, ctx, ["s", "start", day, choice]))
    tap("yes")
    assert db.periods(1) == []  # tracker not turned on yet
    assert ctx.user_data["suggested"] == ("start", day)
    db.set(1, "period_consent", 1)
    tap("no")
    assert db.periods(1) == []
    tap("yes")
    assert db.periods(1)[0].start.isoformat() == day


def test_typed_message_goes_to_owner(db, monkeypatch):
    from types import SimpleNamespace as NS

    import handlers
    monkeypatch.setattr(config, "ADMIN_ID", 99)
    sent = []

    async def send(chat, text):
        sent.append((chat, text))

    async def reply(text, reply_markup=None):
        pass

    def type_text(text):
        message = NS(text=text, reply_text=reply, reply_to_message=None)
        update = NS(message=message, callback_query=None,
                    effective_chat=NS(id=1, send_message=reply))
        ctx = NS(bot_data={"db": db}, user_data={}, bot=NS(send_message=send))
        asyncio.run(handlers.on_text(update, ctx))
    type_text("kheyechi")
    assert sent == [(99, "\U0001F48C Mammam: kheyechi")]
    type_text("20-12-2026")  # may be a period date, so never forwarded
    assert len(sent) == 1
