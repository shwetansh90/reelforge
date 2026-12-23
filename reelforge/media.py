"""Everything that touches sound and video files. FFmpeg does the heavy lifting.

One job runs at a time (`BUSY`), each with a few threads. Rendering several videos at once can
use enough memory to freeze a laptop, which I learned the hard way.
"""

import json
import os
import re
import shutil
import subprocess
import threading
import wave

import numpy as np

from .cut import pieces, quiet_parts, snap

W, H, FPS, RATE = 1080, 1920, 30, 48000
BUSY = threading.Lock()


# Whisper tidies speech by default and quietly drops ums and restarts, the very things we want to
# cut. Starting it off with messy speech makes it write down what was really said. The Hinglish
# one also stops it translating Hindi into invented English.
WORD_FOR_WORD = {
    "english": "Um, so, uh, I was going to- I was going to say, hmm, like, um, this is, uh, word for word.",
    "hinglish": "Haan toh, um, main bol raha tha- main bol raha tha ki, uh, matlab, yaar, business bhi karna hai, hmm, samajh rahe ho?",
}


class MediaError(Exception):
    """Something worth telling the person using the page."""


def ffmpeg(*args):
    done = subprocess.run(["ffmpeg", "-y", "-v", "error", "-threads", "4", *map(str, args)], capture_output=True, text=True)
    if done.returncode:
        raise MediaError("FFmpeg failed: " + (done.stderr.strip().splitlines() or ["no details"])[-1])


def length(path):
    done = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)], capture_output=True, text=True)
    info = json.loads(done.stdout or "{}")
    if "format" not in info or "duration" not in info["format"]:
        raise MediaError("That file doesn't look like a video or sound I can read.")
    return float(info["format"]["duration"]), {s["codec_type"] for s in info["streams"]}


# ------------------------------------------------------------------ edit mode
def listen(path, folder, language):
    """Speech to text with a time for every word. Runs on this machine; nothing is uploaded.

    The prompt only affects the first 30 seconds Whisper hears, so we split at pauses and
    prompt every piece.
    """
    try:
        import mlx_whisper
    except ImportError as error:
        raise MediaError("Editing needs mlx-whisper, which runs on Macs with Apple chips.") from error
    wav = folder / "listen.wav"
    ffmpeg("-i", path, "-vn", "-ac", 1, "-ar", 16000, wav)
    sound, words = read_wav(wav), []
    wav.unlink()
    quiet = quiet_parts(sound, 16000)
    for a, b in pieces(quiet, len(sound) / 16000):
        result = mlx_whisper.transcribe(sound[int(a * 16000):int(b * 16000)], path_or_hf_repo="mlx-community/whisper-large-v3-turbo",
                                        word_timestamps=True, language="en", initial_prompt=WORD_FOR_WORD[language], condition_on_previous_text=False)
        for segment in result["segments"]:
            for w in segment.get("words", []):
                if re.search(r"\w", w["word"]):
                    words.append({"text": w["word"].strip(), "start": round(a + float(w["start"]), 3), "end": round(min(b, a + float(w["end"])), 3)})
    return snap(words, quiet)


def render_cut(source, ranges, out):
    """Join the ranges we keep. Every second piece is zoomed in slightly, which hides the jump."""
    pick = "+".join(f"between(t,{a},{b})" for a, b in ranges)
    zoomed, at = [], 0.0
    for i, (a, b) in enumerate(ranges):
        if i % 2:
            zoomed.append(f"between(t,{at:.3f},{at + b - a - 0.001:.3f})")
        at += b - a
    fit = lambda z: f"scale={int(W * z) // 2 * 2}:{int(H * z) // 2 * 2}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    graph = (f"[0:v]fps={FPS},select='{pick}',setpts=N/{FPS}/TB,split[a][b];[a]{fit(1)}[wide];[b]{fit(1.12)}[close];"
             f"[wide][close]overlay=enable='{'+'.join(zoomed) or '0'}',format=yuv420p[v];"
             f"[0:a]aresample={RATE},aselect='{pick}',asetpts=N/SR/TB,loudnorm=I=-16:TP=-1.5,aresample={RATE}[s]")
    ffmpeg("-i", source, "-filter_complex", graph, "-map", "[v]", "-map", "[s]", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", 17, "-g", 15, "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out)


# ------------------------------------------------------------------ animate mode
def read_wav(path):
    with wave.open(str(path)) as f:
        return np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768


def voice():
    """Prefer an Indian English voice, then any clear one that is installed."""
    chosen = os.environ.get("REEL_VOICE")
    if chosen:
        return chosen
    installed = subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout
    return next((v for v in ("Tara", "Samantha", "Daniel") if re.search(rf"^{v}\b", installed, re.M)), "")


def speak(text, folder, name, pace):
    """Text to speech with the voice built into macOS. Silent elsewhere, timed by reading speed."""
    if not text:
        return np.zeros(int(1.4 * RATE), np.float32)
    if not shutil.which("say"):
        return np.zeros(int(len(text.split()) / 2.6 / pace * RATE), np.float32)
    raw, wav = folder / f"{name}.aiff", folder / f"{name}.wav"
    subprocess.run(["say", *(["-v", voice()] if voice() else []), "-r", str(int(182 * pace)), "-o", str(raw), text], check=True)
    ffmpeg("-i", raw, "-af", "silenceremove=start_periods=1:start_threshold=-50dB", "-ac", 1, "-ar", RATE, wav)
    sound = read_wav(wav)
    raw.unlink()
    wav.unlink()
    return sound


