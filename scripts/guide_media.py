"""Read timed media evidence. All timestamps are relative to the start of playback."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import urllib.request
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

SPEECH_LOCK = threading.Lock()
OCR_LOCK = threading.Lock()
_ENGINE = None


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, value):
    atomic(path, json.dumps(value, ensure_ascii=False, indent=2).encode())


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def media_streams(path):
    """Return stream indices and timestamps on the container's playback timeline."""
    if shutil.which("ffprobe"):
        fields = ("stream=index,codec_type,codec_name,start_time,channels:"
                  "stream_disposition=attached_pic,default:stream_tags=language:format=start_time,duration")
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", fields, "-of", "json", str(path)],
                           capture_output=True, check=True, timeout=120)
        info = json.loads(r.stdout)
        streams = [s for s in info["streams"] if not s.get("disposition", {}).get("attached_pic")]
        fmt = info["format"]
    else:
        import av
        with av.open(str(path)) as c:
            streams = []
            for stream in c.streams:
                disposition = getattr(stream, "disposition", 0)
                flags = getattr(disposition, "value", disposition)
                if flags & 0x400:  # AV_DISPOSITION_ATTACHED_PIC
                    continue
                start = float(stream.start_time * stream.time_base) if stream.start_time is not None else None
                codec = getattr(stream, "codec_context", None)
                streams.append(dict(index=stream.index, codec_type=stream.type, codec_name=getattr(codec, "name", None),
                                    disposition={"default": int(bool(flags & 1))}, channels=getattr(codec, "channels", 0),
                                    start_time=start, tags=stream.metadata))
            fmt = dict(start_time=c.start_time / av.time_base if c.start_time is not None else None,
                       duration=(c.duration or 0) / av.time_base)
    def seconds(value):
        return None if value in (None, "N/A", "") else float(value)
    for stream in streams:
        stream["start_time"] = seconds(stream.get("start_time"))
    origin = seconds(fmt.get("start_time"))
    if origin is None:
        origin = min((s["start_time"] for s in streams if s["start_time"] is not None), default=0.)
    return streams, seconds(fmt.get("duration")) or 0., origin


def probe(path):
    streams, duration, _ = media_streams(path)
    return {s["codec_type"] for s in streams}, duration


def cue_time(t):
    v = 0.
    for part in t.replace(",", ".").split(":"):
        v = v * 60 + float(part)
    return round(v, 3)


def captions(path):
    path = Path(path)
    return parse_captions(path.read_text(encoding="utf-8-sig"), path.name)


def parse_captions(text, track):
    from html import unescape
    rows = []
    if Path(track).suffix.lower() == ".json3":
        for e in json.loads(text).get("events", []):
            body = "".join(s.get("utf8", "") for s in e.get("segs", [])).strip()
            if body:
                t = e.get("tStartMs", 0) / 1000
                rows.append(dict(t=t, end=t + e.get("dDurationMs", 0) / 1000, text=body))
    else:
        for block in re.split(r"\n\s*\n", text):
            lines = block.splitlines()
            for i, line in enumerate(lines):
                m = re.search(r"([\d:.,]+)\s*-->\s*([\d:.,]+)", line)
                if m:
                    body = unescape(re.sub(r"</?(?:c(?:\.[^ >]+)?|v|i|b|u|lang|ruby|rt)(?:\s[^>]*)?>|<[\d:.]+>", "",
                                          "\n".join(lines[i+1:]))).strip()
                    if body:
                        rows.append(dict(t=cue_time(m[1]), end=cue_time(m[2]), text=body))
                    break
    if not rows:
        raise ValueError(f"字幕无可读时间段：{track}")
    for row in rows:
        row["track"] = track
    return rows


