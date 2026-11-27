"""Validate evidence attribution, then render the collection and its individual chapters."""
from html import escape as h
from pathlib import Path
import re

from guide_media import atomic, read
from guide_map import route

CSS = """
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:#faf9f4;color:#202c27;font:17px/1.75 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
main{max-width:780px;margin:auto;padding:38px 32px 72px}
h1,h2,h3,h4{line-height:1.35;text-wrap:balance}
h1,.chapter-title{font-size:clamp(28px,5vw,43px);margin:0 0 .45em}
h2,h3{font-size:clamp(21px,3.8vw,27px);margin:1.35em 0 .45em}
h4{font-size:1em;margin:1em 0 .25em}
p,ul,ol{margin:.35em 0 .8em}ol,ul{padding-inline-start:1.55em}
a,summary{color:#245945;text-underline-offset:3px}
a:focus-visible,summary:focus-visible{outline:3px solid #986c2f;outline-offset:2px}
b,.no{color:#245542}
.cover{border-bottom:1px solid #a3b3a9;margin-bottom:1.5em}
.chapter+.chapter{border-top:2px solid #9cb5a6;padding-top:2em;margin-top:3em}
.lead{font-size:1.12em;line-height:1.7;margin:.45em 0 .8em}
.review,.src,small{color:#53655b;font-size:.88em}.review ul{margin:.25em 0}
details{margin:.45em 0}summary{cursor:pointer}
.route-nav,.step{background:#fffef9;border:1px solid #d6dfd6;border-radius:9px;padding:.7em 1em}
.route-nav ol{margin-top:.55em}.route-nav li>a,.toc a{display:inline-block;padding:.25em 0}
.route-nav li p{font-size:.94em;margin:0 0 .35em}.route-nav .diagram{margin-top:.75em}
.diagram svg{width:100%;height:auto;display:block}
.step{margin:1.15em 0;padding:1.05em 1.2em}.step>h2,.step>h3{margin:0 0 .45em}.step li+li{margin-top:.3em}
.no{font-variant-numeric:tabular-nums;margin-right:.55em}
.check,.gap{padding:.55em .8em;border-left:3px solid #4f795f;background:#e7eee6}
.gap{border-color:#a27838;background:#fff0d6;color:#704d20}
.toc li{padding:.5em 0;border-bottom:1px solid #d4dacf}.toc .in-book{margin-left:1em;font-size:.88em}
.branch{margin:.25em 0}.route-nav,.step,.chapter{scroll-margin-top:1em}
@media(max-width:600px){main{padding:20px 16px 48px}.step{padding:.85em}.route-nav{padding:.5em .8em}.route-nav summary,.route-nav li>a,.toc a{padding-block:.46em}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
@media print{body{background:white}main{max-width:none;padding:0}.route-nav{display:none}h1,h2,h3,h4{break-after:avoid}.step{border:0;border-top:1px solid #9cb5a6;border-radius:0}.cover,.step{padding-left:0}}
"""


def plain(x):
    return isinstance(x,str) and bool(x.strip())


def strings(obj,key,required=False):
    value=obj.get(key,[])
    if not isinstance(value,list) or (required and not value) or any(not plain(x) for x in value):
        raise ValueError(f"{key} 需要非空文字组成的列表")
    return value


def objects(obj, key, required=False):
    items = obj.get(key, [])
    if not isinstance(items, list) or (required and not items):
        raise ValueError(f"{key} 需要条目列表")
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f"{key} 第 {index} 项需要 JSON 对象")
    return items


