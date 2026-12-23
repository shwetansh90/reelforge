"""The AI director: idea in, storyboard out.

It drafts, then the critic (plain code, see scenes.py) lists what is measurably wrong, and only
the flagged scenes go back for a rewrite. A rewrite is kept only if it has fewer problems.
"""

import json
import os
import re
import urllib.error
import urllib.request

from .scenes import KINDS, PALETTES, clean, criticise

API_URL = "https://api.meta.ai/v1/chat/completions"
ROUNDS = 2

SHAPES = """Scene kinds and their fields:
title {text}  number {value, prefix, suffix, label}  bars {heading, items:[{label, value}]}
list {heading, items:[text]}  versus {left, right}  quote {text, by}  end {text, handle}
Every scene also has "say": the words spoken over it, 20 words at most.
In title text, wrap the one word that matters in *asterisks*."""

WRITE = f"""You write short vertical videos. Return only a JSON object: {{"scenes": [...]}} with 5 to 8 scenes.
{SHAPES}
Open with a line of ten words or fewer that makes a stranger curious. One idea per scene. Vary the
kinds. Finish with an "end" scene. Plain spoken English, no hype. Do not invent statistics or
quotes: use a number only if the request contains it or it is common knowledge."""

CHANGE = f"""You edit a storyboard. You get the current scenes and one request.
Return only JSON: {{"scenes": [...], "palette": "..."}} with every scene, changed or not.
Palettes: {", ".join(PALETTES)}. Change only what was asked.
{SHAPES}"""


class DirectorError(Exception):
    """Something worth telling the person using the page."""


def has_key():
    return bool(os.environ.get("MODEL_API_KEY"))


def ask_muse(system, user):
    body = {"model": os.environ.get("MUSE_MODEL", "muse-spark-1.3"), "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": user}]}
    request = urllib.request.Request(API_URL, json.dumps(body).encode(), {
        "Authorization": f"Bearer {os.environ['MODEL_API_KEY']}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return json.load(response)["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as error:
        raise DirectorError(f"The AI service answered with error {error.code}.") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise DirectorError("Could not reach the AI service.") from error


def read_scenes(reply):
    """Pull scenes out of a model reply. Broken scenes are dropped, never repaired by guessing."""
    match = re.search(r"\{.*\}", reply or "", re.S)
    try:
        data = json.loads(match[0])
        raw = data["scenes"]
    except (TypeError, ValueError, KeyError) as error:
        raise DirectorError("The AI's answer wasn't a storyboard. Try again.") from error
    scenes = []
    for s in raw:
        try:
            scenes.append(clean(s))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    if not scenes:
        raise DirectorError("The AI's answer had no usable scenes. Try again.")
    return scenes, data.get("palette")


def write(idea, ask=ask_muse):
    """Draft, criticise, rewrite. Returns the scenes and a log of what changed."""
    scenes, _ = read_scenes(ask(WRITE, idea))
    notes, log = criticise(scenes), []
    for _ in range(ROUNDS):
        if not notes:
            break
        problems = "\n".join(f"Scene {n['scene'] + 1}: {n['why']}" for n in notes)
        request = f"Scenes:\n{json.dumps(scenes)}\n\nFix only these problems and return every scene:\n{problems}"
        try:
            again, _ = read_scenes(ask(CHANGE, request))
        except DirectorError:
            break
        remaining = criticise(again)
        if len(remaining) >= len(notes):
            break
        log += [n["why"] for n in notes]
        scenes, notes = again, remaining
    return scenes, log


COLOURS = {"yellow": "marigold", "orange": "marigold", "blue": "monsoon", "green": "monsoon", "teal": "monsoon", "red": "brick", "white": "chalk", "plain": "chalk"}


def change(project, request, ask=None):
    """Edit by chatting. Simple requests are handled here; the rest go to the AI if there is a key."""
    text, scenes = request.lower(), [dict(s) for s in project["scenes"]]
    for word, palette in [*COLOURS.items(), *((p, p) for p in PALETTES)]:
        if re.search(rf"\b{word}\b", text) and len(text.split()) <= 7:
            return scenes, palette, project["pace"], f"Changed the colours to {palette}."
    if re.search(r"\b(faster|quicker|snappier)\b", text) and "scene" not in text:
        return scenes, project["palette"], min(1.5, round(project["pace"] + 0.12, 2)), "Sped it up."
    if re.search(r"\b(slower|calmer)\b", text) and "scene" not in text:
        return scenes, project["palette"], max(0.8, round(project["pace"] - 0.12, 2)), "Slowed it down."
    gone = re.match(r"(?:remove|delete|drop) scene (\d+)\W*$", text)
    if gone and 1 <= int(gone[1]) <= len(scenes) and len(scenes) > 1:
        scenes.pop(int(gone[1]) - 1)
        return scenes, project["palette"], project["pace"], f"Removed scene {gone[1]}."
    if ask is None:
        if not has_key():
            raise DirectorError('Without an AI key I understand things like "faster", "make it blue" and "remove scene 3". You can also edit any scene by hand.')
        ask = ask_muse
    scenes, palette = read_scenes(ask(CHANGE, f"Scenes:\n{json.dumps(scenes)}\n\nRequest: {request}"))
    return scenes, palette if palette in PALETTES else project["palette"], project["pace"], "Done."
