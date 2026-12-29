#!/usr/bin/env python3
"""
Simple desktop window for SuperBand e-badges (BG02, BJ-1, ...).

Lets people upload a picture, GIF or video (MP4 too, with sound) to their badge without
touching the command line. It reuses the BLE code in localupload.py; this file
adds the window, a live round preview, and drag/zoom positioning.

Run:  python gui.py      (Windows: py gui.py, or double-click it)
"""
import asyncio, glob, io, logging, os, queue, re, shutil, subprocess, tempfile, threading, wave
import tkinter as tk
from tkinter import ttk, filedialog, colorchooser, messagebox
from PIL import Image, ImageDraw, ImageSequence, ImageTk

try:
    import winsound              # Windows only: lets the preview play the video's sound
except ImportError:
    winsound = None

import localupload as lu
import mkvideo
from localupload import b27

VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".3gp")
FILE_TYPES = [
    ("Images, GIFs, and videos",
     "*.jpg *.jpeg *.png *.bmp *.webp *.gif *.avi *.mp4 *.mov *.m4v *.mkv *.webm *.3gp"),
    ("Images", "*.jpg *.jpeg *.png *.bmp *.webp"),
    ("Animated GIF", "*.gif"),
    ("Videos", "*.mp4 *.mov *.m4v *.mkv *.webm *.3gp *.avi"),
]
VIDEO_FPS = 15          # videos are read at this rate; muted videos go to the badge like this
SOUND_FPS = 10          # with sound, frames are thinned to this: the badge keeps up at ~10 fps
AUDIO_RATE = 16000      # badge sound: PCM 16-bit mono 16 kHz, same as the phone app
SOUND_QUALITY = 30      # heavier frames (~10 KB+) make the badge's sound stutter
MUTE_QUALITY = 60       # muting a video raises the quality back to this
NO_FFMPEG = "MP4 and sound need ffmpeg: run  pip install imageio-ffmpeg"
CHUNK_RE = re.compile(r"sent chunk (\d+)/(\d+)")
CODE_RE = re.compile(r"responseCode=(\d+)")

# Raw badge errors (log line) -> message for the user (red label).
CODE_MSGS = {
    3: "The badge's battery is low. Charge it, then try again.",
    4: "The badge is connected to another device. Turn off the phone's Bluetooth, "
       "restart the badge and try again.",
    100261152: "The badge is out of space. Use a smaller file (lower the quality) or delete videos from the badge.",
}


def fmt_size(n):
    """Bytes -> '511 KB' or '2.43 MB'."""
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.2f} MB"
    return f"{n / 1024:.0f} KB"


def friendly_error(line):
    """Return a readable message for a raw error line from localupload, else None."""
    m = CODE_RE.search(line)
    if m and ("error" in line or "unexpected" in line):
        code = int(m.group(1))
        return CODE_MSGS.get(code, f"The badge rejected the file (code {code}). "
                                   "Restart the badge and try again.")
    if "timeout waiting for status" in line:
        return "The badge stopped responding. Keep it nearby, restart it, and try again."
    if "sequence mismatch" in line:
        return "The transfer got out of sync. Restart the badge and try again."
    if "file does not fit" in line:
        return "The file doesn't fit in the badge's available space. Lower the quality."
    return None
PREVIEW = 220          # preview size in pixels on screen
ZOOM_MIN, ZOOM_MAX = 0.1, 3.0     # 300% at most: bigger zooms render badly


# ---- media helpers -----------------------------------------------------------
def avi_frames(data):
    """Split an MJPEG AVI into its JPEG frames and read its frame rate.
    Reads the video chunks ('##dc'/'##db') of the 'movi' list, so audio
    chunks are skipped; falls back to scanning for JPEG markers."""
    frames, i = [], 0
    m = data.find(b"movi")
    if m >= 0:
        j, end = m + 4, len(data)
        while j + 8 <= end:
            cid, size = data[j:j + 4], int.from_bytes(data[j + 4:j + 8], "little")
            if cid == b"LIST":          # nested list (e.g. 'rec '): step inside
                j += 12
                continue
            if cid[2:] in (b"dc", b"db") and size:
                frames.append(data[j + 8:j + 8 + size])
            if cid == b"idx1":
                break
            j += 8 + size + (size & 1)
    scan = not frames                   # no chunk list found: scan for markers
    while scan:
        a = data.find(b"\xff\xd8", i)
        if a < 0:
            break
        b = data.find(b"\xff\xd9", a)
        if b < 0:
            break
        frames.append(data[a:b + 2])
        i = b + 2
    fps = 10
    k = data.find(b"avih")
    if k >= 0:
        usec = int.from_bytes(data[k + 8:k + 12], "little")
        if usec:
            fps = max(1, round(1_000_000 / usec))
    return frames, fps


# ---- ffmpeg (optional: only for MP4 & co. and for sound) ---------------------
def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


FFMPEG = find_ffmpeg()
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # no console flash on Windows


def run_ffmpeg(args):
    if not FFMPEG:
        raise RuntimeError(NO_FFMPEG)
    return subprocess.run([FFMPEG, "-hide_banner", "-v", "error", "-y", *args],
                          capture_output=True, creationflags=NO_WINDOW)


def has_audio(path):
    if not FFMPEG:
        return False
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True,
                       creationflags=NO_WINDOW)
    return b"Audio:" in r.stderr