def validate(guide, data):
    if not isinstance(guide, dict) or not isinstance(data, dict):
        raise ValueError("逐集指南与证据文件均须为 JSON 对象")
    if guide.get("edition")!=data["edition"]:
        raise ValueError("本集证据已有更新或章节引用了另一集；请复核 edition")
    for k in ("goal","context"):
        if not plain(guide.get(k)):
            raise ValueError("缺少 "+k)
    records={r["id"]:r for r in objects(data,"records",True)}
    used=set()
    substantive=set()
    seen=set()
    steps=objects(guide,"steps",True)
    def refs(obj):
        ids=strings(obj,"refs",True)
        if set(ids)-records.keys():
            raise ValueError("有本集证据中不存在的引用："+str(set(ids)-records.keys()))
        used.update(ids)
        return ids
    def claim(obj):
        if not isinstance(obj,dict) or not plain(obj.get("text")):
            raise ValueError("依据条目缺正文")
        substantive.update(refs(obj))
    if guide.get("readaloud") is not None and not isinstance(guide.get("readaloud"),str):
        raise ValueError("朗读稿须为文本")
    for idx,s in enumerate(steps,1):
        if s.get("example") is not None and not isinstance(s.get("example"),str):
            raise ValueError(f"第 {idx} 步的编辑示例须为文本")
        if not all(plain(s.get(k)) for k in ("title","checkpoint")):
            raise ValueError(f"第 {idx} 步缺标题或完成标志")
        if s["title"] in seen:
            raise ValueError("同一集内步骤标题重复")
        seen.add(s["title"])
        actions=s.get("actions")
        if not isinstance(actions,list) or not actions:
            raise ValueError(f"第 {idx} 步缺操作")
        for action in actions:
            if not plain(action):
                claim(action)
        refs(s)
        for k in ("spoken","screen","conditions"):
            for x in objects(s,k):
                claim(x)
                if k=="screen" and not any(records[i]["kind"]=="V" for i in x["refs"]):
                    raise ValueError("画面观察必须引用本集画面")
                if k=="spoken" and not any(records[i]["kind"] in {"S","A"} for i in x["refs"]):
                    raise ValueError("口播或字幕必须有相应证据")
        for branch in objects(s,"branches"):
            if not plain(branch.get("when")) or type(branch.get("to")) is not int or not 1<=branch["to"]<=len(steps):
                raise ValueError("分支缺条件或目标步骤不存在")
    if "lead" in guide:
        if not isinstance(guide["lead"],list) or not guide["lead"]:
            raise ValueError("导语须包含至少一条有依据的结论")
        for item in guide["lead"]:
            claim(item)
    for k in ("context_refs",):
        substantive.update(refs(dict(refs=guide.get(k,[]))))
    if not guide.get("principles"):
        raise ValueError("缺少本集可复用的方法")
    for x in objects(guide,"principles",True):
        claim(x)
    for x in objects(guide,"endnotes"):
        claim(x)
    strings(guide,"limits")
    # Every retained still needs a human/agent visual observation or an explicit disposition.
    covered_visual={i for s in steps for x in s.get("screen",[]) for i in x["refs"] if records[i]["kind"]=="V"}
    covered_visual.update(i for x in guide.get("endnotes",[]) for i in x["refs"] if records[i]["kind"]=="V")
    adopted=set(used)
    for x in objects(guide,"review"):
        ids=strings(x,"ids",True)
        if set(ids)-records.keys() or not plain(x.get("reason")):
            raise ValueError("证据复核缺少理由或编号有误")
        if x.get("type") not in {"重复","寒暄或广告","与工序无关的画面","无法辨认"}:
            raise ValueError("遗漏项必须说明可核查的处置类型")
        if x["type"]=="重复" and x.get("same_as") not in adopted:
            raise ValueError("重复项必须指向正文已采用的证据")
        if x["type"]=="无法辨认" and not guide.get("limits"):
            raise ValueError("无法辨认的内容应在读者可见的限制中说明")
        if set(ids) & used:
            raise ValueError("同一证据同时被采用和排除")
        covered_visual.update(ids); used.update(ids); substantive.update(ids)
    missing=records.keys()-used
    if missing:
        raise ValueError("尚有证据未被采用或说明："+", ".join(sorted(missing)[:10]))
    unseen={i for i,r in records.items() if r["kind"]=="V"}-covered_visual
    if unseen:
        raise ValueError("画面缺实际观察或复核说明："+", ".join(sorted(unseen)[:10]))
    loose={i for i,r in records.items() if r["kind"] in {"A","S","D"}}-substantive
    if loose:
        raise ValueError("口播、字幕或文稿只有步骤总引用，缺少对应正文或复核："+", ".join(sorted(loose)[:10]))
    return records


def clock(sec):
    s=int(sec)
    return (f"{s//3600}:{s//60%60:02d}:{s%60:02d}" if s>=3600 else f"{s//60:02d}:{s%60:02d}")+(f".{round(sec%1*1000):03d}".rstrip("0") if sec%1>0.0001 else "")