def music(seconds, starts, seed=4):
    """A small backing track: warm chords, a soft beat, and a whoosh as each scene arrives."""
    n, rng = int(seconds * RATE), np.random.default_rng(seed)
    t, out, beat = np.arange(n) / RATE, np.zeros(n, np.float32), 60 / 104
    chords = [(220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (261.6, 329.6, 392.0), (196.0, 246.9, 293.7)]
    bar = beat * 4
    for k in range(int(seconds / bar) + 1):
        a, b = int(k * bar * RATE), min(n, int((k + 1) * bar * RATE))
        if a >= n:
            break
        x = t[a:b] - k * bar
        shape = np.minimum(1, x / 0.25) * np.minimum(1, (bar - x) / 0.25)
        out[a:b] += sum(np.sin(2 * np.pi * f * x) + 0.3 * np.sin(4 * np.pi * f * x) for f in chords[k % 4]) * shape * 0.06
    kick_t = np.arange(int(0.22 * RATE)) / RATE
    kick = np.sin(2 * np.pi * (48 * kick_t + 5 * (1 - np.exp(-kick_t * 28)))) * np.exp(-kick_t * 18) * 0.5
    hat = rng.normal(size=int(0.04 * RATE)) * np.exp(-np.arange(int(0.04 * RATE)) / RATE * 110) * 0.05
    for k in range(int(seconds / beat) + 1):
        for sound, at in ((kick, k * beat), (hat, (k + 0.5) * beat)):
            a = int(at * RATE)
            if (sound is hat or k % 2 == 0) and a < n:
                out[a:a + len(sound)] += sound[: n - a]
    m = int(0.35 * RATE)
    noise = np.convolve(rng.normal(size=m), np.ones(24) / 24, "same")
    whoosh = noise * np.sin(np.linspace(0, np.pi, m)) ** 2 * 0.55
    for s in starts[1:]:
        a = max(0, int((s - 0.2) * RATE))
        out[a:a + m] += whoosh[: max(0, n - a)]
    fade = np.minimum(1, (seconds - t) / 0.8)
    return out * fade


def soundtrack(scenes, folder, pace, with_music=True):
    """Speak every scene, set its length from the voice, and mix. Returns scenes with timing."""
    voices = [speak(s["say"], folder, f"line{i}", pace) for i, s in enumerate(scenes)]
    timed, at = [], 0.0
    for s, v in zip(scenes, voices):
        spoken = len(v) / RATE
        hold = 1.3 if s["kind"] == "end" else 0.35
        long = max(1.5 / pace, spoken + hold / pace)
        timed.append({**s, "start": round(at, 3), "length": round(long, 3), "spoken": round(spoken, 3)})
        at += long
    voice = np.zeros(int(at * RATE) + 1, np.float32)
    for s, v in zip(timed, voices):
        a = int((s["start"] + 0.12) * RATE)
        voice[a:a + len(v)] += v[: len(voice) - a]
    loud = lambda x: float(np.sqrt(np.mean(x[np.abs(x) > 0.01] ** 2))) if np.any(np.abs(x) > 0.01) else 0
    mix = voice * (0.13 / loud(voice)) if loud(voice) else voice
    if with_music:
        track = music(len(voice) / RATE, [s["start"] for s in timed])[: len(voice)]
        # The voice always wins: music sits about 18 dB below it.
        mix = mix + track * ((0.13 / 8 if loud(voice) else 0.1) / loud(track))
    mix = np.tanh(mix * 1.1) / np.tanh(1.1)
    wav = folder / "mix.wav"
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(RATE)
        f.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
    ffmpeg("-i", wav, "-af", f"loudnorm=I=-16:TP=-1.5,aresample={RATE}", "-c:a", "aac", "-b:a", "192k", folder / "sound.m4a")
    wav.unlink()
    return timed, round(at, 3)


def spoken_words(scene):
    """Rough word times for generated speech: longer words take longer to say."""
    words = scene["say"].split()
    weight = [len(w) + 2 + 3 * (w[-1] in ".,?!:") for w in words]
    at, out = scene["start"] + 0.12, []
    for w, k in zip(words, weight):
        took = scene["spoken"] * k / sum(weight)
        out.append({"text": w, "start": round(at, 3), "end": round(at + took, 3)})
        at += took
    return out


# ------------------------------------------------------------------ export
class Export:
    """Takes finished frames from the browser one by one and pipes them into FFmpeg."""

    def __init__(self, project, folder):
        self.out = folder / "reel.mp4"
        base = folder / "cut.mp4"
        if project["mode"] == "edit":   # transparent frames laid over the cut video
            inputs = ["-i", base, "-f", "image2pipe", "-framerate", FPS, "-c:v", "png", "-i", "-"]
            maps = ["-filter_complex", "[0:v][1:v]overlay=eof_action=pass,format=yuv420p[v]", "-map", "[v]", "-map", "0:a"]
        else:
            inputs = ["-f", "image2pipe", "-framerate", FPS, "-c:v", "mjpeg", "-i", "-", "-i", folder / "sound.m4a"]
            maps = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-map", "0:v", "-map", "1:a"]
        self.process = subprocess.Popen(["ffmpeg", "-y", "-v", "error", *map(str, inputs), *maps, "-threads", "4", "-c:v", "libx264", "-preset", "veryfast",
                                         "-crf", "17", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                                         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(self.out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    def add(self, frame):
        try:
            self.process.stdin.write(frame)
        except BrokenPipeError as error:
            raise MediaError("FFmpeg stopped: " + self.process.stderr.read().decode()[-200:]) from error

    def finish(self):
        self.process.stdin.close()
        problem = self.process.stderr.read().decode()
        if self.process.wait():
            raise MediaError("FFmpeg failed: " + problem[-200:])
        return self.out

    def cancel(self):
        self.process.kill()
        self.process.wait()
        self.out.unlink(missing_ok=True)
