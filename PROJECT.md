# Shunu bot (project folder and repo name: hercare)

## Instructions for the AI reading this
- The owner is a beginner on Windows. Use PowerShell or VS Code, give ONE small
  step at a time, and wait for the result.
- Never ask for the bot token, Gemini key, GitHub token or .env contents.
- Read the code below before changing it. Keep existing features working and run
  the tests before every upload.
- The owner's home internet often times out with GitHub and Telegram. Retrying or
  a phone hotspot helps. This does not affect the bot on Render.

## What it is
A private Telegram bot for ONE person: the owner's girlfriend. He calls her
Mammam, lokkhi or shona. She calls him Shunu. Bot name: Shunu, username:
@HerCare_Daily_bot. Tone: caring, natural, English mixed with Kolkata-style
Banglish.

## Features (default times, Asia/Kolkata)
- 8:00 AM good morning, always starting "Good morning lokkhi" plus a red heart
- 11:11 AM and 11:11 PM: always the same fixed text (WISH in messages.py)
- Water reminder every 2 hours, 9 AM to 9 PM. No goal and no logging, on purpose:
  she should not have to tap every time
- Optional period tracker: history, next-date estimate, optional reminders at
  10 AM. Estimates are never presented as medical advice or contraception
- Text she types goes to the owner, except answers the bot asked for
- She can change times, pause or disable messages, and delete her data
- Owner only: /status, /log (last 10 messages), /next (next 5 messages),
  /say (send her a message), /period_add and /period_end (suggest a date, she must tap Yes to save), and server start or failure alerts

## Files
- bot.py: starts everything
- config.py: settings from environment variables, plus nicknames
- handlers.py: access control, screens, buttons, typed replies
- keyboards.py: button layouts
- scheduler.py: checks every 15 seconds for due messages and sends them
- logic.py: parsing, cycle estimates, which messages are due
- messages.py: ready-made messages, no AI
- my_lines.txt: the owner's own lines, one per line, "type: text", where type is
  water, morning, wish_am or wish_pm
- db.py: SQLite storage
- backup.py: saves the database as a pinned file in the user's chat, restores it
- web.py: small web page that UptimeRobot checks
- test_hercare.py: 15 automated tests
- .env: secrets, only on the owner's PC, never uploaded

## Hosting
- Render free web service. Build: pip install -r requirements.txt
  Start: python bot.py
- GitHub repo: mammam200626-create/hercare. Render deploys after each push.
- UptimeRobot checks the Render address every 5 minutes so it does not sleep.
- Free Render loses local files on restart, so backup.py restores the database
  from the pinned file in the chat given by HER_CHAT_ID.
- Do not run the bot on the PC while it runs on Render: one token, one copy.

## Environment variables on Render
BOT_TOKEN, INVITE_CODE (GEMINI_ ones are unused and can be deleted)
ADMIN_ID: always the owner's chat ID
HER_CHAT_ID: chat ID of the registered user, needed to restore the backup.
If the start message says "nobody is registered yet" after a restart, this
variable is missing.

## Rules that must not break
- Only one registered user. Strangers get "This is a private bot".
- Period data never goes to the owner through the bot or to /log.
  He can suggest dates but is never told her answer.
- She is told that the server's owner could technically open the data.
- Keep the backup filename hercare-backup.db, because restore looks for it.
- Each slot is recorded before sending, to prevent duplicates. Morning and 11:11
  messages send once a day. Late messages are skipped, not sent in a batch.
- Avoid deploying close to a message time.

## How to update the code
    python -m pytest -q
    git add .
    git commit -m "What changed"
    git -c credential.helper= push -u origin main
The push asks for a password: paste a GitHub token with Contents read and write
access to this repo. Google sign-in and passwords do not work there.

## Status on 27 December 2026
Live on Render. Gemini removed. Handover to her planned for this evening,
so ask the owner if it is done.
Still to check: a full day of messages.

## Giving it to her
1. Owner: Settings, Privacy and data, Delete everything. /status must say no one
   is registered.
2. Make a new code: python -c "import secrets; print(secrets.token_hex(12))"
3. On Render set INVITE_CODE to it, delete HER_CHAT_ID, save, wait for restart.
4. Send her https://t.me/HerCare_Daily_bot?start=NEW_CODE
   The owner must not open it: the first person to use it is registered.
5. The bot sends the owner her chat ID. Set HER_CHAT_ID on Render to it and save.
   The start message should say "saved data restored".
6. Tell her to keep the pinned file, that the messages are automatic, and that the
   period tracker is optional.

## Ideas for later
More personal lines, or a paid Render worker with a disk for better reliability.
