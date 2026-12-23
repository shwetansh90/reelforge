"""Decides what to cut from a talking clip. Pure functions: words in, time ranges out.

A word is a dict {text, start, end} in seconds of the original recording. Nothing here touches
video, which makes the interesting decisions easy to test.
"""

import re
from difflib import SequenceMatcher

import numpy as np

FILLERS = {"um", "umm", "uh", "uhh", "uhm", "hmm", "erm"}
LONGEST_PAUSE = 0.40        # a gap longer than this is dead air
BREATH = 0.09               # leave a little air around words so cuts don't sound clipped
RESTART_PAUSE = 0.25        # people stop for a moment before starting a line again
RETAKE_WINDOW = 14.0        # someone redoing a line usually does it within seconds


def quiet_parts(sound, rate, shortest=0.2):
    """Find silence by comparing each 20 ms of sound with how loud this person usually is."""
    step = rate // 50
    blocks = sound[: len(sound) // step * step].reshape(-1, step)
    loud = 20 * np.log10(np.sqrt((blocks ** 2).mean(axis=1)) + 1e-6)
    speech, room = np.percentile(loud, 90), np.percentile(loud, 10)
    limit = min(max(speech - 32, room + 6), speech - 14)     # works in a studio and next to a fan
    parts, begin = [], None
    for i, q in enumerate([*(loud < limit), False]):
        if q and begin is None:
            begin = i
        elif not q and begin is not None:
            if (i - begin) / 50 >= shortest:
                parts.append((begin / 50, i / 50))
            begin = None
    return parts


def pieces(quiet, length, most=26.0):
    """Split a recording into pieces of at most `most` seconds, cutting in the middle of a pause."""
    out, at = [], 0.0
    while length - at > most:
        middles = [(a + b) / 2 for a, b in quiet if at + 5 < (a + b) / 2 <= at + most]
        end = middles[-1] if middles else at + most
        out.append((at, end))
        at = end
    return [*out, (at, length)]


def snap(words, quiet):
    """Speech recognition starts a word too early after a pause. Move word edges out of the silence."""
    out = []
    for w in words:
        start, end = w["start"], w["end"]
        for a, b in quiet:
            if a <= start < b < end:
                start = b
            elif start < a < end <= b + 0.02:
                end = a
            elif start < a and b < end:      # one word stretched across a pause: keep the longer side
                start, end = (start, a) if a - start >= end - b else (b, end)
        out.append({**w, "start": round(start, 3), "end": round(end, 3)})
    return out


def plain(text):
    return re.sub(r"[^\w']", "", text.lower())


def find_retakes(words):
    """Find false starts. If a line is begun again soon after, drop the first go.

    "So today I want to- so today I want to show you" keeps only the second.

    People also repeat themselves on purpose ("we tried ads, we tried email"), so a restart must
    open with the same three words, repeat most of the attempt, and follow a pause. An exact
    repeat needs no pause. Returns indexes of the words to drop.
    """
    text, drop, i = [plain(w["text"]) for w in words], set(), 0
    while i < len(words):
        jump = None
        for j in range(i + 3, len(words)):
            if words[j]["start"] - words[i]["start"] > RETAKE_WINDOW:
                break
            if text[i:i + 3] != text[j:j + 3]:
                continue
            alike = SequenceMatcher(None, text[i:j], text[j:j + (j - i)]).ratio()
            paused = words[j]["start"] - words[j - 1]["end"] >= RESTART_PAUSE
            if alike >= 0.95 or (alike >= 0.7 and paused):
                jump = j
        if jump:
            drop.update(range(i, jump))
            i = jump
        else:
            i += 1
    return drop


def find_fillers(words):
    return {i for i, w in enumerate(words) if plain(w["text"]) in FILLERS}


def keep_ranges(words, dropped, length):
    """Turn the words we keep into time ranges, closing any pause that is too long."""
    ranges = []
    for i, w in enumerate(words):
        if i in dropped:
            continue
        joined = ranges and i - 1 not in dropped and w["start"] - words[i - 1]["end"] <= LONGEST_PAUSE
        if joined:
            ranges[-1][1] = w["end"]
        else:
            ranges.append([w["start"], w["end"]])
    padded = []
    for k, (a, b) in enumerate(ranges):
        # Never let the padding reach into a word that was cut.
        before = max((w["end"] for w in words if w["end"] <= a + 1e-6), default=0)
        after = min((w["start"] for w in words if w["start"] >= b - 1e-6), default=length)
        a, b = max(a - BREATH, min(before, a)), min(b + BREATH, max(after, b), length)
        if padded and a <= padded[-1][1]:
            padded[-1][1] = b
        else:
            padded.append([max(0, a), b])
    return [(round(a, 3), round(b, 3)) for a, b in padded]


def move_words(words, dropped, ranges):
    """Give each kept word its new time in the shortened video."""
    moved, offset, k = [], 0.0, 0
    for i, w in enumerate(words):
        if i in dropped:
            continue
        while w["start"] >= ranges[k][1]:
            offset += ranges[k][1] - ranges[k][0]
            k += 1
        shift = offset - ranges[k][0]
        moved.append({"text": w["text"], "start": round(w["start"] + shift, 3), "end": round(min(w["end"], ranges[k][1]) + shift, 3)})
    return moved


def captions(words, most=3):
    """Group words into short captions. A new one starts after a pause or the end of a sentence."""
    groups = []
    for w in words:
        last = groups[-1] if groups else None
        if not last or len(last) >= most or w["start"] - last[-1]["end"] > 0.3 or re.search(r"[.?!,]$", last[-1]["text"]):
            groups.append([w])
        else:
            last.append(w)
    return [{"start": g[0]["start"], "end": g[-1]["end"], "words": g} for g in groups]