def video_frames(path):
    """Decode a video to JPEG frames at VIDEO_FPS (shorter side at most 720 px)."""
    with tempfile.TemporaryDirectory() as tmp:
        r = run_ffmpeg(["-i", path, "-an", "-vf",
                        f"fps={VIDEO_FPS},scale='if(lt(iw,ih),min(iw,720),-2)'"
                        f":'if(lt(iw,ih),-2,min(ih,720))'",
                        "-q:v", "3", os.path.join(tmp, "%05d.jpg")])
        files = sorted(glob.glob(os.path.join(tmp, "*.jpg")))
        if not files:
            raise RuntimeError(r.stderr.decode(errors="ignore").strip() or "no video frames")
        return [open(f, "rb").read() for f in files]


def read_audio(path, start, dur):
    """The video's sound as raw PCM 16-bit mono AUDIO_RATE, from start for dur seconds."""
    r = run_ffmpeg(["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", path, "-vn",
                    "-ac", "1", "-ar", str(AUDIO_RATE), "-f", "s16le", "-"])
    return r.stdout


def mux_avi(jpgs, fps, pcm):
    """MJPEG frames + PCM sound -> AVI, laid out like the phone app's own files."""
    with tempfile.TemporaryDirectory() as tmp:
        for i, j in enumerate(jpgs):
            with open(os.path.join(tmp, f"{i:05d}.jpg"), "wb") as f:
                f.write(j)
        a, out = os.path.join(tmp, "sound.pcm"), os.path.join(tmp, "out.avi")
        with open(a, "wb") as f:
            f.write(pcm)
        r = run_ffmpeg(["-framerate", str(fps), "-i", os.path.join(tmp, "%05d.jpg"),
                        "-f", "s16le", "-ar", str(AUDIO_RATE), "-ac", "1", "-i", a,
                        "-c:v", "copy", "-c:a", "pcm_s16le", out])
        if not os.path.isfile(out):
            raise RuntimeError(r.stderr.decode(errors="ignore").strip() or "could not add sound")
        return open(out, "rb").read()


class LazyFrames:
    """JPEG-compressed frames, decoded only when used (keeps long videos light)."""
    def __init__(self, jpgs):
        self.jpgs = jpgs

    def __len__(self):
        return len(self.jpgs)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return LazyFrames(self.jpgs[i])
        return Image.open(io.BytesIO(self.jpgs[i])).convert("RGB")


def for_output(frames, fps, sound):
    """With sound, thin the frames down to SOUND_FPS, keeping the timing. Returns (frames, fps)."""
    if not (sound and fps and fps > SOUND_FPS):
        return frames, fps
    n = len(frames)
    idx = [min(n - 1, int(i * fps / SOUND_FPS)) for i in range(max(1, round(n * SOUND_FPS / fps)))]
    if isinstance(frames, LazyFrames):
        return LazyFrames([frames.jpgs[i] for i in idx]), SOUND_FPS
    return [frames[i] for i in idx], SOUND_FPS


def load_source(path):
    """Return (frames, fps, is_video). Still images have fps=None."""
    ext = os.path.splitext(path)[1].lower()
    if ext in VIDEO_EXTS:
        return LazyFrames(video_frames(path)), VIDEO_FPS, True
    if ext == ".avi":
        jpgs, fps = avi_frames(open(path, "rb").read())
        return [Image.open(io.BytesIO(j)).convert("RGB") for j in jpgs], fps, True
    im = Image.open(path)
    if getattr(im, "n_frames", 1) > 1:
        frames, durs = [], []
        for f in ImageSequence.Iterator(im):
            frames.append(f.convert("RGBA"))
            durs.append(f.info.get("duration", 100) or 100)
        return frames, max(1, round(1000 / (sum(durs) / len(durs)))), True
    return [im.convert("RGBA")], None, False


def round_mask(img):
    """Black out everything outside the round screen, like the badge shows it."""
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, img.width - 1, img.height - 1), fill=255)
    out = Image.new("RGB", img.size, (0, 0, 0))
    out.paste(img, mask=mask)
    return out


def render(img, w, h, fit, zoom, ox, oy, bg):
    """Place one frame on a w x h screen filled with the bg color (RGB tuple).
    fit: crop (fill) | pad (letterbox);
    zoom multiplies that base size;
    ox/oy shift the picture as a fraction of the screen width/height.
    Transparent parts of the frame show the bg color."""
    sw, sh = img.size
    if fit == "pad":
        base = min(w / sw, h / sh)
    else:                       # crop
        base = max(w / sw, h / sh)
    s = base * zoom
    nw, nh = max(1, round(sw * s)), max(1, round(sh * s))
    out = Image.new("RGB", (w, h), bg)
    small = img.resize((nw, nh), Image.LANCZOS)
    pos = (round((w - nw) / 2 + ox * w), round((h - nh) / 2 + oy * h))
    out.paste(small, pos, small if small.mode == "RGBA" else None)
    return out


def build_output(frames, fps, is_video, w, h, quality, opts, progress=None):
    """Render + encode every frame. Returns (bytes, file_type, description)."""
    jpgs = []
    for i, f in enumerate(frames):
        if progress:
            progress(i, len(frames))
        buf = io.BytesIO()
        render(f, w, h, **opts).save(buf, "JPEG", quality=quality, optimize=True)
        jpgs.append(buf.getvalue())
    if not is_video:
        return jpgs[0], b27.FILETYPE_IMAGE, "image"
    mkvideo.W, mkvideo.H = w, h
    return mkvideo.build_avi(jpgs, fps=fps), b27.FILETYPE_VIDEO, f"{len(jpgs)} frames @ {fps} fps"