def embedded_captions(path, stream):
    number = stream["index"]
    label = "内嵌字幕 " + str(number)
    language = stream.get("tags", {}).get("language")
    if language:
        label += f" ({language})"
    if not shutil.which("ffmpeg"):
        raise ValueError(f"{label} 需要 FFmpeg 提取")
    if stream.get("codec_name") in {"dvd_subtitle", "hdmv_pgs_subtitle", "dvb_subtitle", "xsub"}:
        raise ValueError(f"{label} 是位图字幕，需单独核对画面或补充文本字幕")
    result = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
                             "-map", f"0:{number}", "-c:s", "srt", "-f", "srt", "-"],
                            capture_output=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise ValueError(f"{label} 转换失败：{result.stderr.strip()}")
    return parse_captions(result.stdout, label)


def sampled_frames(path, rate, start=0., end=None):
    """Sample a normalized playback timeline. Inspect the original at a finer rate on demand."""
    if shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "2",
               "-ss", str(start), "-i", str(path)]
        if end is not None:
            cmd += ["-t", str(end-start)]
        cmd += ["-map", "0:v:0", "-an", "-vf", f"fps={rate}:start_time=0:round=near",
                "-threads", "1", "-q:v", "3", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
            buf = bytearray()
            index = 0
            for chunk in iter(lambda: proc.stdout.read(65536), b""):
                buf.extend(chunk)
                while True:
                    pos = buf.find(b"\xff\xd9")
                    if pos == -1:
                        break
                    frame = bytes(buf[:pos+2])
                    del buf[:pos+2]
                    with Image.open(BytesIO(frame)) as im:
                        yield round(start + index / rate, 3), im.convert("RGB")
                    index += 1
            if proc.wait():
                raise ValueError("视频解码失败")
        return
    import av
    with av.open(str(path)) as c:
        st = c.streams.video[0]
        origin = float((st.start_time or 0) * st.time_base)
        if start:
            c.seek(int((start + origin) / float(st.time_base)), stream=st)
        due = start
        for frame in c.decode(st):
            if frame.pts is None:
                continue
            t = float(frame.pts * frame.time_base) - origin
            if end is not None and t >= end:
                break
            if t + 1e-6 < due:
                continue
            yield round(max(0, t), 3), frame.to_image().convert("RGB")
            due = t + 1/rate


def ocr_picture(img):
    global _ENGINE
    with OCR_LOCK:
        if _ENGINE is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except ImportError:
                _ENGINE = False
            else:
                _ENGINE = RapidOCR()
        if _ENGINE is False:
            return None
        lines, _ = _ENGINE(np.asarray(img))
        return [str(item[1]) for item in lines or []]


def extract_frames(path, folder, rate=4., start=0., end=None, focused=False, lecture=False):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    prior = None
    last_saved = -100.
    last = None
    ocr_available = True
    ocr_cache = {}
    if lecture:
        rate = min(rate, 2.0)

    def keep(t, img):
        nonlocal ocr_available
        jpg = BytesIO()
        img.save(jpg, format="JPEG", quality=93, subsampling=0)
        blob = jpg.getvalue()
        key = hashlib.sha256(blob).hexdigest()
        pic = folder / (key + ".jpg")
        if not pic.exists():
            atomic(pic, blob)
        if lecture:
            rows.append(dict(t=t, image=str(pic.resolve()), text=""))
            return
        if key not in ocr_cache:
            try:
                ocr_cache[key] = ocr_picture(img)
            except Exception:
                ocr_cache[key] = None
        words = ocr_cache[key]
        ocr_available &= words is not None
        rows.append(dict(t=t, image=str(pic.resolve()), text="\n".join(words or [])))

    for t, img in sampled_frames(path, rate, start, end):
        small = np.asarray(ImageOps.grayscale(img).resize((256, 144)), dtype=np.int16)
        delta = np.abs(small-prior) if prior is not None else None
        # Local tiles keep a changed field or checkbox that a whole-screen hash can miss.
        changed = delta is None or delta.reshape(18,8,32,8).mean(axis=(1,3)).max() >= 10
        elapsed = t-last_saved
        if lecture:
            # A captioned talk needs scene changes and periodic views of gestures and objects.
            retain = prior is None or elapsed >= 4 or (elapsed >= 0.5 and delta.mean() > 38)
        else:
            retain = focused or elapsed >= 12 or (changed and (elapsed >= 0.5 or (delta is not None and delta.mean() > 24)))
        if retain:
            keep(t, img)
            prior, last_saved = small, t
        last = (t, img)
    if last is None:
        # Very short clips can contain fewer than one sampled frame.
        if shutil.which("ffmpeg"):
            r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ss", str(start),
                                "-frames:v", "1", "-threads", "1", "-f", "image2pipe",
                                "-vcodec", "png", "-"], capture_output=True, timeout=120, check=True)
            if r.stdout:
                keep(start, Image.open(BytesIO(r.stdout)).convert("RGB"))
        if not rows:
            raise ValueError("未能解出画面")
    elif last[0] != last_saved:
        keep(*last)
    return rows, ocr_available


