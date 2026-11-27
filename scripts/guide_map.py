"""Lay out a flow chart using the same steps, conditions and review images as the guide."""
import base64
from functools import lru_cache
from html import escape as esc
from io import BytesIO
from pathlib import Path
import unicodedata
from PIL import Image, ImageOps


def wrap(s, columns):
    lines, line, width = [], "", 0
    for ch in s:
        n = 2 if unicodedata.east_asian_width(ch) in "WFA" else 1
        if ch == "\n" or width+n > columns:
            lines.append(line)
            line, width = "", 0
            if ch == "\n":
                continue
        line += ch
        width += n
    if line:
        lines.append(line)
    return lines


@lru_cache(maxsize=24)
def thumbnail(path):
    with Image.open(path) as img:
        img=ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((390,228))
        out=BytesIO()
        img.save(out,format="JPEG",quality=80,optimize=True)
    return "data:image/jpeg;base64,"+base64.b64encode(out.getvalue()).decode("ascii")


def route(ep,g,records,inline=False):
    num=ep["number"]
    body=[]
    def text(x,y,value,size,fill="#223c31",weight="400"):
        body.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}">{esc(value)}</text>')
    y=22
    for t in wrap(f"第 {num:02d} 集　"+ep["title"],52):
        text(18,y+12,t,21,weight="700")
        y+=29
    y+=10
    for i,s in enumerate(g["steps"],1):
        first=next((records[r].get("image") for x in s.get("screen",[]) for r in x["refs"]
                    if records[r].get("image") and Path(records[r]["image"]).is_file()),None)
        columns=42 if first else 67
        titles=wrap(s["title"],columns-5)
        checks=wrap("完成标志　"+s["checkpoint"],columns)
        branches=[(line,b["to"]) for b in s.get("branches",[]) for line in wrap("若"+b["when"]+" → 第 "+str(b["to"])+" 步",columns)]
        height=max(110 if first else 75, 36+len(titles)*27+(len(checks)+len(branches))*22)
        if inline:
            body.append(f'<a href="#e{num}-s{i}">')
        body.append(f'<rect x="18" y="{y}" width="644" height="{height}" rx="12" fill="#fffdf8" stroke="#afc2b4"/>')
        body.append(f'<circle cx="44" cy="{y+30}" r="15" fill="#2d614b"/>')
        text(34 if i>=10 else 39,y+36,str(i),16,"#ffffff","700")
        yy=y+34
        for t in titles:
            text(70,yy,t,20,weight="700")
            yy+=27
        for t in checks:
            text(70,yy,t,16)
            yy+=22
        if first:
            body.append(f'<image href="{thumbnail(first)}" x="478" y="{y+9}" width="174" height="{height-18}" preserveAspectRatio="xMidYMid meet"/>')
        if inline:
            body.append('</a>')
        for t,target in branches:
            if inline:
                body.append(f'<a href="#e{num}-s{target}">')
            text(70,yy,t,16,"#805a22")
            if inline:
                body.append('</a>')
            yy+=22
        y+=height
        if i<len(g["steps"]):
            body.append(f'<path d="M44 {y} v16 m-4 -4 l4 5 4 -5" fill="none" stroke="#57836a" stroke-width="2"/>')
        y+=20
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 {y}" role="img" aria-label="第 {num} 集操作步骤图" '
            'font-family="system-ui, Microsoft YaHei, PingFang SC, sans-serif">'
            '<title>'+esc(ep["title"]+" · 操作步骤图")+'</title>' + "".join(body) + '</svg>')

