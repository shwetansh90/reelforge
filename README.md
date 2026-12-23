# ReelForge

Two ways to make a vertical video, in one small editor that runs on your own computer.

**Cut a video by deleting words.** Drop in a clip of someone talking. Long pauses, ums and false starts are removed first. Then you read the transcript and cross out whatever you don't want, and the video follows.

**Turn a script into a reel.** Each line becomes an animated scene. The wording picks the picture: `Tea vs coffee` becomes a split screen, and `Votes: Tea 40, Coffee 60` becomes a bar chart. Voice, music and captions are added for you.

![A reel made from seven lines of text](docs/reel.png)

[Watch the 22-second reel](docs/demo.mp4), exported straight from the app.

I make talking videos for my creator studio. This takes over the repetitive part of editing them.

## Does the cutting work?

| Clip | Before | After | What happened |
|---|---|---|---|
| Computer voice with planted mistakes | 17.1 s | 8.6 s | The false start, the "um" and four long pauses went. I transcribed the result again and every other word was still there. |
| A real person talking in Hinglish | 50.9 s | 41.7 s | Only pauses were cut. It didn't mistake anything for a false start. |

Two clips aren't a benchmark. They did find the worst bug, which is described below.

## Run it

You need Python 3.12 and FFmpeg. Cutting clips needs a Mac with an Apple chip, because it uses MLX for speech recognition. The spoken voice also comes from macOS, so on other systems reels are silent apart from music.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py            # http://localhost:8020
pytest && npm test       # tests
```

The first clip you cut downloads the Whisper speech model, about 1.6 GB. Clips never leave your computer.

If you add a Meta Muse key to `.env`, you can also type just an idea and have the script written, or ask for changes in plain English. Without one, you write the script and simple requests still work ("faster", "make it blue", "remove scene 3").

## How it works

```
             ┌─ listen ── words with times ─ cut.py decides what goes ─ FFmpeg joins the rest ─┐
 a clip ─────┘                                                                                 │
                                                                                     one project (JSON)
 a script ─── scenes.py picks a picture per line ─ voice sets each scene's length ─ music ─────┤
 an idea ──── director.py asks the AI ─ critic checks ─ flagged scenes go back once or twice ──┘
                                                                                               │
                                       stage.js: draw(ctx, project, t) ── preview and export ──┘
```

**One function draws everything.** `draw(ctx, project, t)` paints the reel at time `t` and remembers nothing between calls. The preview calls it as you play. The exporter calls it for frame 0, 1, 2… and streams each picture to FFmpeg. That's why the file matches the preview. A 20-second reel exports in about 6 seconds on my Mac.

**The dot.** One dot travels through every reel. It ends a sentence, becomes a bullet, rides the tallest bar, and the next scene's colour grows out of it.

**The critic is ordinary code.** It measures things: an opening over ten words, three identical scenes in a row, a number on screen that nobody says. The AI rewrites only what's flagged, and a rewrite that isn't better is thrown away.

## Things I got wrong first

- **Whisper hides mistakes.** It tidies speech and leaves out ums and restarts, exactly what I wanted to cut. Starting it with a deliberately messy sentence makes it write what was really said.
- **It invented English from my Hinglish.** Then it repeated its own invention, and my code cut the "repeats". Now there is a language choice, and long audio is split at pauses so every piece gets the right prompt.
- **I cut people repeating themselves on purpose.** "We tried ads, we tried email" looked like a restart. Now a restart needs the same opening words and usually a pause.
- **Rendering froze my laptop** on an earlier video project. So ReelForge makes one video at a time.

## What's missing

- Landscape clips are cropped to the centre. It doesn't follow a face.
- Hinglish captions are readable, but the spelling wanders.
- The AI parts are tested with scripted stand-ins. I haven't measured the quality of real AI scripts.

## Built with

Python, FastAPI, FFmpeg, Whisper (MLX), NumPy for the music, and plain JavaScript with Canvas. I used Claude Code as a coding assistant.
