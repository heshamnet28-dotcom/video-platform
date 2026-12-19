# -*- coding: utf-8 -*-
"""Free Arabic video platform: idea -> script -> images -> Egyptian voice -> MP4."""
import json, os, queue, shutil, threading, time, traceback, uuid

from flask import Flask, jsonify, render_template, request, send_file, abort

import engine
import script_gen

OUT_ROOT = os.environ.get("OUT_DIR", "/tmp/rtal-videos")
os.makedirs(OUT_ROOT, exist_ok=True)

VOICES = {"eg": "ar-EG-ShakirNeural", "fusha": "ar-SA-HamedNeural"}
JOBS = {}
LOCK = threading.Lock()
QUEUE = queue.Queue()

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024


def _save(jid):
    """Persist job state so a restart resumes instead of losing the run."""
    with LOCK:
        job = dict(JOBS.get(jid) or {})
    if not job:
        return
    d = os.path.join(OUT_ROOT, jid)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, "job.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(d, "job.json"))


def _set(jid, **kw):
    with LOCK:
        JOBS.setdefault(jid, {}).update(kw)
    _save(jid)


def _resume():
    """On boot, re-queue jobs that were mid-flight (images/audio already done are reused)."""
    for name in os.listdir(OUT_ROOT):
        p = os.path.join(OUT_ROOT, name, "job.json")
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                job = json.load(f)
        except Exception:
            continue
        with LOCK:
            JOBS[name] = job
        if job.get("status") in ("queued", "running") and not os.path.exists(
                os.path.join(OUT_ROOT, name, "final.mp4")):
            QUEUE.put(name)


def _worker():
    while True:
        jid = QUEUE.get()
        try:
            with LOCK:
                job = dict(JOBS.get(jid) or {})
            if not job:
                continue
            _set(jid, status="running", message="بنكتب السكربت", progress=3,
                 started=job.get("started") or time.time())
            sb = job.get("storyboard")
            if not sb:
                sb = script_gen.generate(job["idea"], job["scenes"], job["seconds"])
                _set(jid, title=sb["title"], storyboard=sb,
                     message="السكربت جاهز، بنولّد الصور")

            workdir = os.path.join(OUT_ROOT, jid)
            os.makedirs(workdir, exist_ok=True)
            storyboard = {
                "scenes": sb["scenes"],
                "target": job["seconds"],
                "voice": VOICES[job["voice"]],
                "size": (720, 1280),
                "fps": 25,
                "model": "flux",
            }

            def progress(p, m):
                _set(jid, progress=int(p), message=m)

            out = engine.build(storyboard, workdir, progress)
            final = os.path.join(workdir, "final.mp4")
            shutil.move(out, final)
            _set(jid, status="done", progress=100, message="الفيديو جاهز",
                 url="/videos/%s.mp4" % jid, finished=time.time())
        except Exception as e:
            traceback.print_exc()
            _set(jid, status="error", message="حصلت مشكلة: %s" % str(e)[:200], error=str(e)[:500])
        finally:
            QUEUE.task_done()


_resume()
threading.Thread(target=_worker, daemon=True).start()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/healthz")
def healthz():
    return "ok"


@app.route("/api/create", methods=["POST"])
def create():
    data = request.get_json(silent=True) or {}
    idea = (data.get("idea") or "").strip()
    if len(idea) < 3:
        return jsonify({"error": "اكتب الفكرة الأول"}), 400
    if len(idea) > 400:
        idea = idea[:400]
    try:
        scenes = int(data.get("scenes", 5))
    except Exception:
        scenes = 5
    scenes = max(3, min(6, scenes))
    try:
        seconds = int(data.get("seconds", 38))
    except Exception:
        seconds = 38
    seconds = max(20, min(45, seconds))
    voice = data.get("voice") if data.get("voice") in VOICES else "eg"

    jid = uuid.uuid4().hex[:12]
    _set(jid, id=jid, status="queued", progress=0, message="في الطابور",
         idea=idea, scenes=scenes, seconds=seconds, voice=voice, created=time.time())
    QUEUE.put(jid)
    return jsonify({"id": jid})


@app.route("/api/job/<jid>")
def job(jid):
    with LOCK:
        j = dict(JOBS.get(jid) or {})
    if not j:
        return jsonify({"error": "not found"}), 404
    j.pop("idea", None)
    return jsonify(j)


@app.route("/videos/<jid>.mp4")
def video(jid):
    path = os.path.join(OUT_ROOT, jid, "final.mp4")
    if not os.path.exists(path):
        abort(404)
    return send_file(path, mimetype="video/mp4", as_attachment=False,
                     download_name="video-%s.mp4" % jid)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 7860)), threaded=True)
