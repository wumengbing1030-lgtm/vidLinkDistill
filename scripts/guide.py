"""Collect episode evidence, then validate and publish the edited manual."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from guide_media import FileLock

from guide_media import atomic, captions, embedded_captions, extract_frames, media_streams, read, save, sha, speech
from guide_sources import DOCUMENTS, SUBS, as_url, download, resolve, suffix

# Existing zero-offset media without embedded subtitles keep their evidence edition.
VERSION = "2.1.0"


def identity(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def stamp(path):
    s = Path(path).stat()
    return [str(Path(path).resolve()), s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def fingerprint(p, root):
    key = root / "fingerprints" / (identity(stamp(p))+".txt")
    if key.is_file():
        return key.read_text()
    value = sha(p)
    atomic(key, value.encode())
    return value


def document(path, folder):
    """Keep document text and visual pages together under their source filename."""
    from PIL import Image, ImageOps
    p, folder = Path(path), Path(folder)
    ext = suffix(p)
    if ext in {"md","txt"}:
        return [dict(kind="D", location=f"第 {i} 段", text=s, track=p.name)
                for i,s in enumerate(p.read_text(encoding="utf-8-sig").split("\n\n"),1) if s.strip()]
    folder.mkdir(parents=True,exist_ok=True)
    if ext in {"png","jpg","jpeg","webp"}:
        img = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
        dest = folder / "image.png"
        img.save(dest)
        return [dict(kind="V", location="原图", image=str(dest), text="", track=p.name)]
    pdf = p
    if ext in {"pptx","docx"}:
        app = shutil.which("soffice") or shutil.which("libreoffice")
        if not app:
            raise ValueError("本机需要 LibreOffice 才能核对该文档的图文页面，可使用导出的 PDF")
        with tempfile.TemporaryDirectory() as profile:
            subprocess.run([app, "-env:UserInstallation="+Path(profile).as_uri(),"--headless",
                            "--convert-to","pdf","--outdir",str(folder),str(p)],check=True,timeout=180,
                           stdout=subprocess.DEVNULL)
        pdf = folder / (p.stem+".pdf")
    import fitz
    rows = []
    with fitz.open(pdf) as doc:
        for ix,page in enumerate(doc,1):
            dest=folder/f"page-{ix}.png"
            page.get_pixmap(matrix=fitz.Matrix(1.7,1.7)).save(str(dest))
            rows.append(dict(kind="V",location=f"第 {ix} 页",image=str(dest),text=page.get_text(),track=p.name))
    return rows


def cached_rows(folder, name, action):
    dest=folder/(name+".json")
    try:
        found=read(dest)
        if all(Path(x["image"]).is_file() for x in found["rows"] if x.get("image")):
            return found
    except (OSError, ValueError, TypeError, KeyError):
        pass
    val=action()
    save(dest,val)
    return val


def cached_streams(path, store):
    store.mkdir(parents=True, exist_ok=True)
    descriptor = store / "media-streams-v1.json"
    with FileLock(str(store / "media-streams.lock")):
        try:
            data = read(descriptor)
            return data["streams"], data["duration"], data["origin"]
        except (OSError, ValueError, KeyError, TypeError):
            streams, duration, origin = media_streams(path)
            save(descriptor, dict(streams=streams, duration=duration, origin=origin))
            return streams, duration, origin


def collect_episode(entry, root, args):
    source=entry["source"]
    box=root/"work"/identity([source,entry.get("subtitles",[]),entry.get("attachments",[])])[:20]
    box.mkdir(parents=True,exist_ok=True)
    with FileLock(str(box/"episode.lock")):
        title=entry.get("title") or ""
        sides=list(entry.get("subtitles",[]))
        preview_path=box/"preview.json"
        preview_path.unlink(missing_ok=True)
        preview={}
        profile=getattr(args,"profile","detail")
        def update_preview(kind, rows, name=""):
            if rows:
                preview[kind]=rows
                if kind=="frames" and profile=="lecture" and len(rows)<=96:
                    from guide_media import lecture_sheets
                    preview["sheets"]=lecture_sheets(rows,box)
                save(preview_path,dict(title=name or title or source,source=source,**preview))
                print(f"速览可读 · {kind} · {preview_path}",flush=True)
        def caption_preview(rows, name=""):
            update_preview("captions",rows,name)
        if as_url(source):
            raw=box/"download.json"
            try:
                if args.refresh:
                    raise ValueError()
                d=read(raw)
                for p in [d["path"],d.get("audio_path",d["path"]), *d["subs"]]:
                    if not Path(p).is_file():
                        raise ValueError()
            except (OSError, ValueError, KeyError):
                base=Path(tempfile.mkdtemp(dir=box,prefix="download-"))
                try:
                    d=download(source,base,args.cookies,on_captions=caption_preview)
                except Exception:
                    shutil.rmtree(base,ignore_errors=True)
                    raise
                save(raw,d)
            path=Path(d["path"]); sides += d["subs"]; title=title or d["title"]
        else:
            path=Path(source)
        audio_path=Path(d.get("audio_path",str(path))) if as_url(source) else path
        title=title or path.stem
        aux=entry.get("attachments",[])
        if sides and "captions" not in preview:
            early=[]
            for s in sides:
                try:
                    early.extend(captions(s))
                except (OSError,ValueError):
                    pass
            caption_preview(early)
        # Stage keys are independent: editing an SRT must not invalidate video frames or speech.
        content=fingerprint(path,root)
        store=root/"cache"/content
        store.mkdir(parents=True,exist_ok=True)
        errors, notices, records=[],[],[]
        audio_hash=content if audio_path==path else fingerprint(audio_path,root)
        settings=dict(version=VERSION,rate=args.rate,model=args.model,audio_hash=audio_hash,profile=profile)
        duration = offset = 0.
        embedded = []
        audio_index = None
        media = suffix(path) not in (DOCUMENTS | SUBS)
        if media:
            picture_streams, duration, origin = cached_streams(path, store)
            sound_streams = picture_streams
            if audio_path != path:
                sound_streams, audio_duration, origin = cached_streams(audio_path, root/"cache"/audio_hash)
                duration = max(duration, audio_duration)
            embedded = [s for s in picture_streams if s["codec_type"] == "subtitle"]
            has_video = any(s["codec_type"] == "video" for s in picture_streams)
            audio = [s for s in sound_streams if s["codec_type"] == "audio"]
            if not has_video and not audio:
                raise ValueError("媒体没有可用的音轨或画面轨")
            # Preserve zero-offset editions. ASR chunks measure time from their own first sample.
            if audio:
                selected = audio[0]
                if len(audio) > 1 and shutil.which("ffmpeg"):
                    selected = max(audio, key=lambda s: (s.get("disposition", {}).get("default", 0),
                                                        s.get("channels", 0)))
                if selected["start_time"] is not None:
                    offset = round(selected["start_time"] - origin, 3)
                if offset:
                    settings["audio_offset"] = offset
                    if len(audio) > 1 and shutil.which("ffmpeg"):
                        audio_index = selected["index"]
                        settings["audio_stream"] = audio_index
            if embedded:
                settings["embedded_subtitles"] = 1
        extras=[]
        for p in [*sides,*aux]:
            try:
                extras.append([p,fingerprint(p,root)])
            except OSError:
                extras.append([p,None])
        signature=identity([settings,content,extras,title])
        evidence=box/"evidence.json"
        try:
            prev=read(evidence)
            if (prev["signature"]==signature and not prev["gaps"] and
                    all(Path(x["image"]).is_file() for x in prev["records"] if x.get("image"))):
                if embedded or not preview.get("captions"):
                    caption_preview([r for r in prev["records"] if r["kind"]=="S"])
                for kind,key in (("V","frames"),("A","speech")):
                    update_preview(key,[r for r in prev["records"] if r["kind"]==kind and "t" in r])
                return dict(title=title,evidence=str(evidence),guide=str(box/"guide.json"),
                            state="cached",units=len(prev["records"]),gaps=[])
        except (OSError,ValueError,KeyError):
            pass
        if len(sides)==1 and preview.get("captions") and preview["captions"][0].get("track")==Path(sides[0]).name:
            records.extend(dict(kind="S",**r) for r in preview["captions"])
        else:
            for s in sides:
                try:
                    records += [dict(kind="S",**r) for r in captions(s)]
                except (OSError,ValueError) as exc:
                    errors.append(str(exc))
        if not media:
            aux=[str(path),*aux]
        else:
            for stream in embedded:
                key = f"subtitles-v1-{stream['index']}"
                try:
                    with FileLock(str(store/(key+".lock"))):
                        track = cached_rows(store, key, lambda: dict(rows=embedded_captions(path, stream)))
                    records.extend(dict(kind="S", **row) for row in track["rows"])
                    caption_preview([row for row in records if row["kind"] == "S"])
                except (OSError, ValueError) as exc:
                    errors.append(str(exc))
            # Keep dense review for silent/incompletely captioned clips and requested demos.
            cues=sorted((r["t"],r["end"]) for r in records if r["kind"]=="S")
            covered=last=0.0
            for begin,finish in cues:
                covered+=max(0,min(duration,finish)-max(last,begin))
                last=max(last,finish)
            lecture=(profile=="lecture" and 0<duration<=180 and covered/duration>=0.75)
            def get_visual():
                if lecture:
                    rows,has_ocr=extract_frames(path,store/"images",args.rate,lecture=True)
                else:
                    rows,has_ocr=extract_frames(path,store/"images",args.rate)
                return dict(rows=rows,ocr=has_ocr)
            def stage(kind,key,fn):
                with FileLock(str(store/(key+".lock"))):
                    result=cached_rows(store,key,fn)
                return kind,result
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs={}
                if audio:
                    key_parts = [args.model, audio_hash]
                    if audio_index is not None:
                        key_parts.append(audio_index)
                    modelkey=identity(key_parts)[:16]
                    jobs[pool.submit(stage,"A","speech-v2-"+modelkey,
                             lambda:dict(rows=speech(audio_path,store/("speech-"+modelkey),args.model,audio_index))) ]="讲者口播"
                else:
                    notices.append("媒体没有音轨。")
                if has_video:
                    jobs[pool.submit(stage,"V",f"frames-lecture-v2-{args.rate}" if lecture else f"frames-v2-{args.rate}",get_visual)]="画面"
                else:
                    notices.append("媒体没有视频轨。")
                for task in as_completed(jobs):
                    try:
                        kind,result=task.result()
                        if kind == "A" and offset:
                            result = dict(result, rows=[dict(r, t=round(r["t"]+offset, 3),
                                                            end=round(r["end"]+offset, 3)) for r in result["rows"]])
                        update_preview("frames" if kind=="V" else "speech",result["rows"])
                        records += [dict(kind=kind,**r) for r in result["rows"]]
                        if kind=="A" and not result["rows"]:
                            notices.append("该音轨转写未检出可辨语句，检查原音后再解释。")
                        if kind=="V" and not result.get("ocr"):
                            notices.append("部分或全部图片没有 OCR 辅助文本，必须查看保存的原图。")
                    except Exception as exc:
                        errors.append(f"{jobs[task]}采集失败：{exc}")
        for i,p in enumerate(aux):
            try:
                if suffix(p) in SUBS:
                    records += [dict(kind="S",**r) for r in captions(p)]
                else:
                    h=fingerprint(p,root)
                    with FileLock(str(store/(h+".lock"))):
                        part=cached_rows(store,"doc-"+h,lambda:dict(rows=document(p,store/h)))
                    records += [dict(r,track=Path(p).name) for r in part["rows"]]
            except Exception as exc:
                errors.append(f"附件 {Path(p).name}：{exc}")
        records.sort(key=lambda r:(r.get("t",float("inf")),r["kind"]))
        count={}
        for row in records:
            k=row["kind"]
            count[k]=count.get(k,0)+1
            row["id"]=f"{k}{count[k]:04d}"
        if not records:
            raise ValueError("没有可读证据。"+" ".join(errors))
        data=dict(title=title,source=source,signature=signature,duration=duration,
                  records=records,notices=notices,gaps=errors,rate=args.rate,
                  media_hash=content,media_path=str(path.resolve()))
        # Bind the edited chapter to this particular edition (including changed evidence on retry).
        data["edition"]=identity(data)
        save(evidence,data)
        return dict(title=title,evidence=str(evidence),guide=str(box/"guide.json"),
                    state="partial" if errors else "collected",units=len(records),gaps=errors)


def collect(args):
    root=args.out.resolve()
    if args.refresh:
        from guide_rednote import public_page
        public_page.cache_clear()
    root.mkdir(parents=True,exist_ok=True)
    with FileLock(str(root/"run.lock"),timeout=1):
        catalog=root/"catalog.json"
        key=identity([args.sources,args.scope])
        online=all(as_url(s) for s in args.sources)
        try:
            old=read(catalog)
            if args.refresh or not online or old["key"]!=key or any(e.get("issue") for e in old["episodes"]):
                raise ValueError()
            episodes=old["episodes"]
        except (OSError,KeyError,ValueError):
            episodes=resolve(args.sources,args.scope,args.cookies)
            save(catalog,dict(key=key,episodes=episodes))
        series=dict(name=args.name or next((r.get("title") for r in episodes if r.get("title")),None) or "作品操作手册",
                    episodes=[dict(e,number=i,state="pending") for i,e in enumerate(episodes,1)])
        manifest=root/"series.json"
        if args.list:
            for ep in series["episodes"]:
                print(f'{ep["number"]:02d}  {ep.get("title") or ep["source"]}  {ep.get("issue","")}')
            return 2 if any(e.get("issue") for e in episodes) else 0
        save(manifest,series)
        print(f"开始采集 {len(episodes)} 项，最多同时处理 {args.jobs} 集",flush=True)
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            jobs={}
            for ep in series["episodes"]:
                if ep.get("issue"):
                    ep.update(state="failed",gaps=[ep["issue"]])
                else:
                    jobs[pool.submit(collect_episode,ep,root,args)]=ep
            for job in as_completed(jobs):
                ep=jobs[job]
                try:
                    ep.update(job.result())
                except Exception as e:
                    ep.update(state="failed",gaps=[str(e)])
                print(f'{ep["number"]:02d}  {ep.get("title") or ep["source"]}  {ep["state"]}  {ep.get("units",0)} 条',flush=True)
                save(manifest,series)
        save(manifest,series)
        print(str(manifest))
        return 2 if any(e["state"] in {"failed","partial"} for e in series["episodes"]) else 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="cmd",required=True)
    c=subs.add_parser("collect")
    c.add_argument("sources",nargs="+")
    c.add_argument("--out",type=Path,required=True)
    c.add_argument("--scope",choices=["single","auto","collection","creator"],default="auto")
    c.add_argument("--list",action="store_true")
    c.add_argument("--refresh",action="store_true",help="刷新在线目录和媒体")
    c.add_argument("--cookies",help="本地 Netscape 格式 cookie 文件")
    c.add_argument("--name")
    c.add_argument("--model",default="small")
    c.add_argument("--profile",choices=("detail","lecture"),default="detail",help="有完整字幕的短讲优先核对转场、实物及定时画面；精细演示保留密集画面")
    c.add_argument("--rate",type=float,default=4)
    c.add_argument("--jobs",type=int,choices=range(1,5),default=2)
    f=subs.add_parser("focus")
    f.add_argument("media",type=Path); f.add_argument("start",type=float); f.add_argument("end",type=float)
    f.add_argument("--rate",type=float,default=12); f.add_argument("--out",type=Path,required=True)
    f.add_argument("--evidence",type=Path,help="将本次复核追加到对应集，再编稿")
    v=subs.add_parser("inspect")
    v.add_argument("--evidence",type=Path,required=True)
    v.add_argument("--start",type=int,default=1)
    v.add_argument("--count",type=int,default=60)
    short=subs.add_parser("brief",help="输出可直接发到聊天的逐集正文")
    short.add_argument("--out",type=Path,required=True)
    short.add_argument("--episode",type=int,default=1)
    b=subs.add_parser("build")
    b.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    if hasattr(args,"rate") and not 0<args.rate<=120:
        parser.error("rate 必须大于零且至多为 120")
    if args.cmd=="collect":
        return collect(args)
    if args.cmd=="brief":
        from guide_copy import brief
        return brief(args.out.resolve(),args.episode)
    if args.cmd=="inspect":
        from guide_media import inspect_evidence
        inspect_evidence(args.evidence, args.start, args.count)
        return
    if args.cmd=="focus":
        if not 0<=args.start<args.end:
            parser.error("需要 0 ≤ start < end")
        rows,_=extract_frames(args.media,args.out.resolve(),args.rate,args.start,args.end,True)
        save(args.out/"focus.json",rows)
        if args.evidence:
            with FileLock(str(args.evidence.parent/"episode.lock")):
                data=read(args.evidence)
                if data.get("media_hash")!=sha(args.media):
                    raise ValueError("复核视频与本集不匹配")
                known={(r.get("t"),r.get("image")) for r in data["records"]}
                n=sum(r["kind"]=="V" for r in data["records"])
                for r in rows:
                    if (r["t"],r["image"]) not in known:
                        n+=1
                        data["records"].append(dict(r,kind="V",id=f"V{n:04d}"))
                data["records"].sort(key=lambda r:(r.get("t",float("inf")),r["kind"]))
                data.pop("edition",None); data["edition"]=identity(data)
                save(args.evidence,data)
        return
    from guide_render import build
    with FileLock(str(args.out.resolve()/"run.lock"),timeout=1):
        return build(args.out.resolve())


if __name__=="__main__":
    try:
        sys.exit(main() or 0)
    except (OSError,ValueError,RuntimeError,ImportError,subprocess.SubprocessError) as exc:
        print(str(exc),file=sys.stderr)
        sys.exit(1)

