"""Puts PROJECT.md and all the code into one file to share with an AI."""
import subprocess
from pathlib import Path

from dotenv import dotenv_values

files = subprocess.run(["git", "ls-files"], capture_output=True, text=True,
                       check=True).stdout.split()
files = ["PROJECT.md"] + [f for f in files if f not in ("PROJECT.md", ".env")]
text = "\n\n".join(f"===== FILE: {f} =====\n{Path(f).read_text(encoding='utf-8')}"
                   for f in files)
for name in ("BOT_TOKEN", "INVITE_CODE", "GEMINI_API_KEY"):
    secret = dotenv_values(".env").get(name)
    if secret and secret in text:
        raise SystemExit(f"STOPPED: {name} was found in the files")
Path("project_for_ai.txt").write_text(text, encoding="utf-8")
print("Created project_for_ai.txt with", len(files), "files and no secret keys")
