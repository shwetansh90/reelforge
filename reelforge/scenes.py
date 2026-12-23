"""The scenes a reel is made of, and the rules every scene must obey.

A reel is just data (JSON). The AI, the script parser and the editor all produce the same
shapes, and everything goes through `clean` before it is trusted.
"""

import re

KINDS = {
    "title": {"text": str},
    "number": {"value": float, "prefix": str, "suffix": str, "label": str},
    "bars": {"heading": str, "items": list},
    "list": {"heading": str, "items": list},
    "versus": {"left": str, "right": str},
    "quote": {"text": str, "by": str},
    "end": {"text": str, "handle": str},
}
PALETTES = ("marigold", "monsoon", "brick", "chalk")


def clean(scene):
    """Return a safe copy of a scene, or raise ValueError saying what is wrong with it."""
    kind = scene.get("kind")
    if kind not in KINDS:
        raise ValueError(f"Unknown scene kind: {kind}")
    out = {"kind": kind, "say": str(scene.get("say") or "").strip()[:400]}
    for name, kind_of in KINDS[kind].items():
        value = scene.get(name)
        if kind_of is str:
            out[name] = str(value or "").strip()[:160]
        elif kind_of is float:
            out[name] = float(value)
        elif kind == "bars":
            out[name] = [{"label": str(i["label"])[:24], "value": max(0.0, float(i["value"]))} for i in (value or [])][:5]
        else:
            out[name] = [str(i)[:60] for i in (value or [])][:5]
    if "items" in out and len(out["items"]) < 2:
        raise ValueError(f"A {kind} scene needs at least two items")
    return out


NUMBER = re.compile(r"(?P<pre>[₹$€£]|Rs\.?\s?)?(?P<n>\d[\d,]*(?:\.\d+)?)\s?(?P<suf>%|percent|x\b|crore|lakh|million|billion|seconds|minutes|hours|days|times|people|degrees|k\b|M\b)?", re.I)


def from_line(line, last=False):
    """Choose a scene for one line of script. The wording decides the picture."""
    say = line.strip()
    spoken = re.sub(r"\*", "", say)
    quote = re.match(r'^["“](.+)["”]\s*[-–—]\s*(.+)$', say)
    if quote:
        return clean({"kind": "quote", "say": f"{quote[2]} said: {quote[1]}", "text": quote[1], "by": quote[2]})
    heading, colon, rest = spoken.partition(":")
    if colon:
        pairs = re.findall(r"([^,:]+?)\s+(\d[\d.]*)\s*%?(?:,|$|\.$)", rest)
        items = [i.strip(" .") for i in re.split(r",| and ", rest) if i.strip(" .")]
        if len(pairs) >= 2:
            return clean({"kind": "bars", "say": spoken, "heading": heading, "items": [{"label": a.strip(), "value": b.rstrip(".")} for a, b in pairs]})
        if len(items) >= 2:
            return clean({"kind": "list", "say": spoken, "heading": heading, "items": items})
    sides = re.match(r"^(.+?)\s+(?:vs\.?|versus)\s+(.+?)[.?!]?$", spoken, re.I)
    if sides:
        return clean({"kind": "versus", "say": spoken, "left": sides[1], "right": sides[2]})
    n = NUMBER.search(spoken)
    if n and not last and (n["pre"] or n["suf"] or float(n["n"].replace(",", "")) >= 10):
        label = (spoken[:n.start()] + "…" + spoken[n.end():]).strip(" .,…")
        return clean({"kind": "number", "say": spoken, "value": n["n"].replace(",", ""), "prefix": (n["pre"] or "").strip(),
                      "suffix": {"percent": "%"}.get((n["suf"] or "").lower(), n["suf"] or ""), "label": label})
    if last:
        handle = re.search(r"@[\w.]+", spoken)
        return clean({"kind": "end", "say": spoken, "text": re.sub(r"\s*@[\w.]+", "", say), "handle": handle[0] if handle else ""})
    return clean({"kind": "title", "say": spoken, "text": say})


def from_script(script):
    lines = [l for l in script.splitlines() if l.strip()][:14]
    return [from_line(l, last=i == len(lines) - 1 and i > 0) for i, l in enumerate(lines)]


# ------------------------------------------------------------------ the critic
def numbers_in(text):
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def criticise(scenes):
    """Checks that can be measured, so the answer is the same every time. Returns a list of notes."""
    notes = []
    note = lambda i, why: notes.append({"scene": i, "why": why})
    for i, s in enumerate(scenes):
        words = len(s["say"].split())
        if i == 0 and words > 10:
            note(i, f"The opening is {words} words. People decide in the first second or two, so aim for ten or fewer.")
        if words > 20:
            note(i, f"{words} words is a long time on one picture. Split it.")
        if s["kind"] in ("title", "end", "quote") and len(s["text"].split()) > 14:
            note(i, "Too much to read. Keep it under 14 words on screen.")
        if i >= 2 and s["kind"] == scenes[i - 1]["kind"] == scenes[i - 2]["kind"]:
            note(i, f"Third {s['kind']} scene in a row. Change the picture.")
        shown = {s["value"]} if s["kind"] == "number" else {b["value"] for b in s["items"]} if s["kind"] == "bars" else set()
        if s["say"] and shown - numbers_in(s["say"]):
            note(i, "The number on screen isn't the one being said.")
    if len(scenes) > 1 and sum(len(s["say"].split()) for s in scenes) > 150:
        note(len(scenes) - 1, "This will run past a minute.")
    return notes
