import json

import numpy as np
import pytest

from reelforge import cut, director, scenes as sc


def say(*parts, start=0.0, gap=0.05, each=0.3):
    """Build words with times. A number in the list is a pause in seconds."""
    words, t = [], start
    for p in parts:
        if isinstance(p, (int, float)):
            t += p
            continue
        for w in p.split():
            words.append({"text": w, "start": round(t, 3), "end": round(t + each, 3)})
            t += each + gap
    return words


# ------------------------------------------------------------------ cutting
def test_false_start_is_dropped_and_the_good_take_kept():
    words = say("so today I want to", 0.8, "so today I want to show you something")
    assert cut.find_retakes(words) == {0, 1, 2, 3, 4}


@pytest.mark.parametrize("line", [
    "we tried ads and it failed then we tried email and it worked",
    "I want to go home and I want to go out",
])
def test_deliberate_repetition_is_left_alone(line):
    assert cut.find_retakes(say(line)) == set()


def test_ums_go_but_real_words_stay():
    words = say("um this is, uh, human")
    assert [words[i]["text"] for i in sorted(cut.find_fillers(words))] == ["um", "uh,"]


def test_word_edges_move_out_of_silence():
    rate, rng = 16000, np.random.default_rng(0)
    talk = lambda s: np.sin(np.arange(int(s * rate)) * 0.12) * 0.3
    sound = np.concatenate([talk(1), np.zeros(rate), talk(1)]) + rng.normal(0, 0.002, 3 * rate)
    quiet = cut.quiet_parts(sound, rate)
    assert len(quiet) == 1 and abs(quiet[0][0] - 1) < 0.05 and abs(quiet[0][1] - 2) < 0.05
    first, second = cut.snap([{"text": "a", "start": 0.2, "end": 1.6}, {"text": "b", "start": 1.6, "end": 2.8}], quiet)
    assert first["end"] <= 1.02 and second["start"] >= 1.98


def test_long_recordings_are_split_inside_pauses():
    parts = cut.pieces([(10, 11), (20, 21), (39, 40)], 60)
    assert parts == [(0, 20.5), (20.5, 39.5), (39.5, 60)]
    assert all(b - a <= 26 for a, b in cut.pieces([], 100))


def test_long_pause_is_closed_and_short_one_is_not():
    words = say("one two", 2.0, "three")
    ranges = cut.keep_ranges(words, set(), 10)
    assert len(ranges) == 2
    assert sum(b - a for a, b in ranges) < 1.5


def test_padding_never_brings_back_a_word_that_was_cut():
    words = say("keep drop keep", gap=0.0)
    for a, b in cut.keep_ranges(words, {1}, 10):
        assert b <= words[1]["start"] or a >= words[1]["end"]


def test_words_land_inside_the_new_video_in_order():
    words = say("a b", 1.5, "c d um e", 2, "f")
    drop = cut.find_fillers(words)
    ranges = cut.keep_ranges(words, drop, 20)
    moved, total = cut.move_words(words, drop, ranges), sum(b - a for a, b in ranges)
    assert [w["text"] for w in moved] == ["a", "b", "c", "d", "e", "f"]
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(moved, moved[1:]))
    assert 0 <= moved[0]["start"] and moved[-1]["end"] <= total + 1e-6


# ------------------------------------------------------------------ script to scenes
@pytest.mark.parametrize("line, kind", [
    ("Revenue grew 40% in a year", "number"), ("Tea vs coffee", "versus"), ("Bring: water, shoes, a friend", "list"),
    ("Votes: Tea 40, Coffee 60", "bars"), ('"Make it work" - Kent Beck', "quote"), ("I have 2 dogs", "title"), ("Nobody reads the manual", "title"),
])
def test_wording_picks_the_picture(line, kind):
    assert sc.from_line(line)["kind"] == kind


def test_indian_numbers_are_read_correctly():
    s = sc.from_line("We made ₹12,50,000 last year")
    assert (s["prefix"], s["value"]) == ("₹", 1250000)


def test_bad_scenes_are_refused():
    for bad in ({"kind": "explosion"}, {"kind": "list", "heading": "x", "items": ["one"]}, {"kind": "number", "value": "lots"}):
        with pytest.raises((ValueError, TypeError)):
            sc.clean(bad)


# ------------------------------------------------------------------ critic and director
LONG = "This opening line is far too long for anybody to keep watching it to the end"


def test_critic_catches_a_number_nobody_said():
    s = sc.clean({"kind": "number", "say": "Sales went up a lot", "value": 90, "label": "growth"})
    assert any("isn't the one being said" in n["why"] for n in sc.criticise([s]))


def reply(*scenes, **more):
    return "Sure! " + json.dumps({"scenes": list(scenes), **more})


def title(text):
    return {"kind": "title", "say": text, "text": text}


def test_director_rewrites_what_the_critic_flags():
    answers = iter([reply(title(LONG)), reply(title("Watch this"))])
    scenes, log = director.write("idea", ask=lambda *_: next(answers))
    assert scenes[0]["say"] == "Watch this" and log


def test_a_rewrite_that_is_not_better_is_thrown_away():
    answers = iter([reply(title(LONG)), reply(title(LONG + " really"))])
    scenes, log = director.write("idea", ask=lambda *_: next(answers))
    assert scenes[0]["say"] == LONG and log == []


def test_broken_ai_scenes_are_dropped_not_guessed():
    scenes, _ = director.read_scenes(reply({"kind": "number", "value": "???"}, title("Fine")))
    assert [s["text"] for s in scenes] == ["Fine"]
    with pytest.raises(director.DirectorError):
        director.read_scenes("I'd rather not")


def test_simple_chat_needs_no_ai():
    p = {"scenes": sc.from_script("One\nTwo\nThree"), "palette": "marigold", "pace": 1.0}
    assert director.change(p, "make it blue")[1] == "monsoon"
    assert director.change(p, "faster")[2] > 1
    assert len(director.change(p, "remove scene 2")[0]) == 2
