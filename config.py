import os

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
INVITE_CODE = os.getenv("INVITE_CODE", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
ADMIN_ID = int(os.getenv("ADMIN_ID") or 0)
HER_CHAT_ID = int(os.getenv("HER_CHAT_ID") or 0)
DB_PATH = os.getenv("DB_PATH", "hercare.db")
NICKNAME = "Mammam"
MY_NAME = "Shunu"


def check():
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN is missing")
    if len(INVITE_CODE) < 12:
        raise SystemExit("INVITE_CODE must be at least 12 characters")