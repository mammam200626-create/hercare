"""Ready-made messages. Nothing here uses AI."""
import random
import re
from pathlib import Path

import config

GREETING = "Good morning lokkhi \u2764\ufe0f"
WISH = "11:11 \u2728\ufe0f\nStay forever Mammam \U0001F9FF\u2764\ufe0f"
SIGN = f"\n- tomar {config.MY_NAME}"

LINES = {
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
}


def my_lines(category):
    """Lines written by hand in my_lines.txt, for example  morning: text"""
    path = Path(__file__).with_name("my_lines.txt")
    if not path.exists():
        return []
    found = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        kind, _, text = line.partition(":")
        if kind.strip().lower() == category and text.strip():
            found.append(text.strip())
    return found


def clean(category, text):
    """Morning messages always start with the greeting."""
    if category == "morning":
        rest = re.sub(r"^good morning,?\s+lokkhi[^\w]*", "", text, flags=re.I)
        text = f"{GREETING} {rest}".strip()
    return text


async def generate(db, chat_id, category):
    if category in ("wish_am", "wish_pm"):
        return WISH
    lines = my_lines(category) + LINES[category]
    options = list(dict.fromkeys(clean(category, t) for t in lines))
    previous = [p.removesuffix(SIGN)
                for p in db.recent_messages(chat_id, category)]
    recent = set(previous[:len(options) - 2])
    text = random.choice([o for o in options if o not in recent] or options)
    return text + (SIGN if random.random() < 0.4 else "")
