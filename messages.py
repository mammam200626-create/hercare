"""AI messages with duplicate detection and offline fallbacks.
Only the style, nickname and earlier bot messages go to the AI provider."""
import logging
import random
import re
from pathlib import Path
from difflib import SequenceMatcher

import httpx

import config

log = logging.getLogger(__name__)
GREETING = "Good morning lokkhi ❤️"

BRIEFS = {
    "water": ("a tiny reminder to drink some water", "caring, a little teasing", 160),
    "morning": (f'a good morning message starting exactly with "{GREETING}"',
                "romantic, sweet, slightly playful", 280),
    "wish_am": ("an 11:11 AM message inviting her to make a wish",
                "hopeful, sweet, encouraging", 220),
    "wish_pm": ("an 11:11 PM message about a wish, dreams or a peaceful night",
                "romantic, peaceful, affectionate", 220),
}

FALLBACKS = {
    "water": [
        "Jol khao mammam, amar jonno. \u2764\ufe0f",
        "Ek chumuk jol, ekta chumu. Deal? \U0001F618",
        "Mammam, jol kheye nao. Love you. \u2764\ufe0f",
        "Amar lokkhi ta jol kheyeche? \U0001F97A",
        "Jol khao shona, tomake amar shara jibon lagbe. \u2764\ufe0f",
        "Pashe thakle nije khaiye ditam. Jol khao mammam. \U0001FAC2",
        "Tomar jotno mane amar shanti. Jol khao, shona. \U0001F497",
        "Miss you mammam. Ektu jol khao. \u2764\ufe0f",
        "Ek glass jol, amar naam e. \u2764\ufe0f",
        "Jol khao shona, tumi amar shob. \U0001F497",
        "Amar mammam er jonno ek glass bhalobasha. \U0001F4A7\u2764\ufe0f",
        "Jol khele ekta tight hug pabe. \U0001FAC2",
        "Tomar kothai bhabchi mammam. Jol kheyecho? \U0001F497",
        "Shona, ek chumuk jol, shudhu amar jonno. \U0001F618",
    ],
    "morning": [
        "Uthe poro mammam. Breakfast miss korbe na, okay? 🫂",
        "Hope you slept well, shona. Aajker din ta khub bhalo katuk.",
        "Ghum bhanglo? Take it slow today, ami achi. 💗",
        "Aaj ektu beshi hasbe, promise? Your smile is my favourite thing.",
        "New day, and you're still my first thought. Bhalo theko, mammam.",
        "Age jol, tarpor breakfast, tarpor baki duniya. Okay, shona?",
        "Sending you a big hug to start the day. Nijer kheyal rekho. 🫂",
        "Whatever today brings, tumi thik shamle nebe. I know you, mammam.",
    ],
    "wish_am": [
        "Mammam, it's 11:11! Chokh bondho kore ekta wish koro. ✨",
        "11:11, shona. I hope something lovely finds you today.",
        "Make a wish, mammam. A big one, no being shy. 😄",
        "It's 11:11! I'm wishing you good health and lots of reasons to smile.",
        "Tomar shob shopno shotti hok, shona. Happy 11:11. ❤️",
        "11:11 already! Ekta wish tomar, ekta amar. Mine is about you.",
        "Quick, make a wish! I hope today is gentle with you, mammam.",
        "11:11, and I'm cheering for every little dream you have. 🌷",
    ],
    "wish_pm": [
        "11:11, mammam. My wish is still the same: you, happy. ❤️",
        "One last wish before the day ends, shona. Shanti te ghumiyo. 🌙",
        "It's 11:11. Wherever life takes us, I hope it's together.",
        "Make a wish, mammam. Baki chinta gulo kal dekha jabe. 🌙",
        "11:11, and you're on my mind. Mishti shopno dekho, shona.",
        "Aajker moto shob chinta rekhe dao. You did enough today. 🫂",
        "If wishes work at 11:11, you'll have a very beautiful life.",
        "A quiet little wish for us, mammam. Good night when you get there. ❤️",
    ],
}


SIGN = f"\n- tomar {config.MY_NAME}"


def my_lines(category):
    """Lines written by hand in my_lines.txt, for example  morning: text"""
    path = Path(__file__).with_name("my_lines.txt")
    if not path.exists():
        return []
    found = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        kind, _, text = line.partition(":")
        if kind.strip().lower() == category and text.strip():
            found.append(clean(category, text))
    return found


def _body(text):
    text = re.sub(r"^good morning,?\s+lokkhi\W*", "", text.strip(), flags=re.I)
    return re.sub(r"[^\w\s]", "", text.lower()).strip()


def too_similar(text, previous):
    a = _body(text)
    words_a = set(a.split())
    for old in previous:
        b = _body(old)
        words_b = set(b.split())
        union = words_a | words_b
        if not union or len(words_a & words_b) / len(union) > 0.6:
            return True
        if SequenceMatcher(None, a, b).ratio() > 0.8:
            return True
    return False


def clean(category, text):
    text = text.strip().strip('"“”').strip()
    if category == "morning":
        rest = re.sub(r"^good morning,?\s+lokkhi[^\w]*", "", text, flags=re.I)
        text = f"{GREETING} {rest}".strip()
    return text


def fallback(category, previous):
    options = [clean(category, t) for t in FALLBACKS[category]]
    recent = {p.removesuffix(SIGN) for p in previous[:len(options) - 2]}
    text = random.choice([o for o in options if o not in recent] or options)
    return text + (SIGN if random.random() < 0.4 else '')


async def _ask_gemini(category, previous, nickname):
    task, tone, max_chars = BRIEFS[category]
    sign = (f'End with a short sign-off using the name {config.MY_NAME}.'
            if random.random() < 0.4 else 'Do not sign it.')
    avoid = "\n".join(f"- {m}" for m in previous[:8]) or "- (none yet)"
    prompt = (
        f"Write {task}, from {config.MY_NAME} to his girlfriend ({config.MY_NAME} is her pet name for him). {sign} Tone: {tone}.\n"
        f"Mix simple English with natural Kolkata-style Banglish (Bengali in "
        f"English letters). You may call her {nickname}, lokkhi or shona, at most "
        f"one or two of these. Sound like a real text message: no formal words, "
        f"no quotes, no drama, at most 2 emojis. Maximum {max_chars} characters. "
        f"Do not mention health conditions or personal facts.\n"
        f"Use a different idea and wording from these:\n{avoid}\n"
        f"Reply with the message only."
    )
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{config.GEMINI_MODEL}:generateContent")
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            url,
            headers={"x-goog-api-key": config.GEMINI_API_KEY},
            json={"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                  "generationConfig": {"maxOutputTokens": 1024}},
        )
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


async def generate(db, chat_id, category, nickname=config.NICKNAME):
    previous = db.recent_messages(chat_id, category)
    mine = [t for t in my_lines(category) if t not in previous]
    if mine and random.random() < 0.35:
        return random.choice(mine)
    if config.GEMINI_API_KEY:
        for _ in range(2):
            try:
                text = clean(category,
                             await _ask_gemini(category, previous, nickname))
            except httpx.HTTPStatusError as e:
                log.warning("Gemini returned HTTP %s", e.response.status_code)
                break
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
                log.warning("Gemini failed: %s", type(e).__name__)
                break
            limit = BRIEFS[category][2] + 80
            if _body(text) and len(text) <= limit and not too_similar(text, previous):
                return text
            log.info("AI message rejected (%s), trying again", category)
    return fallback(category, previous)