def speech(path, folder, model, stream_index=None):
    """Persist independent chunks so a failed request resumes from the first missing piece."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    index = folder / "chunks.json"
    with SPEECH_LOCK:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8766/ping", timeout=2) as response:
                daemon = json.load(response).get("ok")
        except OSError:
            daemon = False
        if not daemon:
            from transcribe_daemon import do_transcribe
        try:
            chunks = read(index)
            if not chunks or not all(Path(c["file"]).is_file() for c in chunks):
                raise ValueError()
        except (OSError, ValueError, KeyError, TypeError):
            if shutil.which("ffmpeg"):
                select = ["-map", f"0:{stream_index}"] if stream_index is not None else []
                subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(path),
                                *select, "-vn", "-ac", "1", "-ar", "16000", "-f", "segment", "-segment_time", "300",
                                str(folder / "clip-%07d.wav")], check=True)
                chunks, start = [], 0.
                for p in sorted(folder.glob("clip-*.wav")):
                    with wave.open(str(p)) as f:
                        duration = f.getnframes()/f.getframerate()
                    chunks.append(dict(file=str(p), start=start))
                    start += duration
            else:
                import sys
                subprocess.run([sys.executable, str(Path(__file__).with_name("split_audio.py")), str(path), str(folder)], check=True, stdout=subprocess.DEVNULL)
                chunks = read(index)["chunks"]
            save(index, chunks)

        def one(c):
            cached = folder / (Path(c["file"]).stem + ".speech.json")
            try:
                segs = read(cached)
                if not isinstance(segs, list):
                    raise ValueError()
            except (OSError, ValueError):
                if daemon:
                    req = urllib.request.Request("http://127.0.0.1:8766/transcribe",
                          data=json.dumps({"path": c["file"], "model": model}).encode(),
                          headers={"Content-Type":"application/json"})
                    with urllib.request.urlopen(req, timeout=2400) as res:
                        result = json.load(res)
                else:
                    result = do_transcribe(c["file"], model)
                if not result.get("ok"):
                    raise RuntimeError(result.get("error", "转写失败"))
                segs = result["segs"]
                save(cached, segs)
            return [dict(t=round(s["t"]+c["start"],3), end=round(s["e"]+c["start"],3),
                         text=s["text"]) for s in segs]
        with ThreadPoolExecutor(max_workers=2 if daemon else 1) as pool:
            return [row for segs in pool.map(one, chunks) for row in segs]


class FileLock:
    """An OS-backed advisory lock. A crashed worker releases it automatically."""
    def __init__(self, name, timeout=None):
        self.name = name
        self.timeout = timeout

    def __enter__(self):
        import time
        self.file = open(self.name, "a+b")
        if not self.file.tell():
            self.file.write(b"0")
            self.file.flush()
        deadline = time.monotonic() + self.timeout if self.timeout is not None else None
        while True:
            try:
                self.file.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except (BlockingIOError, PermissionError, OSError) as exc:
                if exc.errno not in {11, 13, 35, 36}:
                    self.file.close()
                    raise
                if deadline is not None and time.monotonic() >= deadline:
                    self.file.close()
                    raise RuntimeError("此目录已有任务在运行") from exc
                time.sleep(.1)

    def __exit__(self, *_):
        self.file.close()


def lecture_sheets(rows, folder):
    """Rebuild only review sheets whose source frames, labels or output changed."""
    import sys
    from PIL import ImageDraw

    folder = Path(folder)
    index = folder / "preview-sheets-v1.json"
    try:
        previous = read(index)
        if not isinstance(previous, dict):
            previous = {}
    except (OSError, ValueError):
        previous = {}

    def stamp(path):
        stat = Path(path).stat()
        return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino]

    files, current = [], {}
    for offset in range(0, len(rows), 12):
        batch = rows[offset:offset + 12]
        dest = folder / f"preview-{offset // 12 + 1}.jpg"
        try:
            labels = [f'{r["t"]:.1f}s' if r.get("t") is not None else r.get("id") or f"#{offset + i + 1}"
                      for i, r in enumerate(batch)]
            inputs = [[str(r["image"]), stamp(r["image"]), r.get("t"), label] for r, label in zip(batch, labels)]
            cached = previous.get(dest.name)
            if dest.is_file() and cached == [inputs, stamp(dest)]:
                current[dest.name] = cached
            else:
                sheet = Image.new("RGB", (960, ((len(batch) + 2) // 3) * 198), "#ffffff")
                draw = ImageDraw.Draw(sheet)
                for i, (r, label) in enumerate(zip(batch, labels)):
                    x, y = i % 3 * 320, i // 3 * 198
                    with Image.open(r["image"]) as im:
                        im.thumbnail((316, 175))
                        sheet.paste(im, (x + (320 - im.width) // 2, y + 19))
                    draw.text((x + 4, y + 2), label, fill="#193c32")
                blob = BytesIO()
                sheet.save(blob, format="JPEG", quality=85)
                atomic(dest, blob.getvalue())
                current[dest.name] = [inputs, stamp(dest)]
            files.append(str(dest))
        except (OSError, ValueError, KeyError, TypeError, Image.DecompressionBombError) as exc:
            print(f"联系表 {dest.name} 暂不可用：{exc}", file=sys.stderr, flush=True)
    if current != previous:
        try:
            save(index, current)
        except OSError as exc:
            print(f"无法保存联系表缓存索引：{exc}", file=sys.stderr, flush=True)
    return files


def inspect_evidence(path, start, count):
    from PIL import ImageDraw
    if start < 1 or count < 1:
        raise ValueError("start 和 count 从 1 开始")
    data = read(path)
    rows = data["records"][start-1:start-1+count]
    print(json.dumps({"edition":data["edition"],"total":len(data["records"]),
                      "next": start+len(rows) if start+len(rows)<=len(data["records"]) else None,
                      "gaps":data["gaps"],"notices":data["notices"]}, ensure_ascii=False))
    pics = []
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))
        if row.get("image"):
            pics.append(row)
    out = Path(path).parent/"review"
    out.mkdir(exist_ok=True)
    for offset in range(0,len(pics),9):
        batch = pics[offset:offset+9]
        sheet = Image.new("RGB",(1260, ((len(batch)+2)//3)*270),"#fffdf8")
        draw = ImageDraw.Draw(sheet)
        for i,r in enumerate(batch):
            x,y=i%3*420,i//3*270
            with Image.open(r["image"]) as im:
                im.thumbnail((410,235))
                sheet.paste(im,(x+(420-im.width)//2,y+25))
            draw.text((x+10,y+6),r["id"]+"  "+(str(r["t"])+"s" if "t" in r else ""),fill="#193c32")
        dest = out/(data["edition"][:10]+"-"+batch[0]["id"]+".jpg")
        sheet.save(dest,quality=90)
        print(str(dest))
