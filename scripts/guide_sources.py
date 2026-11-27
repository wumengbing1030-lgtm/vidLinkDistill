"""Resolve a playlist once; retain unavailable entries and the source's order."""
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlparse

from guide_media import read

MEDIA = set("mp4 mkv mov webm avi m4v m4a mp3 wav flac ogg opus ts wmv flv aac".split())
DOCUMENTS = set("pdf txt md png jpg jpeg webp pptx docx".split())
SUBS = {"srt", "vtt", "json3"}
EXTS = MEDIA | DOCUMENTS | SUBS


def suffix(p):
    return Path(p).suffix.lower().lstrip(".")


def as_url(raw):
    m = re.search(r'https?://[^\s，。；、）)】"\']+', raw)
    return m.group(0) if m else None


def natural(p):
    return [int(s) if s.isdigit() else s.casefold() for s in re.split(r"(\d+)", str(p))]


def local_entries(paths):
    items = [Path(p).resolve() for p in paths]
    media = [p for p in items if suffix(p) in MEDIA]
    assigned = {p: [] for p in media}
    used = set()
    for sub in [p for p in items if suffix(p) in SUBS]:
        matches = [p for p in media if p.parent == sub.parent and
                   (sub.stem == p.stem or sub.stem.startswith(p.stem+"."))]
        if matches:
            match = max(matches, key=lambda p: len(p.stem))
            assigned[match].append(str(sub))
            used.add(sub)
    return [dict(source=str(p), title=p.stem, subtitles=assigned.get(p, [])) for p in items if p not in used]


def opts(cookies=None):
    options = dict(quiet=True, no_warnings=True, retries=2, socket_timeout=20)
    if cookies:
        options["cookiefile"] = str(cookies)
    return options


def flat_entries(item, get_nested=None):
    """Flatten nested tabs/playlists; inaccessible slots remain visible in the manifest."""
    for i, e in enumerate(item.get("entries") or [], 1):
        if not e:
            yield dict(source="", title=f"不可访问条目 {i}", issue="平台没有返回这项的详情")
            continue
        target = e.get("webpage_url") or e.get("url") or ""
        title = e.get("title") or e.get("id") or f"条目 {i}"
        if "entries" in e:
            yield from flat_entries(e, get_nested)
        elif e.get("_type") == "playlist" or (get_nested and e.get("ie_key") in {"YoutubeTab","BilibiliSpaceVideo","YoutubePlaylist"}):
            try:
                nested = get_nested(target)
                if not nested or "entries" not in nested:
                    raise ValueError("无法展开子列表")
                yield from flat_entries(nested, get_nested)
            except Exception as exc:
                yield dict(title=title, source=target, issue=str(exc))
        elif e.get("availability") in {"private", "needs_auth", "premium_only", "subscriber_only"} or not as_url(target):
            yield dict(title=title, source=target, issue="条目缺少可访问的作品地址")
        else:
            yield dict(title=title, source=target)


def enumerate_url(url, scope, cookies):
    from guide_rednote import public_page, share, single_page
    if scope=="auto" and not cookies and share(url) and not single_page(url):
        # A short link can also resolve to a creator page. Only fast-path a confirmed single video.
        try:
            title, media, _ = public_page(url)
            if media:
                return [dict(source=url,title=title)]
        except (OSError,ValueError):
            pass
    if scope == "single" or (scope == "auto" and single_page(url)):
        return [dict(source=url, title="")]
    from yt_dlp import YoutubeDL
    with YoutubeDL(dict(opts(cookies), extract_flat="in_playlist", skip_download=True,
                        noplaylist=False, ignoreerrors=False)) as ydl:
        def get(u):
            return ydl.extract_info(u, download=False)
        info = get(url)
        if scope == "creator" and ("entries" not in info or info.get("webpage_url") != info.get("channel_url")):
            creator = info.get("channel_url") or info.get("uploader_url")
            if creator and creator.rstrip("/") != url.rstrip("/"):
                info = get(creator)
        if scope == "creator" and "entries" in info:
            target = info.get("webpage_url") or url
            creator_page = (re.search(r"/(?:@[^/]+|channel/|user/|profile/|c/|space/|users/)", urlparse(target).path)
                            or urlparse(target).hostname == "space.bilibili.com"
                            or any(t in str(info.get("extractor_key","")).lower() for t in ("user","space","profile","channel")))
            if not creator_page and target.rstrip("/") not in {str(info.get(k) or "").rstrip("/") for k in ("channel_url","uploader_url")}:
                raise ValueError("此目录没有作者主页的标识，无法核实为全部作品")
        if "entries" in info:
            rows = list(flat_entries(info, get))
            count = info.get("playlist_count")
            if isinstance(count,int) and count > len(rows):
                rows.append(dict(source="", title="目录缺项", issue=f"平台标示 {count} 项，本次只列出 {len(rows)} 项"))
            if rows:
                return rows
        if scope == "creator":
            raise ValueError("平台只返回了单条作品，无法核实作者的作品清单。请提供公开作品页或链接清单。")
        # A Bilibili video may name a UGC season outside yt-dlp's playlist.
        if urlparse(url).hostname in {"www.bilibili.com", "bilibili.com", "m.bilibili.com"}:
            resolver = Path(__file__).with_name("kb-batch.js")
            r = subprocess.run(["node", str(resolver), "--list", "--url="+url],
                               capture_output=True, timeout=100, encoding="utf-8", check=True)
            listing = json.loads(r.stdout)["episodes"]
            if len(listing)>1:
                return [dict(source=e["url"], title=e["part"]) for e in listing]
        if scope == "collection":
            raise ValueError("无法核实合集目录。请提供合集页、公开作品页或逐集链接。")
        return [dict(source=info.get("webpage_url") or url, title=info.get("title") or "")]