def source_label(row):
    kind={"V":"画面","A":"口播","S":"字幕","D":"文稿"}[row["kind"]]
    pos=row.get("location") or clock(row.get("t",0))
    return f"{kind} {pos}"+(f" · {row['track']}" if row.get("track") else "")


def page(title,body):
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+h(title)+'</title><style>'+CSS+'</style><main>'+body+'</main></html>'


def md_safe(s):
    return re.sub(r'([\\\x60*_#<>\[\]|])',r'\\\1',str(s))


def display_title(title,number):
    return re.sub(rf"^(?:(?:EP|P)0*{number}|0*{number})[ .、_-]+(?=\S)", "", title, flags=re.I) or title


def render(ep, d, g, single=False):
    from guide_copy import action_text, opening_claims

    number = ep["number"]
    anchor = f"e{number}"
    title = display_title(d["title"], number)
    records = validate(g, d)
    heading = title if single else f"第 {number:02d} 集　{title}"
    tag, subtag = ("h1", "h2") if single else ("h2", "h3")
    html = [f'<article class="chapter" id="{anchor}"><{tag} class="chapter-title">{h(heading)}</{tag}>']
    md = ([] if single else [f'<a id="{anchor}"></a>']) + [("# " if single else "## ") + md_safe(heading)]
    md_sources = []
    steps = g["steps"]

    def txt(value):
        return h(value).replace("\n", "<br>")

    def paragraph(value, style=""):
        html.append(f'<p class="{style}">{txt(value)}</p>')
        md.append(md_safe(value))

    def section_title(value):
        html.append(f"<{subtag}>{txt(value)}</{subtag}>")
        md.append(("## " if single else "### ") + md_safe(value))

    def info(label, value, style=""):
        html.append(f'<p class="{style}"><b>{h(label)}</b>　{txt(value)}</p>')
        md.append(f"**{md_safe(label)}**　{md_safe(value)}")

    def source_notes(section, notes):
        if not notes:
            return
        rows = []
        for label, ids in notes:
            positions = "、".join(dict.fromkeys(source_label(records[key]) for key in ids))
            rows.append(f"{label}　{positions}")
        html.append('<details class="review"><summary>核对出处</summary><ul>' +
                    "".join(f"<li>{txt(row)}</li>" for row in rows) + "</ul></details>")
        md_sources.append("**" + md_safe(section) + "**\n\n" +
                          "\n".join("- " + md_safe(row) for row in rows))

    def claims(items, notes, style=""):
        for claim in items:
            value = claim["text"]
            paragraph(value, style)
            label = value if len(value) <= 36 else value[:36] + "…"
            notes.append((label, claim["refs"]))

    def branch_text(branch):
        target = branch["to"]
        label = f'第 {target} 步「{steps[target - 1]["title"]}」'
        condition = branch["when"]
        href = f"#{anchor}-s{target}"
        return (f'若{txt(condition)}，转到<a href="{href}">{txt(label)}</a>。',
                f"若{md_safe(condition)}，转到[{md_safe(label)}]({href})。")

    opening_notes = []
    claims(opening_claims(g), opening_notes, "lead")
    if g["context"] != g["goal"]:
        paragraph(g["context"])
    info("完成目标", g["goal"])
    opening_notes.append(("背景", g["context_refs"]))
    missing = [*d["gaps"], *g.get("limits", [])]
    if missing:
        info("素材缺口", "　".join(missing), "gap")
    source_notes("导语与背景", opening_notes)

    html.append(f'<details class="route-nav"><summary>步骤导航与路线图（{len(steps)} 步）</summary>'
                '<nav aria-label="本集步骤"><ol>')
    md.append(f"[步骤导航](#{anchor}-route) · [查看步骤图](EP{number:02d}-route.svg)")
    md_route = []
    for i, step in enumerate(steps, 1):
        html.append(f'<li><a href="#{anchor}-s{i}">{txt(step["title"])}</a>'
                    f'<p>完成标志　{txt(step["checkpoint"])}</p>')
        md_route.append(f'{i}. [{md_safe(step["title"])}](#{anchor}-s{i})　{md_safe(step["checkpoint"])}')
        for branch in step.get("branches", []):
            html_branch, md_branch = branch_text(branch)
            html.append(f'<p class="branch">{html_branch}</p>')
            md_route.append("   - " + md_branch)
        html.append("</li>")
    inline_map = route(dict(ep, title=title), g, records, inline=True)
    html.append('</ol></nav><details class="diagram"><summary>查看步骤图</summary>' +
                inline_map + '</details></details>')

    for i, step in enumerate(steps, 1):
        step_title = step["title"]
        html.append(f'<section class="step" id="{anchor}-s{i}"><{subtag}>'
                    f'<span class="no">{i:02d}</span>{txt(step_title)}</{subtag}>')
        md.append(f'<a id="{anchor}-s{i}"></a>\n\n' + ("## " if single else "### ") +
                  f"{i:02d}　{md_safe(step_title)}")
        notes = []
        html.append("<ol>")
        action_lines = []
        for j, action in enumerate(step["actions"], 1):
            value = action_text(action)
            html.append(f"<li>{txt(value)}</li>")
            action_lines.append(f"{j}. " + md_safe(value))
            if isinstance(action, dict):
                notes.append((f"动作 {j}", action["refs"]))
        html.append("</ol>")
        md.append("\n".join(action_lines))
        if step.get("conditions"):
            html.append("<h4>适用条件与例外</h4>")
            md.append("**适用条件与例外**")
            claims(step["conditions"], notes)
        if step.get("example"):
            info("可以这样说（编辑示例）", step["example"])
        info("完成标志", step["checkpoint"], "check")
        for branch in step.get("branches", []):
            html_branch, md_branch = branch_text(branch)
            html.append(f'<p class="branch">{html_branch}</p>')
            md.append(md_branch)
        for key, label in (("spoken", "讲者与字幕"), ("screen", "画面细节")):
            if step.get(key):
                if key == "spoken":
                    kinds = {records[r]["kind"] for claim in step[key] for r in claim["refs"]}
                    if "A" not in kinds:
                        label = "字幕"
                    elif "S" not in kinds:
                        label = "讲者口播"
                html.append(f"<h4>{label}</h4>")
                md.append("**" + label + "**")
                claims(step[key], notes)
        notes.append(("本步依据", step["refs"]))
        source_notes(f"第 {i} 步　{step_title}", notes)
        html.append("</section>")

    for key, label in (("principles", "这套做法怎样复用"), ("endnotes", "原素材的补充与片尾清单")):
        if g.get(key):
            section_title(label)
            notes = []
            claims(g[key], notes)
            source_notes(label, notes)
    if g.get("readaloud"):
        section_title("编辑后的朗读稿")
        paragraph(g["readaloud"])
    if d.get("notices"):
        html.append("<details><summary>素材核对记录</summary><ul>" +
                    "".join("<li>" + txt(n) + "</li>" for n in d["notices"]) + "</ul></details>")
        md.append("素材核对记录\n\n" + "\n".join("- " + md_safe(n) for n in d["notices"]))

    origin = d["source"]
    if as_web(origin):
        html.append(f'<p class="src"><a href="{h(origin, quote=True)}">打开原素材</a></p>')
        destination = origin.replace("<", "%3C").replace(">", "%3E").replace("\n", "%0A")
        md.append(f"[打开原素材](<{destination}>)")
    else:
        paragraph("素材来源 · " + Path(origin).name, "src")
    md.append(f'<a id="{anchor}-route"></a>\n\n' + ("## " if single else "### ") + "步骤导航")
    md.append("\n".join(md_route))
    md.append("<details><summary>核对出处</summary>")
    md.extend(md_sources)
    md.append("</details>")
    html.append("</article>")
    return "\n".join(html), "\n\n".join(md), route(dict(ep, title=title), g, records)