# ---- BLE tasks (run in a worker thread) ---------------------------------------
class QueueLogHandler(logging.Handler):
    """Forward localupload's log lines to the window (thread-safe via a queue)."""
    def __init__(self, q):
        super().__init__()
        self.q = q

    def emit(self, record):
        self.q.put(("log", record.getMessage()))


async def connect():
    client, link = await lu.find_device(180, False, lu.EXPECT_MAC)
    if client is None:
        raise RuntimeError("Badge not found. Make sure it's on, nearby, and the phone app is closed.")
    wid, size, free = await lu.init_session(link)
    q_model = getattr(link, "model", None)
    return client, link, (wid or b27.DEFAULT_WATCH_ID), (size or (240, 240)), free, q_model


async def task_info(q):
    client, link, wid, size, free, model = await connect()
    try:
        q.put(("info", size, free, model))
    finally:
        await client.disconnect()


async def task_upload(q, path, quality, opts, trim=None, sound=False):
    client, link, wid, size, free, model = await connect()
    try:
        q.put(("info", size, free, model))
        w, h = size
        q.put(("status", "Badge found. Preparing file..."))
        frames, fps, is_video = load_source(path)
        src_fps = fps
        if is_video and trim:
            frames = frames[trim[0]:trim[1] + 1]
        if is_video:
            frames, fps = for_output(frames, fps, sound)
        data, ftype, desc = build_output(frames, fps, is_video, w, h, quality, opts)
        if is_video and sound:
            q.put(("status", "Badge found. Adding sound..."))
            start = trim[0] if trim else 0
            pcm = read_audio(path, start / src_fps, len(frames) / fps)
            data = mux_avi(avi_frames(data)[0], fps, pcm)
            desc += ", with sound"
        total = len(b27.build_blob(data))
        q.put(("log", f"{os.path.basename(path)}: {desc}, {fmt_size(total)}"))
        if free is not None and total > free:
            q.put(("done", False, f"Too big: the file is {fmt_size(total)}, the badge has {fmt_size(free)} available. "
                                  "Lower the quality and try again."))
            return
        q.put(("status", "Uploading... keep the badge nearby."))
        ok = await lu.do_upload(link, data, ftype, wid, free)
        q.put(("done", ok, "Done! Check your badge." if ok else "Upload failed. See the log below."))
    finally:
        await client.disconnect()


class Busy(tk.Toplevel):
    """Small 'please wait' window with a progress bar, for slow steps."""
    def __init__(self, parent, text):
        super().__init__(parent)
        self.title("Please wait")
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", lambda: None)     # can't be closed by hand
        self.lbl = ttk.Label(self, text=text, padding=(16, 12, 16, 4))
        self.lbl.grid(row=0, column=0)
        self.bar = ttk.Progressbar(self, length=260, mode="indeterminate", maximum=100)
        self.bar.grid(row=1, column=0, padx=16, pady=(0, 14))
        self.bar.start(12)
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.grab_set()
        self.update()

    def set(self, frac, text=None):
        if text:
            self.lbl.config(text=text)
        if str(self.bar.cget("mode")) != "determinate":
            self.bar.stop()
            self.bar.config(mode="determinate")
        self.bar["value"] = 100 * frac
        self.update()

    def close(self):
        self.grab_release()
        self.destroy()