def resolve(raws, scope, cookies):
    rows = []
    local = []
    def flush():
        rows.extend(local_entries(local))
        local.clear()
    for raw in raws:
        p = Path(raw)
        if as_url(raw):
            flush()
            try:
                rows.extend(enumerate_url(as_url(raw), scope, cookies))
            except Exception as exc:
                rows.append(dict(source=as_url(raw), title="待核实的作品目录", issue=str(exc)))
        elif p.is_dir():
            local.extend(sorted((f for f in p.iterdir() if f.is_file() and suffix(f) in EXTS), key=natural))
        elif p.is_file() and p.suffix.lower() == ".json":
            flush()
            for row in read(p)["episodes"]:
                ep = dict(row)
                for field in ["source", "subtitles", "attachments"]:
                    if field not in ep:
                        continue
                    def absolutize(v):
                        return v if as_url(v) else str((p.parent/v).resolve())
                    if isinstance(ep[field], list):
                        ep[field] = [absolutize(v) for v in ep[field]]
                    else:
                        ep[field] = absolutize(ep[field])
                rows.append(ep)
        elif p.is_file() and suffix(p) in EXTS:
            local.append(p)
        else:
            flush()
            rows.append(dict(source=raw,title=p.name or raw,issue="无法读取素材："+raw))
    flush()
    seen = set()
    result = []
    for row in rows:
        key = (row.get("source"), tuple(row.get("subtitles", [])), tuple(row.get("attachments", [])))
        if key in seen and not row.get("issue"):
            continue
        seen.add(key)
        result.append(row)
    if not result:
        raise ValueError("目录中没有可处理的作品")
    return result


def download(url, dest, cookies, on_captions=None):
    from guide_rednote import download_public, share
    if share(url) and not cookies:
        dest.mkdir(parents=True, exist_ok=True)
        try:
            return download_public(url, dest, on_captions)
        except (OSError, ValueError) as exc:
            try:
                import yt_dlp
            except ImportError:
                raise ValueError(f"无法读取公开原片：{exc}") from exc

    from yt_dlp import YoutubeDL
    dest.mkdir(parents=True, exist_ok=True)
    import shutil
    has_ffmpeg = bool(shutil.which("ffmpeg"))
    options = dict(opts(cookies), noplaylist=True, outtmpl=str(dest/"media.%(ext)s"),
                   writesubtitles=True, writeautomaticsub=True,
                   subtitlesformat="vtt/srt/json3", concurrent_fragment_downloads=3)
    # Resolve once. Select original languages as well as Chinese/English; avoid translated
    # copies of the same automatic captions when a platform lists hundreds of languages.
    with YoutubeDL(dict(options,format="best/bestvideo/bestaudio")) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info or "entries" in info:
        raise ValueError("单集地址没有解析出独立媒体")
    manual = set((info.get("subtitles") or {}).keys()) - {"live_chat"}
    auto = info.get("automatic_captions") or {}
    original = info.get("language")
    languages = sorted(manual | {k for k in auto if k.endswith("-orig") or k == original or k in {"zh","zh-Hans","zh-CN","zh-Hant","en"}})
    if not languages and auto:
        languages = [next(iter(auto))]
    options["subtitleslangs"] = [re.escape(v) for v in languages]
    formats = info.get("formats") or []
    audio = any(f.get("acodec") not in {None,"none"} for f in formats)
    video = any(f.get("vcodec") not in {None,"none"} for f in formats)
    both = any(f.get("vcodec") not in {None,"none"} and f.get("acodec") not in {None,"none"} for f in formats)
    tracks = [("media","bestvideo[height<=1080]+bestaudio/best/bestvideo/bestaudio")] if has_ffmpeg else [("media","best/bestvideo/bestaudio")]
    if not has_ffmpeg and not both and audio and video:
        tracks = [("picture","bestvideo[height<=1080]/bestvideo"), ("sound","bestaudio")]
    paths = []
    for i,(stem,selector) in enumerate(tracks):
        o = dict(options, format=selector, outtmpl=str(dest/(stem+".%(ext)s")),
                 writesubtitles=i==0,writeautomaticsub=i==0)
        with YoutubeDL(o) as ydl:
            # A processed info dict already has selected-format fields. Reprocess the full
            # format list so a first metadata probe cannot pin the entire download to audio.
            snapshot = dict(info)
            for k in ("requested_downloads","requested_formats","requested_subtitles","filepath"):
                snapshot.pop(k,None)
            result = ydl.process_ie_result(snapshot, download=True)
            preferred = Path(result.get("filepath") or ydl.prepare_filename(result))
        hits = [preferred] + sorted((p for p in dest.glob(stem+".*") if suffix(p) in MEDIA),
                                    key=lambda p:p.stat().st_size, reverse=True)
        found = next((p for p in hits if p.is_file() and suffix(p) in MEDIA),None)
        if not found:
            raise ValueError("下载结束但找不到媒体")
        paths.append(str(found))
    return dict(path=paths[0], audio_path=paths[-1], title=info.get("title") or url,
                subs=[str(p) for p in sorted(dest.iterdir()) if suffix(p) in SUBS])
