"""Start ReelForge:  python run.py   then open http://localhost:8020"""

import json
import os
import shutil
from pathlib import Path

import uvicorn

ROOT = Path(__file__).parent


def read_env():
    if (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text().splitlines():
            key, eq, value = line.strip().partition("=")
            if eq and value and not key.startswith("#"):
                os.environ.setdefault(key, value)


def tidy():
    """A job that was running when the server stopped will never finish, so say so."""
    for path in (ROOT / "data").glob("*/project.json"):
        p = json.loads(path.read_text())
        if p.get("status") == "working":
            path.write_text(json.dumps({**p, "status": "failed", "problem": "ReelForge was closed while working on this."}))


if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        raise SystemExit("ReelForge needs FFmpeg. On a Mac: brew install ffmpeg")
    read_env()
    tidy()
    uvicorn.run("reelforge.server:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8020)))