# ---- window ------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SuperBand Badge Studio")
        self.resizable(False, False)
        self.q = queue.Queue()
        self.busy = False

        lu.log.addHandler(QueueLogHandler(self.q))
        lu.log.setLevel(logging.INFO)

        pad = {"padx": 10, "pady": 4}
        main = ttk.Frame(self, padding=12)
        main.grid()

        # badge
        box = ttk.LabelFrame(main, text="1. Badge", padding=8)
        box.grid(row=0, column=0, sticky="ew", **pad)
        self.badge_lbl = ttk.Label(box, text="Disconnected", width=46)
        self.badge_lbl.grid(row=0, column=0, sticky="w")
        self.check_btn = ttk.Button(box, text="Connect", command=self.on_check)
        self.check_btn.grid(row=0, column=1, padx=(8, 0))

        # file
        box = ttk.LabelFrame(main, text="2. File", padding=8)
        box.grid(row=1, column=0, sticky="ew", **pad)
        self.path = tk.StringVar()
        ttk.Entry(box, textvariable=self.path, width=40).grid(row=0, column=0, sticky="w")
        ttk.Button(box, text="Browse...", command=self.on_browse).grid(row=0, column=1, padx=(8, 0))
        trow = ttk.Frame(box)
        trow.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.trim_start, self.trim_end = tk.IntVar(value=0), tk.IntVar(value=0)
        self.trim_on, self.trim_n = tk.BooleanVar(value=False), 1
        self.trim_chk = ttk.Checkbutton(trow, text="Trim (videos and GIFs only)",
                                        variable=self.trim_on, command=self.on_trim_toggle)
        self.trim_chk.grid(row=0, column=0, columnspan=2, sticky="w")
        self.trim_chk.state(["disabled"])
        erow = ttk.Frame(trow)
        erow.grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))
        self.start_txt, self.end_txt = tk.StringVar(value="0.0"), tk.StringVar(value="0.0")
        ttk.Label(erow, text="Start:").grid(row=0, column=0)
        self.start_ent = ttk.Entry(erow, textvariable=self.start_txt, width=7)
        self.start_ent.grid(row=0, column=1, padx=(4, 2))
        ttk.Label(erow, text="s").grid(row=0, column=2, padx=(0, 12))
        ttk.Label(erow, text="End:").grid(row=0, column=3)
        self.end_ent = ttk.Entry(erow, textvariable=self.end_txt, width=7)
        self.end_ent.grid(row=0, column=4, padx=(4, 2))
        ttk.Label(erow, text="s").grid(row=0, column=5, padx=(0, 12))
        self.dur_lbl = ttk.Label(erow, text="", foreground="gray")
        self.dur_lbl.grid(row=0, column=6)
        for ent in (self.start_ent, self.end_ent):
            ent.bind("<Return>", lambda e: self.on_trim_entry())
            ent.bind("<FocusOut>", lambda e: self.on_trim_entry())
        self.trim_job = None              # applies typed times shortly after typing stops
        for var in (self.start_txt, self.end_txt):
            var.trace_add("write", lambda *a: self.schedule_trim())
        self.trim_lbl = ttk.Label(trow, text="", foreground="gray")
        self.trim_lbl.grid(row=2, column=0, columnspan=2, sticky="w")
        self.trim_fps = 10
        for ent in (self.start_ent, self.end_ent):
            ent.state(["disabled"])

        # options
        box = ttk.LabelFrame(main, text="3. Options", padding=8)
        box.grid(row=2, column=0, sticky="ew", **pad)
        self.fit = tk.StringVar(value="crop")
        ttk.Radiobutton(box, text="Fill the screen (crop edges)", variable=self.fit,
                        value="crop").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(box, text="Full picture (letterbox)", variable=self.fit,
                        value="pad").grid(row=1, column=0, sticky="w")
        self.zoom_pct = tk.IntVar(value=100)
        self.zoom_txt = tk.StringVar(value="100")
        crow = ttk.Frame(box)
        crow.grid(row=3, column=0, sticky="w", pady=(4, 0))
        ttk.Label(crow, text="Background color:").grid(row=0, column=0)
        self.bg = tk.StringVar(value="#000000")
        self.bg_btn = tk.Button(crow, width=3, bg="#000000", activebackground="#000000",
                                relief="solid", bd=1, command=self.on_pick_bg)
        self.bg_btn.grid(row=0, column=1, padx=6)
        qrow = ttk.Frame(box)
        qrow.grid(row=4, column=0, sticky="w", pady=(6, 0))
        ttk.Label(qrow, text="Quality:").grid(row=0, column=0)
        self.quality = tk.IntVar(value=MUTE_QUALITY)
        self.q_txt = tk.StringVar(value=str(MUTE_QUALITY))
        q_ent = ttk.Spinbox(qrow, from_=10, to=100, increment=5, textvariable=self.q_txt, width=5,
                            command=self.on_quality_entry)
        q_ent.grid(row=0, column=1, padx=(6, 2))
        q_ent.bind("<Return>", lambda e: self.on_quality_entry())
        q_ent.bind("<FocusOut>", lambda e: self.on_quality_entry())
        ttk.Label(qrow, text="%").grid(row=0, column=2)
        self.quality.trace_add("write", lambda *a: self.q_txt.set(str(self.quality.get())))
        ttk.Label(box, text="Lower quality = smaller file",
                  foreground="gray").grid(row=5, column=0, sticky="w")
        self.mute, self.src_audio = tk.BooleanVar(value=False), False
        self.mute_chk = ttk.Checkbutton(box, text="Mute video", variable=self.mute,
                                        command=self.on_mute)
        self.mute_chk.grid(row=6, column=0, sticky="w", pady=(4, 0))
        self.mute_chk.state(["disabled"])
        self.mute_hint = ttk.Label(box, text="", foreground="gray")
        self.mute_hint.grid(row=7, column=0, sticky="w")
        self.loud_quality = None   # the quality picked before sound forced it down

        # upload
        self.upload_btn = ttk.Button(main, text="Upload to badge", command=self.on_upload)
        self.upload_btn.grid(row=3, column=0, sticky="ew", **pad)
        prow = ttk.Frame(main)
        prow.grid(row=4, column=0, **pad)          # no sticky: the row sits centered
        ttk.Label(prow, text="", width=5).grid(row=0, column=0, padx=(0, 6))   # balances the %
        self.progress = ttk.Progressbar(prow, length=260, maximum=100)
        self.progress.grid(row=0, column=1)
        self.pct_lbl = ttk.Label(prow, text="0%", width=5, anchor="e")
        self.pct_lbl.grid(row=0, column=2, padx=(6, 0))
        self.warn_lbl = tk.Label(prow, text="", fg="#c00000", font=("Segoe UI", 9, "bold"),
                                 wraplength=380, justify="left")
        self.warn_lbl.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.status = ttk.Label(main, text="Close the phone app or turn off your phone's Bluetooth first.")
        self.status.grid(row=5, column=0, sticky="w", **pad)

        # log
        self.log_txt = tk.Text(main, height=7, width=52, state="disabled", font=("Consolas", 8))
        self.log_txt.grid(row=6, column=0, **pad)

        # preview
        box = ttk.LabelFrame(main, text="Preview", padding=8)
        box.grid(row=0, column=1, rowspan=7, sticky="n", **pad)
        zrow = ttk.Frame(box)
        zrow.grid(row=0, column=0, pady=(0, 4))
        ttk.Label(zrow, text="Zoom:").grid(row=0, column=0)
        self.zoom_ent = ttk.Entry(zrow, textvariable=self.zoom_txt, width=6, justify="right")
        self.zoom_ent.grid(row=0, column=1, padx=(4, 2))
        ttk.Label(zrow, text="%").grid(row=0, column=2)
        self.zoom_ent.bind("<Return>", lambda e: self.on_zoom_entry())
        self.zoom_ent.bind("<FocusOut>", lambda e: self.on_zoom_entry())
        self.entry_jobs = {}
        self.q_txt.trace_add("write", lambda *a: self.schedule_entry("q", self.on_quality_entry))
        self.zoom_txt.trace_add("write", lambda *a: self.schedule_entry("zoom", self.on_zoom_entry))
        self.canvas = tk.Canvas(box, width=PREVIEW, height=PREVIEW, bg="#202020",
                                highlightthickness=0, cursor="fleur")
        self.canvas.grid(row=1, column=0)
        self.canvas.create_text(PREVIEW // 2, PREVIEW // 2, text="Choose a file\nto see it here",
                                fill="gray", justify="center")
        ttk.Label(box, text="Drag to move, scroll to zoom", foreground="gray").grid(row=2, column=0, pady=(4, 0))
        ttk.Button(box, text="Reset position", command=self.reset_view).grid(row=3, column=0, pady=(4, 0))
        self.play_btn = ttk.Button(box, text="Play with sound", command=self.on_play)
        if winsound:
            self.play_btn.grid(row=4, column=0, pady=(4, 0))
        self.play_btn.state(["disabled"])
        self.playing, self.sound_job, self.loading, self.building = False, None, False, False
        self.size_lbl = ttk.Label(box, text="", justify="center")
        self.size_lbl.grid(row=5, column=0, pady=(6, 0))

        self.canvas.bind("<ButtonPress-1>", self.on_drag_start)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", lambda e: self.schedule_preview())
        self.canvas.bind("<MouseWheel>", self.on_wheel)                 # Windows / macOS
        self.canvas.bind("<Button-4>", lambda e: self.zoom_by(1.1))     # Linux
        self.canvas.bind("<Button-5>", lambda e: self.zoom_by(1 / 1.1))

        self.disp = None          # display size once the badge is connected
        self.free = None
        self.src_path, self.src = None, None   # cached (frames, fps, is_video)
        self.zoom, self.ox, self.oy = 1.0, 0.0, 0.0
        self.frames, self.frame_ms, self.frame_i = [], 100, 0
        self.anim_job = self.preview_job = None
        self.path.trace_add("write", lambda *a: self.on_new_file())
        for var in (self.bg, self.quality):
            var.trace_add("write", lambda *a: self.schedule_preview())
        self.fit.trace_add("write", lambda *a: self.on_fit_change())
        self.zoom_pct.trace_add("write", lambda *a: self.on_zoom_pct())

        self.uploading = False
        self.last_error = None
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.poll)

    # ---- actions -----------------------------------------------------------
    def opts(self):
        c = self.bg.get()
        return {"fit": self.fit.get(), "zoom": self.zoom, "ox": self.ox, "oy": self.oy,
                "bg": tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))}

    def on_pick_bg(self):
        rgb, hexc = colorchooser.askcolor(color=self.bg.get(), title="Background color")
        if hexc:
            self.bg.set(hexc)
            self.bg_btn.config(bg=hexc, activebackground=hexc)

    def on_browse(self):
        p = filedialog.askopenfilename(title="Choose an image, GIF, or video", filetypes=FILE_TYPES)
        if p:
            self.path.set(p)

    def on_check(self):
        self.start(task_info(self.q), "Connecting...")

    def on_upload(self):
        p = self.path.get().strip()
        if not p or not os.path.isfile(p):
            self.status.config(text="Choose a file first.")
            return
        self.set_progress(0)
        self.last_error = None
        self.uploading = True
        self.warn_lbl.config(text="Uploading: do NOT turn off the badge or the PC, "
                                  "and keep them close together until it's done.")
        self.start(task_upload(self.q, p, int(self.quality.get()), self.opts(), self.trim_range(),
                              self.src_audio and not self.mute.get()),
                   "Connecting...")

    def set_progress(self, pct):
        self.progress["value"] = pct
        self.pct_lbl.config(text=f"{int(pct)}%")

    def on_close(self):
        if self.uploading and not messagebox.askyesno(
                "Upload in progress",
                "The upload is still running. Closing now can leave the badge "
                "with a broken picture.\n\nClose anyway?"):
            return
        self.destroy()

    def start(self, coro, msg):
        if self.busy:
            coro.close()
            return
        self.busy = True
        self.check_btn.state(["disabled"])
        self.upload_btn.state(["disabled"])
        self.status.config(text=msg)
        self.badge_lbl.config(text="Searching...")

        def worker():
            try:
                asyncio.run(coro)
            except Exception as e:
                self.q.put(("done", False, f"Error: {e}"))
            finally:
                self.q.put(("idle",))
        threading.Thread(target=worker, daemon=True).start()

    # ---- positioning -------------------------------------------------------
    def on_drag_start(self, e):
        self.drag = (e.x, e.y)

    def on_drag(self, e):
        if not self.src:
            return
        dx, dy = e.x - self.drag[0], e.y - self.drag[1]
        self.drag = (e.x, e.y)
        self.ox += dx / PREVIEW
        self.oy += dy / PREVIEW
        self.quick_preview()

    def on_fit_change(self):
        """Switching modes starts from that mode's default size."""
        self.zoom = 1.0
        if self.zoom_pct.get() != 100:
            self.zoom_pct.set(100)          # triggers on_zoom_pct
        self.schedule_preview()

    def on_zoom_pct(self):
        pct = self.zoom_pct.get()
        self.zoom_txt.set(str(pct))
        if abs(self.zoom - pct / 100) > 1e-9:
            self.zoom = pct / 100           # 100% = the chosen mode's normal size
            if self.src:
                self.quick_preview()
            self.schedule_preview()

    def schedule_entry(self, name, fn):
        """Apply a typed box shortly after typing stops (no Enter needed)."""
        job = self.entry_jobs.get(name)
        if job:
            self.after_cancel(job)
        self.entry_jobs[name] = self.after(600, lambda: fn(live=True))

    def read_pct(self, var, old, lo, hi, live):
        """Typed % -> number in lo..hi. While typing (live), half-typed or too-small
        values are skipped; on Enter/leaving the box, bad text goes back to old."""
        try:
            v = round(float(var.get().replace(",", ".").rstrip("% ")))
        except ValueError:
            v = None
        if live:
            return None if v is None or v < lo else min(hi, v)
        v = old if v is None else min(hi, max(lo, v))
        var.set(str(v))
        return v

    def on_zoom_entry(self, live=False):
        """Typed zoom % (10-300)."""
        pct = self.read_pct(self.zoom_txt, self.zoom_pct.get(), round(ZOOM_MIN * 100),
                            round(ZOOM_MAX * 100), live)
        if pct is not None and pct != self.zoom_pct.get():
            self.zoom_pct.set(pct)           # triggers on_zoom_pct

    def on_quality_entry(self, live=False):
        """Typed quality % (10-100)."""
        q = self.read_pct(self.q_txt, self.quality.get(), 10, 100, live)
        if q is not None and q != self.quality.get():
            self.quality.set(q)

    def on_wheel(self, e):
        self.zoom_by(1.1 if e.delta > 0 else 1 / 1.1)

    def zoom_by(self, factor):
        if not self.src:
            return
        pct = round(min(ZOOM_MAX * 100, max(ZOOM_MIN * 100, self.zoom_pct.get() * factor)))
        if pct != self.zoom_pct.get():
            self.zoom_pct.set(pct)           # triggers on_zoom_pct (box stays in sync)

    def reset_view(self):
        self.zoom, self.ox, self.oy = 1.0, 0.0, 0.0
        if self.zoom_pct.get() != 100:
            self.zoom_pct.set(100)
        self.schedule_preview(delay=0)

    # ---- trim --------------------------------------------------------------
    def trim_range(self):
        """(start, end) frame indexes, or None when trimming is off."""
        if not self.trim_on.get() or self.trim_n <= 1:
            return None
        return self.trim_start.get(), self.trim_end.get()

    def apply_trim(self, frames):
        r = self.trim_range()
        return frames[r[0]:r[1] + 1] if r else frames

    def update_trim_state(self):
        on = self.trim_on.get() and self.trim_n > 1
        self.trim_chk.state(["!disabled"] if self.trim_n > 1 else ["disabled"])
        for ent in (self.start_ent, self.end_ent):
            ent.state(["!disabled"] if on else ["disabled"])
        self.update_trim_label()

    def on_trim_toggle(self):
        self.update_trim_state()
        self.schedule_preview()

    def set_trim_range(self, n, fps):
        """New file: allow trimming across all n frames, start with everything."""
        self.trim_fps, self.trim_n = fps or 10, n
        self.trim_start.set(0)
        self.trim_end.set(max(n - 1, 0))
        self.start_txt.set("0.0")
        self.end_txt.set(f"{n / self.trim_fps:.1f}")
        self.dur_lbl.config(text=f"(total length: {n / self.trim_fps:.1f} s)" if n > 1 else "")
        self.update_trim_state()

    def update_trim_label(self):
        r = self.trim_range()
        if not r:
            self.trim_lbl.config(text="")
            return
        s, e = r
        f = self.trim_fps
        n = len(for_output(range(s, e + 1), f, self.sound_on())[0])
        self.trim_lbl.config(text=f"Keeping {(e - s + 1) / f:.1f} s ({n} frames)")

    def schedule_trim(self):
        if self.trim_job:
            self.after_cancel(self.trim_job)
        self.trim_job = self.after(600, lambda: self.on_trim_entry(live=True))

    def on_trim_entry(self, live=False):
        """Typed start/end seconds -> frame range (clamped, start before end).
        live: applied while typing, so the boxes are left as typed."""
        if self.trim_job and not live:
            self.after_cancel(self.trim_job)
        self.trim_job = None
        f, n = self.trim_fps, self.trim_n
        old = (self.trim_start.get(), self.trim_end.get())
        try:
            start = float(self.start_txt.get().replace(",", "."))
            end = float(self.end_txt.get().replace(",", "."))
        except ValueError:
            if live:                                          # still typing
                return
            start, end = old[0] / f, (old[1] + 1) / f        # not a number: put it back
        s = min(max(round(start * f), 0), n - 1)
        e = min(max(round(end * f) - 1, s), n - 1)
        self.trim_start.set(s)
        self.trim_end.set(e)
        if not live:
            self.start_txt.set(f"{s / f:.1f}")
            self.end_txt.set(f"{(e + 1) / f:.1f}")
            if self.trim_job:                 # our own rewrite above: nothing new to apply
                self.after_cancel(self.trim_job)
                self.trim_job = None
        self.update_trim_label()
        if (s, e) != old:
            self.schedule_preview()

    # ---- sound preview (Windows) ----------------------------------------------
    def sound_on(self):
        """True when the video will go to the badge with its sound."""
        return bool(self.src_audio and not self.mute.get())

    def on_mute(self):
        """Muted videos keep more frames and go from the sound quality up to
        MUTE_QUALITY; with sound, the quality drops so the sound doesn't stutter."""
        if self.mute.get():
            if self.quality.get() == SOUND_QUALITY:
                self.quality.set(MUTE_QUALITY)
        elif self.quality.get() > SOUND_QUALITY:
            self.loud_quality = int(self.quality.get())
            self.quality.set(SOUND_QUALITY)
        self.update_mute_hint()
        self.update_trim_label()
        self.schedule_preview()

    def update_mute_hint(self):
        if not self.src_audio:
            self.mute_hint.config(text="")
        elif self.mute.get():
            self.mute_hint.config(text=f"Smoother ({VIDEO_FPS} fps)")
        else:
            self.mute_hint.config(text=f"{SOUND_FPS} fps and lower quality")

    def update_play_btn(self):
        ok = winsound and self.src and self.sound_on()
        self.play_btn.state(["!disabled"] if ok else ["disabled"])

    def on_play(self):
        if self.playing:
            self.stop_sound()
            return
        self.start_sound()

    def start_sound(self):
        """Play the trimmed sound on a loop, restarting the picture with it each time."""
        n, f = len(self.src[0]), self.src[1]
        s, e = self.trim_range() or (0, n - 1)
        try:
            pcm = read_audio(self.src_path, s / f, (e - s + 1) / f)
            path = os.path.join(tempfile.gettempdir(), "superband_preview.wav")
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(AUDIO_RATE)
                w.writeframes(pcm)
        except Exception as ex:
            self.status.config(text=f"Can't play the sound: {ex}")
            return
        self.sound_path = path
        self.sound_ms = max(200, round(len(self.frames) * self.frame_ms))   # one loop of the picture
        self.playing = True
        self.play_btn.config(text="Stop sound")
        self.loop_sound()

    def loop_sound(self):
        try:
            winsound.PlaySound(self.sound_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception as ex:
            self.status.config(text=f"Can't play the sound: {ex}")
            self.stop_sound()
            return
        self.stop_anim()                 # restart the animation so picture and sound line up
        self.frame_i = 0
        self.show_frame()
        self.sound_job = self.after(self.sound_ms, self.loop_sound)

    def stop_sound(self):
        if self.sound_job:
            self.after_cancel(self.sound_job)
            self.sound_job = None
        if self.playing and winsound:
            winsound.PlaySound(None, 0)
        self.playing = False
        self.play_btn.config(text="Play with sound")

    # ---- preview -----------------------------------------------------------
    def on_new_file(self):
        self.ox, self.oy = 0.0, 0.0
        self.zoom = 1.0
        if self.zoom_pct.get() != 100:
            self.zoom_pct.set(100)
        self.src = None
        self.schedule_preview()

    def schedule_preview(self, delay=400):
        """Rebuild the full preview shortly after the last change (debounced)."""
        if self.preview_job:
            self.after_cancel(self.preview_job)
        self.preview_job = self.after(delay, self.build_preview)

    def quick_preview(self):
        """While dragging/zooming: redraw just the current frame, fast."""
        frames, _, is_video = self.src
        if is_video:
            frames = self.apply_trim(frames)
        f = frames[self.frame_i % len(frames)]
        im = render(f, PREVIEW, PREVIEW, **self.opts())
        self.stop_anim()
        self.quick_img = ImageTk.PhotoImage(round_mask(im))
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.quick_img)

    def load_file(self, p):
        """Read the file in the background; videos get a 'please wait' window."""
        self.loading = True
        slow = os.path.splitext(p)[1].lower() in VIDEO_EXTS + (".avi", ".gif")
        busy = Busy(self, "Preparing video...") if slow else None
        result = {}

        def work():
            try:
                src = load_source(p)
                result["src"], result["audio"] = src, src[2] and has_audio(p)
            except Exception as e:
                result["err"] = e
        th = threading.Thread(target=work, daemon=True)
        th.start()

        def check():
            if th.is_alive():
                self.after(100, check)
                return
            self.loading = False
            if "err" in result:
                if busy:
                    busy.close()
                self.src = None
                self.size_lbl.config(text=f"Can't read this file:\n{result['err']}")
                return
            new_file = self.src_path != p
            self.src, self.src_path = result["src"], p
            if new_file:
                self.set_trim_range(len(self.src[0]) if self.src[2] else 1, self.src[1])
                self.src_audio = result["audio"]
                self.mute_chk.state(["!disabled"] if self.src_audio else ["disabled"])
                if self.sound_on() and self.quality.get() > SOUND_QUALITY:
                    self.loud_quality = int(self.quality.get())
                    self.quality.set(SOUND_QUALITY)
                self.update_mute_hint()
                self.update_trim_label()
            self.build_preview(busy)         # same window shows the first preview's progress;
                                             # build_preview closes it when done
        check()

    def build_preview(self, busy=None):
        """Render the preview in the background so the window never freezes."""
        if self.preview_job:             # building now: drop any queued rebuild
            self.after_cancel(self.preview_job)
        self.preview_job = None
        if self.building:                # already building: try again right after
            self.schedule_preview()
            if busy:
                busy.close()
            return
        resume = self.playing            # keep the sound going after a trim/zoom change
        p = self.path.get().strip()
        if not p or not os.path.isfile(p) or self.loading:
            if busy:
                busy.close()
            return
        if self.src is None or self.src_path != p:
            if busy:
                busy.close()
            self.stop_sound()
            self.load_file(p)
            return
        self.building = True
        frames, fps, is_video = self.src
        sound = self.sound_on()
        if is_video:
            frames, fps = for_output(self.apply_trim(frames), fps, sound)
        w, h = self.disp or (360, 360)
        args = (frames, fps, is_video, w, h, int(self.quality.get()), self.opts())
        self.size_lbl.config(text="Updating preview...")
        result = {"p": 0.0}

        def work():
            try:
                data, ftype, desc = build_output(*args, progress=lambda i, n: result.update(p=i / n))
                jpgs, out_fps = avi_frames(data) if ftype == b27.FILETYPE_VIDEO else ([data], 1)
                result["ims"] = [round_mask(Image.open(io.BytesIO(j)).convert("RGB")
                                            .resize((PREVIEW, PREVIEW), Image.LANCZOS)) for j in jpgs]
                result["fps"], result["total"] = out_fps, len(b27.build_blob(data))
            except Exception as e:
                result["err"] = e
        th = threading.Thread(target=work, daemon=True)
        th.start()

        def check():
            if th.is_alive():
                if busy:
                    busy.set(result["p"])
                self.after(50, check)
                return
            self.building = False
            if busy:
                busy.close()
            if self.src_path != p:           # another file was picked meanwhile
                return
            if "err" in result:
                self.src = None
                self.size_lbl.config(text=f"Can't read this file:\n{result['err']}")
                return
            self.finish_preview(result, sound, resume)
        check()

    def finish_preview(self, result, sound, resume):
        """Main thread: show the frames rendered in the background."""
        was_playing = self.playing
        self.stop_sound()
        self.frames = [ImageTk.PhotoImage(im) for im in result["ims"]]
        fps, total = result["fps"], result["total"]
        self.frame_ms, self.frame_i = round(1000 / fps), 0
        if sound:                       # PCM 16-bit mono + chunk headers (estimate)
            secs = len(self.frames) / fps
            total += int(secs * AUDIO_RATE * 2 + secs * 150)
        txt = f"File: {fmt_size(total)}" + (" (with sound)" if sound else "")
        if self.free is not None:
            txt += f"\nAvailable on badge: {fmt_size(self.free)}\n" + ("Fits!" if total <= self.free
                                                          else "Too big. Lower the quality.")
        elif self.disp is None:
            txt += " (estimated for a 360x360\nscreen; click Connect for\nan exact size)"
        self.size_lbl.config(text=txt)
        self.update_play_btn()
        self.stop_anim()
        self.show_frame()
        if (resume or was_playing) and self.sound_on() and winsound:
            self.start_sound()

    def stop_anim(self):
        if self.anim_job:
            self.after_cancel(self.anim_job)
            self.anim_job = None

    def show_frame(self):
        if not self.frames:
            return
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.frames[self.frame_i])
        if len(self.frames) > 1:
            self.frame_i = (self.frame_i + 1) % len(self.frames)
            self.anim_job = self.after(self.frame_ms, self.show_frame)

    # ---- UI updates (main thread) --------------------------------------------
    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "log":
                    self.write_log(msg[1])
                    err = friendly_error(msg[1])
                    if err:
                        self.last_error = err
                    m = CHUNK_RE.search(msg[1])
                    if m:
                        self.set_progress(100 * int(m.group(1)) / int(m.group(2)))
                elif kind == "info":
                    (w, h), free = msg[1], msg[2]
                    self.disp, self.free = (w, h), free
                    free_txt = f"{fmt_size(free)} available" if free is not None else "space unknown"
                    name = f"{msg[3]} ({w}x{h} screen)" if msg[3] else f"{w}x{h} screen"
                    self.badge_lbl.config(text=f"Badge found: {name}, {free_txt}")
                    self.status.config(text="Badge found.")
                    self.schedule_preview()
                elif kind == "status":
                    self.status.config(text=msg[1])
                elif kind == "done":
                    ok, text = msg[1], msg[2]
                    if ok:
                        self.set_progress(100)
                    self.status.config(text=text)
                    if self.badge_lbl.cget("text").startswith("Searching"):
                        self.badge_lbl.config(text="Disconnected (badge not found)")
                elif kind == "idle":
                    self.busy = False
                    if self.last_error:              # keep the error on screen
                        self.warn_lbl.config(text=self.last_error)
                    elif self.uploading:             # upload OK: drop the warning
                        self.warn_lbl.config(text="")
                    self.uploading = False
                    self.last_error = None
                    self.check_btn.state(["!disabled"])
                    self.upload_btn.state(["!disabled"])
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def write_log(self, line):
        self.log_txt.config(state="normal")
        self.log_txt.insert("end", line + "\n")
        self.log_txt.see("end")
        self.log_txt.config(state="disabled")


if __name__ == "__main__":
    App().mainloop()
