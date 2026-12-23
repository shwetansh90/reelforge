"""The web server. Projects are folders on disk: project.json plus its media files."""

import asyncio
import json
import re
import shutil
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import cut, director, media, scenes as sc

ROOT = Path(__file__).resolve().parent.parent
DATA, WEB = ROOT / "data", ROOT / "web"
BIGGEST_UPLOAD = 2 * 1024**3
app = FastAPI(title="ReelForge")


# ------------------------------------------------------------------ projects on disk
def folder_of(pid):
    if not re.fullmatch(r"[0-9a-f]{12}", pid) or not (DATA / pid).is_dir():
        raise HTTPException(404, "No such project")
    return DATA / pid


def load(pid):
    return json.loads((folder_of(pid) / "project.json").read_text())


def save(p):
    p["version"] = p.get("version", 0) + 1      # lets the browser know its media is stale
    path = DATA / p["id"] / "project.json"
    path.with_suffix(".tmp").write_text(json.dumps(p))
    path.with_suffix(".tmp").replace(path)       # never leaves a half-written file behind
    return p


def new(mode, **extra):
    pid = uuid.uuid4().hex[:12]
    (DATA / pid).mkdir(parents=True)
    return {"id": pid, "mode": mode, "palette": "marigold", "pace": 1.0, "music": True, "scenes": [], "captions": [], **extra}


def in_background(p, work):
    """Run slow work in a thread. The browser polls the project until its status changes."""
    def job():
        with media.BUSY:
            try:
                work(p)
                p["status"] = "ready"
            except Exception as error:
                known = isinstance(error, (media.MediaError, director.DirectorError))
                p.update(status="failed", problem=str(error) if known else f"Unexpected problem: {error}")
            save(p)
    p["status"] = "working"
    save(p)
    threading.Thread(target=job, daemon=True).start()
    return p


# ------------------------------------------------------------------ animate mode
def build_reel(p):
    timed, total = media.soundtrack(p["scenes"], DATA / p["id"], p["pace"], p["music"])
    p.update(scenes=timed, duration=total, notes=sc.criticise(timed),
             captions=[c for s in timed for c in cut.captions(media.spoken_words(s))])


class Idea(BaseModel):
    text: str = Field(min_length=3, max_length=4000)
    use_ai: bool = False


@app.post("/api/animate")
def animate(idea: Idea):
    log = []
    try:
        if idea.use_ai:
            if not director.has_key():
                raise director.DirectorError("Add an AI key to .env first, or write the script yourself.")
            scenes, log = director.write(idea.text)
        else:
            scenes = sc.from_script(idea.text)
    except director.DirectorError as error:
        raise HTTPException(400, str(error))
    return in_background(new("animate", scenes=scenes, title=idea.text.splitlines()[0][:60], fixed=log), build_reel)


class Scenes(BaseModel):
    scenes: list[dict]
    palette: str
    pace: float = Field(ge=0.8, le=1.5)
    music: bool = True


@app.put("/api/projects/{pid}/scenes")
def set_scenes(pid: str, body: Scenes):
    p = load(pid)
    if p["mode"] != "animate" or body.palette not in sc.PALETTES or not 1 <= len(body.scenes) <= 20:
        raise HTTPException(400, "Those scenes can't be saved")
    try:
        p["scenes"] = [sc.clean(s) for s in body.scenes]
    except (ValueError, TypeError, KeyError) as error:
        raise HTTPException(400, str(error))
    p.update(palette=body.palette, pace=body.pace, music=body.music)
    return in_background(p, build_reel)


class Request(BaseModel):
    text: str = Field(min_length=2, max_length=500)


@app.post("/api/projects/{pid}/chat")
def chat(pid: str, body: Request):
    p = load(pid)
    if p["mode"] != "animate":
        raise HTTPException(400, "Chat works on animated reels")
    try:
        p["scenes"], p["palette"], p["pace"], said = director.change(p, body.text)
    except director.DirectorError as error:
        raise HTTPException(400, str(error))
    return {**in_background(p, build_reel), "said": said}


