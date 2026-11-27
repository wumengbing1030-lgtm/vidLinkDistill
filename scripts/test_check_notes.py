#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_notes.js 闸门击穿测试：证明每条规则真会拦。

用法（任意目录执行）：
    python scripts/test_check_notes.py

为什么要有这个文件：
    SKILL.md 里的 10 条质量红线是「我参数调对了」，属于声称；
    本测试是「我扫了，真会拦」，属于证明。
    对每条 error 规则造一个最小坏 notes.json，断言闸门返回 exit 2
    且错误信息命中预期关键词；另有一份干净样例必须 PASS（防误杀）。

不联网、不碰真实 work 目录：临时文件写在系统临时目录，跑完自动清理。
修改 check_notes.js 的任何规则后，先跑这个；击穿失败说明规则被改坏。
"""
import copy
import json
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "scripts" / "check_notes.js"

PASS = 0
FAIL = 0


def item(n):
    minute, second = divmod(n * 5, 60)
    return {
        "ts": f"{minute}:{second:02d}",
        "text": f"第{n}个知识点讲的是盐分对人体健康的重要作用，长期缺盐会让人浑身没劲。",
        "plain": "这一条说的是身体离不开盐这种矿物质，如果长期不吃盐，人就会觉得没有力气。",
        "title": f"要点{n}",
        "mark": "⭐",
        "conf": "✅",
        "src": "音频",
    }


def topic(i):
    return {
        "title": f"主题{i}",
        "range": f"{i}:00-{i}:30",
        "summary": f"这一段讲的是第{i}个方面的盐分知识，包括人体需求和缺乏之后的身体表现。",
        "items": [item(i * 3 + 1), item(i * 3 + 2), item(i * 3 + 3)],
    }


def base():
    return {
        "title": "盐分知识笔记",
        "tldr": "这是一份关于盐分对人体作用的视频笔记，分四个主题讲清楚身体为什么需要盐以及缺盐的后果。",
        "coverage": {"audio": True},
        "duration": "20:00",
        "topics": [topic(1), topic(2), topic(3), topic(4)],
        "ads": [],
    }


def first(n):
    return n["topics"][0]["items"][0]


def run_gate(notes, tmp):
    f = Path(tmp) / f"case-{uuid.uuid4().hex}.json"
    f.write_text(json.dumps(notes, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run(
        ["node", str(GATE), str(f), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    try:
        report = json.loads(r.stdout)
    except Exception:
        report = None
    return r.returncode, report


def ok(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ✓ " + name)
    else:
        FAIL += 1
        print("  ✗ " + name + (" → " + detail if detail else ""))


def breach(name, mutate, keyword, tmp):
    notes = copy.deepcopy(base())
    mutate(notes)
    rc, report = run_gate(notes, tmp)
    errs = (report or {}).get("errors", [])
    hit = rc == 2 and any(keyword in e for e in errs)
    ok(name, hit, f"rc={rc} errors={errs[:3]}")


def main():
    print("=" * 58)
    print("  check_notes.js 闸门击穿测试")
    print("=" * 58)
    with tempfile.TemporaryDirectory(prefix="vidlink-gate-") as tmp:
        rc, report = run_gate(base(), tmp)
        ok("干净样例必须 PASS（防误杀）",
           rc == 0 and bool(report) and report.get("ok") is True,
           f"rc={rc} errors={(report or {}).get('errors')}")

        print("\n[顶层字段]")
        breach("缺 title 被拦", lambda n: n.pop("title"), "缺 title", tmp)
        breach("缺 tldr 被拦", lambda n: n.pop("tldr"), "缺 tldr", tmp)

        print("\n[主题]")
        breach("topics 为空被拦", lambda n: n.update(topics=[]), "topics 为空", tmp)
        breach("主题 >10 被拦",
               lambda n: n.update(topics=[topic(i + 1) for i in range(11)]), "超过 10", tmp)
        breach("主题缺 title 被拦", lambda n: n["topics"][0].pop("title"), "主题 1 缺 title", tmp)
        breach("主题缺 range 被拦", lambda n: n["topics"][0].pop("range"), "主题 1 缺 range", tmp)
        breach("range 格式错误被拦",
               lambda n: n["topics"][0].update(range="不是时间戳"), "range 格式错误", tmp)
        breach("主题缺 summary 被拦",
               lambda n: n["topics"][0].pop("summary"), "主题 1 缺 summary", tmp)
        breach("主题无知识点被拦",
               lambda n: n["topics"][0].update(items=[]), "主题 1 没有知识点", tmp)

        print("\n[时间戳]")
        breach("时间戳格式错误被拦",
               lambda n: first(n).update(ts="不是时间戳"), "时间戳格式错误", tmp)
        breach("时间戳超出时长被拦",
               lambda n: first(n).update(ts="99:00"), "超出视频时长", tmp)

        print("\n[原话 text]")
        breach("缺原话被拦", lambda n: first(n).pop("text"), "缺原话", tmp)
        breach("原话过短被拦", lambda n: first(n).update(text="太短了"), "不成句", tmp)
        breach("原话超 240 字被拦",
               lambda n: first(n).update(text="长" * 241), "超过 240", tmp)

        print("\n[简易理解 plain]")
        breach("缺简易理解被拦", lambda n: first(n).pop("plain"), "缺简易理解", tmp)
        breach("简易理解过短被拦", lambda n: first(n).update(plain="太短"), "没讲明白", tmp)
        breach("简易理解超 160 字被拦",
               lambda n: first(n).update(plain="长" * 161), "超过 160", tmp)
        breach("含黑话被拦",
               lambda n: first(n).update(
                   plain="这个赋能抓手可以帮助项目落地形成闭环，值得大家学习借鉴一下。"),
               "黑话", tmp)
        breach("与原话重合度过高被拦",
               lambda n: first(n).update(plain=first(n)["text"]), "重合度", tmp)
        breach("凭空数字被拦",
               lambda n: first(n).update(
                   plain="这一条说身体需要盐这种矿物质，长期不吃会让人没力气，效率提升 2 倍。"),
               "没有的数字", tmp)

        print("\n[小标题]")
        breach("缺小标题被拦", lambda n: first(n).pop("title"), "缺小标题", tmp)
        breach("小标题过短被拦", lambda n: first(n).update(title="A"), "无法识别", tmp)
        breach("小标题超 20 字被拦",
               lambda n: first(n).update(title="长" * 21), "超过 20", tmp)
        breach("同主题小标题重复被拦",
               lambda n: n["topics"][0]["items"][1].update(
                   title=n["topics"][0]["items"][0]["title"]),
               "小标题与同主题内其他条目重复", tmp)

        print("\n[枚举字段]")
        breach("mark 非法被拦", lambda n: first(n).update(mark="X"), "mark 非法", tmp)
        breach("conf 非法被拦", lambda n: first(n).update(conf="X"), "conf 非法", tmp)
        breach("src 非法被拦", lambda n: first(n).update(src="X"), "src 只能是", tmp)

        print("\n[重复与覆盖]")
        breach("同主题条目重复被拦",
               lambda n: n["topics"][0]["items"][1].update(
                   text=n["topics"][0]["items"][0]["text"]),
               "与同主题内其他条目重复", tmp)
        breach("长视频知识点过少被拦",
               lambda n: [t.update(items=[t["items"][0]]) for t in n["topics"]],
               "不该这么少", tmp)
        breach("ads 缺 t0/t1 被拦",
               lambda n: n.update(ads=[{"t0": 1}]), "ads 项缺 t0/t1", tmp)

    print("\n" + "=" * 58)
    print(f"  结果：通过 {PASS} 项，失败 {FAIL} 项")
    if FAIL:
        print("  闸门击穿测试失败：先修 check_notes.js，不要写笔记。")
    print("=" * 58)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