def as_web(s):
    return s.startswith(("http://","https://"))


def read_chapter_file(path, label):
    try:
        item = read(path)
    except FileNotFoundError:
        raise ValueError(f"缺少本集{label}文件") from None
    except ValueError as exc:
        raise ValueError(f"本集{label}文件无法解析：{exc}") from exc
    if not isinstance(item, dict):
        raise ValueError(f"本集{label}文件须为 JSON 对象")
    return item


def publication_gaps(ep, data):
    gaps = list(dict.fromkeys(strings(ep, "gaps") + strings(data, "gaps")))
    if ep["state"] == "partial" and not gaps:
        gaps.append("本集仅完成部分素材采集。")
    missing = [row["id"] for row in objects(data, "records", True)
               if row.get("image") and not Path(row["image"]).is_file()]
    if missing:
        gaps.append("以下证据的原图缺失，请重新采集并核对：" + "、".join(missing))
    return gaps


def build(root):
    series=read(root/"series.json")
    dest=root/"manual"
    dest.mkdir(exist_ok=True)
    html,md,toc,index=[],[],[],[]
    single = len(series["episodes"]) == 1
    issues=[]; count=0
    for ep in series["episodes"]:
        num=ep["number"]; anchor=f"e{num}"
        title=display_title(ep.get("title") or ep["source"],num)
        try:
            if ep["state"] in {"failed","pending"}:
                raise ValueError("；".join(ep.get("gaps") or ["采集未完成"]))
            data=read_chapter_file(ep["evidence"], "证据")
            g=read_chapter_file(ep["guide"], "指南")
            data["gaps"] = publication_gaps(ep, data)
            chapter,markdown,diagram=render(ep,data,g,single=single)
            atomic(dest/f"EP{num:02d}-route.svg",diagram.encode())
            status="有素材缺口" if data["gaps"] or g.get("limits") else "已编校"
            if data["gaps"] or g.get("limits"):
                issues.append(f"第 {num} 集 · {status}")
            count+=1
        except (OSError,KeyError,TypeError,ValueError) as exc:
            msg=str(exc)
            (dest/f"EP{num:02d}-route.svg").unlink(missing_ok=True)
            status="待完成"; issues.append(f"第 {num} 集 · {msg}")
            heading = title if single else f"第 {num:02d} 集　{title}"
            tag = "h1" if single else "h2"
            chapter = (f'<article class="chapter" id="{anchor}"><{tag} class="chapter-title">{h(heading)}</{tag}>'
                       f'<p class="gap">待完成 · {h(msg)}</p></article>')
            markdown = ("# " if single else f'<a id="{anchor}"></a>\n\n## ') + md_safe(heading) + "\n\n待完成 · " + md_safe(msg)
        back = "" if single else '<footer><a href="handbook.html#contents">返回分集目录</a></footer>'
        md_back = "" if single else "\n\n[返回分集目录](handbook.md)"
        atomic(dest/f"EP{num:02d}.html", page(title,chapter+back).encode())
        atomic(dest/f"EP{num:02d}.md",(markdown+md_back+"\n").encode())
        toc.append(f'<li><a href="EP{num:02d}.html"><span class="no">{num:02d}</span>{h(title)}</a> '
                   f'<small>· {h(status)}</small><a class="in-book" href="#{anchor}">在本页阅读</a></li>')
        index.append(f'- [第 {num:02d} 集　{md_safe(title)}](EP{num:02d}.md) · {status} · [在本页阅读](#{anchor})')
        html.append(chapter); md.append(markdown)
    title=series["name"]; total=len(toc)
    if not single:
        summary=f"共 {total} 集 · 已编排 {count} 集"+(" · 含待核对内容" if issues else "")
        cover = (f'<header class="cover"><h1>{h(title)}</h1><p>{h(summary)}</p></header>'
                 f'<nav id="contents" aria-label="分集目录"><h2>分集目录</h2><ul class="toc">{"".join(toc)}</ul></nav>')
        html.insert(0, cover)
        md.insert(0, "# " + md_safe(title) + "\n\n" + summary + "\n\n## 分集目录\n\n" + "\n".join(index))
    page_title = display_title(series["episodes"][0].get("title") or series["episodes"][0]["source"], 1) if single else title
    atomic(dest/"handbook.html",page(page_title,"\n".join(html)).encode())
    atomic(dest/"handbook.md",("\n\n".join(md)+"\n").encode())
    for old in dest.glob("EP*.*"):
        match=re.fullmatch(r"EP(\d+)(?:-route\.svg|\.md|\.html)",old.name)
        if match and int(match[1])>total:
            old.unlink()
    print(str(dest/"handbook.html"))
    for msg in issues:
        print(msg)
    return 2 if issues else 0

