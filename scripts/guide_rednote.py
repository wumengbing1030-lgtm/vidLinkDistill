"""Read a public Rednote video and its original caption track from the share page."""
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from functools import lru_cache
import json
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from guide_media import captions

UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 Version/17.6 Mobile/15E148 Safari/604.1'


def belongs(host, domains):
    return any(host == d or host.endswith('.' + d) for d in domains)


def share(url):
    host = urlsplit(url).hostname or ''
    return belongs(host, ('xiaohongshu.com', 'rednote.com', 'xhslink.cn', 'xhslink.com'))


def single_page(url):
    return share(url) and bool(re.search(r'/(?:discovery/item|explore)/[0-9a-fA-F]{16,32}(?:/|$)', urlsplit(url).path))


class PublicMeta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        if tag == 'meta':
            attrs = dict(attrs)
            self.fields[attrs.get('property')] = attrs.get('content', '')


def page_assets(raw):
    meta = PublicMeta()
    meta.feed(raw)
    normalized = raw.replace(r'\"', '"').replace(r'\u002F', '/').replace(r'\u0026', '&').replace(r'\/', '/')
    match = re.search(r'"subtitles"\s*:\s*', normalized)
    tracks = {}
    if match:
        try:
            tracks, _ = json.JSONDecoder().raw_decode(normalized[match.end():])
        except ValueError:
            pass
    urls = []
    if isinstance(tracks, dict):
        for key in dict.fromkeys(['source', 'zh-CN', *tracks]):
            for entry in tracks.get(key) or []:
                url = entry.get('url') if isinstance(entry, dict) else ''
                if url and urlsplit(url).path.lower().endswith(('.srt', '.vtt')) and url not in urls:
                    urls.append(url)
    title = re.sub(r'\s*[-–]\s*(?:rednote|小红书)\s*$', '', meta.fields.get('og:title', ''), flags=re.I)
    return title, meta.fields.get('og:video') or meta.fields.get('og:video:url'), urls


def get(url):
    return urlopen(Request(url, headers={'User-Agent': UA}), timeout=10)


def asset(url, dest):
    parts = urlsplit(url)
    if parts.scheme not in ('https', 'http') or not belongs(parts.hostname or '', ('rednotecdn.com', 'xhscdn.com', 'xiaohongshu.com')):
        raise ValueError('媒体地址不在原站点的公开资源域内')
    with get(url) as response, dest.open('wb') as f:
        shutil.copyfileobj(response, f)
    if not dest.stat().st_size:
        raise ValueError('平台返回的媒体为空')


@lru_cache(maxsize=8)
def public_page(url):
    with get(url) as response:
        if not single_page(response.geturl()):
            raise ValueError('分享链接没有指向公开视频页')
        body = response.read(4_000_000).decode('utf-8', 'replace')
    return page_assets(body)


def download_public(url, dest, on_captions=None):
    title, media, tracks = public_page(url)
    if not media:
        raise ValueError('原帖没有公开原片地址')
    def fetch_caption():
        for url in tracks:
            destfile = dest / ('original' + Path(urlsplit(url).path).suffix.lower())
            try:
                asset(url, destfile)
                rows = captions(destfile)
            except (OSError, ValueError):
                destfile.unlink(missing_ok=True)
                continue
            if on_captions:
                on_captions(rows, title)
            return [str(destfile)]
        return []
    path = dest/'original.mp4'
    with ThreadPoolExecutor(max_workers=2) as pool:
        subs = pool.submit(fetch_caption)
        asset(media, path)
        return dict(path=str(path), audio_path=str(path), title=title or url, subs=subs.result())