# ------------------------------------------------------------------ edit mode
def cut_video(p):
    folder = DATA / p["id"]
    dropped = set(p["dropped"])
    ranges = cut.keep_ranges(p["words"], dropped, p["original"])
    if not ranges:
        raise media.MediaError("Everything was cut. Keep at least one word.")
    media.render_cut(folder / p["source"], ranges, folder / "cut.mp4")
    kept = cut.move_words(p["words"], dropped, ranges)
    p.update(duration=round(sum(b - a for a, b in ranges), 3), cuts=len(ranges), captions=cut.captions(kept))


def first_edit(p):
    folder = DATA / p["id"]
    p["original"], streams = media.length(folder / p["source"])
    if not {"video", "audio"} <= streams:
        raise media.MediaError("I need a video with sound.")
    if p["original"] > 600:
        raise media.MediaError("Clips can be up to ten minutes.")
    p["words"] = media.listen(folder / p["source"], folder, p["language"])
    if not p["words"]:
        raise media.MediaError("I couldn't hear any speech in that clip.")
    p["fillers"], p["retakes"] = sorted(cut.find_fillers(p["words"])), sorted(cut.find_retakes(p["words"]))
    p["dropped"] = sorted({*p["fillers"], *p["retakes"]})
    cut_video(p)


@app.post("/api/edit")
async def edit(file: UploadFile, language: str = Form("english")):
    if language not in media.WORD_FOR_WORD:
        raise HTTPException(400, "Choose English or Hinglish")
    p = new("edit", language=language, title=(file.filename or "clip")[:60], source="source" + re.sub(r"[^.\w]", "", Path(file.filename or "").suffix)[:6])
    size = 0
    with open(DATA / p["id"] / p["source"], "wb") as out:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > BIGGEST_UPLOAD:
                shutil.rmtree(DATA / p["id"])
                raise HTTPException(413, "That file is over 2 GB")
            out.write(chunk)
    return in_background(p, first_edit)


class Cuts(BaseModel):
    dropped: list[int]
    palette: str


@app.put("/api/projects/{pid}/cuts")
def set_cuts(pid: str, body: Cuts):
    p = load(pid)
    if p["mode"] != "edit" or body.palette not in sc.PALETTES or p.get("status") == "working":
        raise HTTPException(400, "That can't be changed right now")
    p["palette"] = body.palette
    new_drops = sorted({i for i in body.dropped if 0 <= i < len(p["words"])})
    if new_drops == p["dropped"]:
        return save(p)
    p["dropped"] = new_drops
    return in_background(p, cut_video)


# ------------------------------------------------------------------ export and files
@app.websocket("/api/projects/{pid}/export")
async def export(ws: WebSocket, pid: str):
    """The browser draws each frame and sends it here. We answer each one, so neither side runs ahead."""
    # Browsers don't apply same-origin rules to WebSockets, so check where the page came from.
    if ws.headers.get("origin", "").split("//")[-1] != ws.headers.get("host"):
        return await ws.close(1008)
    await ws.accept()
    if not media.BUSY.acquire(blocking=False):
        await ws.send_json({"error": "Another video is being made. Wait for it to finish."})
        return await ws.close()
    job = None
    try:
        p, folder = load(pid), folder_of(pid)
        job = media.Export(p, folder)
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect
            if message.get("bytes") is not None:
                await asyncio.to_thread(job.add, message["bytes"])
                await ws.send_json({"ok": True})
            else:
                await asyncio.to_thread(job.finish)
                job = None
                await ws.send_json({"file": f"/api/projects/{pid}/file/reel.mp4"})
                break
    except media.MediaError as error:
        await ws.send_json({"error": str(error)})
    except WebSocketDisconnect:
        pass
    finally:
        if job:
            await asyncio.to_thread(job.cancel)
        media.BUSY.release()


@app.get("/api/projects")
def projects():
    found = []
    for path in DATA.glob("*/project.json"):
        p = json.loads(path.read_text())
        found.append({k: p.get(k) for k in ("id", "title", "mode", "status", "duration", "palette")} | {"at": path.stat().st_mtime})
    return {"projects": sorted(found, key=lambda p: -p["at"])[:12], "ai": director.has_key()}


@app.get("/api/projects/{pid}")
def project(pid: str):
    return load(pid)


@app.get("/api/projects/{pid}/file/{name}")
def file(pid: str, name: str):
    path = folder_of(pid) / name
    if name not in ("cut.mp4", "sound.m4a", "reel.mp4") or not path.exists():
        raise HTTPException(404, "No such file")
    return FileResponse(path)


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB), name="web")
