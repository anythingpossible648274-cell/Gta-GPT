import os
import re
import uuid
import threading
import subprocess
import zipfile
from pathlib import Path
from queue import Queue

import yt_dlp
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE = Path(__file__).parent
DATA = Path(os.getenv("DATA_DIR", str(BASE / "data")))
DOWNLOADS = DATA / "downloads"
OUTPUTS = DATA / "outputs"
DOWNLOADS.mkdir(parents=True, exist_ok=True)
OUTPUTS.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="GTA Highlight AI")
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

jobs = {}
work_queue = Queue()
YOUTUBE_RE = re.compile(r"^https?://(www\.)?(youtube\.com|youtu\.be)/", re.I)


class SubmitRequest(BaseModel):
    urls: list[str]
    cookies: str | None = None


def process_job(job_id: str, url: str, cookies: str | None = None):
    source = DOWNLOADS / f"{job_id}.mp4"
    try:
        jobs[job_id]["status"] = "Downloading video"
        cookie_file = None
        options = {
            "format": "best[height<=720][ext=mp4]/best[height<=720]/best",
            "outtmpl": str(source),
            "merge_output_format": "mp4",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": 30,
            "max_filesize": 800 * 1024 * 1024,
        }
        if cookies and cookies.strip():
            # Per-job temporary cookie file. Never store cookies in the project,
            # persistent app data, job records, or logs.
            cookie_file = DATA / f".{job_id}-cookies.txt"
            cookie_file.write_text(cookies.strip() + "\\n", encoding="utf-8")
            try:
                os.chmod(cookie_file, 0o600)
            except OSError:
                pass
            options["cookiefile"] = str(cookie_file)

        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            duration = float(info.get("duration") or 0)

        if not source.exists():
            # yt-dlp may append a container extension in some cases.
            matches = list(DOWNLOADS.glob(job_id + ".*"))
            if matches:
                source = matches[0]
        if not source.exists():
            raise RuntimeError("Could not find the downloaded video file.")
        if duration < 30:
            raise RuntimeError("This video is shorter than 30 seconds.")

        # Starter beta: three spaced sample windows, not AI-ranked highlights.
        starts = [
            max(0, min(duration - 30, duration * fraction))
            for fraction in (0.20, 0.50, 0.80)
        ]
        jobs[job_id]["status"] = "Rendering 3 clips"

        filter_graph = (
            "[0:v]scale=720:1280:force_original_aspect_ratio=increase,"
            "crop=720:1280,boxblur=22:10,colorbalance=bs=0.22:bm=0.10[bg];"
            "[0:v]scale=720:1280:force_original_aspect_ratio=decrease[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,"
            "format=yuv420p[v]"
        )
        clips = []
        for number, start in enumerate(starts, 1):
            output = OUTPUTS / f"{job_id}-clip-{number}.mp4"
            command = [
                "ffmpeg", "-y", "-ss", str(start), "-i", str(source),
                "-t", "30", "-filter_complex", filter_graph,
                "-map", "[v]", "-map", "0:a?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                "-c:a", "aac", "-b:a", "128k",
                "-movflags", "+faststart", str(output),
            ]
            subprocess.run(
                command, check=True, stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, timeout=240
            )
            clips.append({
                "name": output.name,
                "url": f"/files/{output.name}",
            })

        archive_path = OUTPUTS / f"{job_id}-all-clips.zip"
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for clip in clips:
                archive.write(OUTPUTS / clip["name"], arcname=clip["name"])
        jobs[job_id].update(
            status="Completed",
            clips=clips,
            zip_url=f"/files/{job_id}-all-clips.zip",
            note="Beta version: three evenly spaced moments, not AI-selected highlights.",
        )
    except Exception as error:
        jobs[job_id].update(status="Failed", error=str(error)[:500])
    finally:
        try:
            source.unlink(missing_ok=True)
        except Exception:
            pass
        try:
            if "cookie_file" in locals() and cookie_file:
                cookie_file.unlink(missing_ok=True)
        except Exception:
            pass
        work_queue.task_done()


def worker():
    while True:
        job_id, url, cookies = work_queue.get()
        process_job(job_id, url, cookies)


threading.Thread(target=worker, daemon=True).start()


@app.get("/")
def home():
    return FileResponse(BASE / "static" / "index.html")


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/api/jobs")
def create_jobs(request: SubmitRequest):
    if not request.urls:
        raise HTTPException(400, "Paste at least one YouTube link.")
    if len(request.urls) > 10:
        raise HTTPException(400, "Maximum 10 links per batch in this starter version.")
    cookies = request.cookies or ""
    if len(cookies.encode("utf-8")) > 150_000:
        raise HTTPException(400, "Cookie text is too large (maximum 150 KB).")
    if cookies.strip() and "Netscape HTTP Cookie File" not in cookies and not any(
        line.count("\\t") >= 6 for line in cookies.splitlines() if line.strip() and not line.startswith("#")
    ):
        raise HTTPException(400, "Cookie format does not look like a Netscape cookies.txt file.")

    created = []
    for url in request.urls:
        if not YOUTUBE_RE.match(url):
            raise HTTPException(400, f"Not a supported YouTube URL: {url}")
        job_id = uuid.uuid4().hex[:12]
        job = {"id": job_id, "url": url, "status": "Queued", "clips": []}
        jobs[job_id] = job
        work_queue.put((job_id, url, cookies))
        created.append(job)
    return {"jobs": created}


@app.get("/api/jobs")
def list_jobs():
    return list(jobs.values())


@app.get("/files/{filename}")
def download_clip(filename: str):
    is_clip = re.fullmatch(r"[a-f0-9]{12}-clip-[1-3]\.mp4", filename)
    is_zip = re.fullmatch(r"[a-f0-9]{12}-all-clips\.zip", filename)
    if not (is_clip or is_zip):
        raise HTTPException(404, "File not found.")
    path = OUTPUTS / filename
    if not path.exists():
        raise HTTPException(404, "File is not available (it may have expired after a restart).")
    media_type = "application/zip" if is_zip else "video/mp4"
    return FileResponse(path, media_type=media_type, filename=filename)
