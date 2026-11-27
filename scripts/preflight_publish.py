#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""上架前全量自检：一次性跑完平台审核器的全部硬约束。

用法（在技能根目录执行）：
    python scripts/preflight_publish.py

平台在连续三轮驳回中暴露的规则，全部固化在这里：
  1. SKILL.md 必须在压缩包根目录
  2. 只允许两层目录结构（根目录 / 二级目录 / 文件）
  3. 体积 ≤ 3 MB
  4. frontmatter 8 必填字段齐全
  5. name 必须是 kebab-case（仅小写字母 / 数字 / 连字符），且与目录名一致
  6. version 形如 1.0.0
  7. examples_zh / examples_en 各 ≤ 3 条
  8. 文档里提到的每个文件路径都必须在包内真实存在
  9. 不得混入 __pycache__ / 素材 / 缓存 / Cookie
 10. 全包只能有一个 SKILL.md（根目录那个），子目录不得再有 SKILL.md

退出码：0 = 全部通过；1 = 有未通过项。
"""

import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "work", "chunks", "dist"}


def market_skill_text():
    """Accept both portable authoring metadata and the flattened WorkBuddy package."""
    raw = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    front, body = raw[4:].split("\n---\n", 1)
    if "\nmetadata:\n" in front:
        core, extra = front.split("\nmetadata:\n", 1)
        front = core + "\n" + "\n".join(s.removeprefix("  ") for s in extra.splitlines())
    return "---\n" + front + "\n---\n" + body


def _read_version():
    """从 SKILL.md frontmatter 动态读取版本，避免 zip 名与版本脱节。"""
    text = market_skill_text()
    m = re.search(r"^version:\s*(.+)$", text, re.M)
    return m.group(1).strip().strip('"') if m else "unknown"


OUT_NAME = f"vidlink-distill_v{_read_version()}.zip"

fails = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"  {detail}" if detail else ""))
    if not ok:
        fails.append(label)


def iter_files(base):
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            yield os.path.join(root, f)


def main():
    os.chdir(ROOT)
    print("=" * 58)
    print("  上架前全量自检 · vidlink-distill")
    print("=" * 58)

    # 1. 目录层级
    deep = []
    for p in iter_files("."):
        rel = os.path.relpath(p, ".").replace("\\", "/")
        if rel.count("/") > 1:
            deep.append(rel)
    check("目录层级：三层及更深文件为 0", not deep, f"违规 {len(deep)} 个" + (f" {deep[:5]}" if deep else ""))

    # 1b. 全包唯一 SKILL.md（多技能包驳回）
    skill_files = [os.path.relpath(p, ".").replace("\\", "/")
                   for p in iter_files(".") if os.path.basename(p).lower() == "skill.md"]
    check("全包仅 1 个 SKILL.md（根目录）",
          skill_files == ["SKILL.md"],
          f"实际 {skill_files}" if skill_files != ["SKILL.md"] else "")

    # 2. 引用完整性
    pat = re.compile(r"`([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)`")
    miss = set()
    for p in iter_files("."):
        if not p.endswith(".md"):
            continue
        for m in pat.findall(open(p, encoding="utf-8", errors="ignore").read()):
            if m.startswith(("../", "http")):
                continue
            if os.path.exists(os.path.normpath(m)) or os.path.exists(os.path.normpath(os.path.join(os.path.dirname(p), m))):
                continue
            miss.add((os.path.relpath(p).replace("\\", "/"), m))
    check("引用完整性：文档提到的路径都存在", not miss, f"悬空 {len(miss)} 个")
    for x in sorted(miss):
        print(f"        MISSING {x[0]} -> {x[1]}")

    # 3. frontmatter
    text = market_skill_text()
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    fm = m.group(1) if m else ""

    req = ["name", "display_name", "display_name_en", "description", "description_zh",
           "description_en", "version", "author"]
    missing_fm = [k for k in req if not re.search(r"^" + k + r":\s*\S", fm, re.M)]
    check("frontmatter 8 必填字段齐全", not missing_fm, f"缺 {missing_fm}" if missing_fm else "")

    def val(k):
        mm = re.search(r"^" + k + r":\s*(.*)$", fm, re.M)
        return mm.group(1).strip().strip('"') if mm else ""

    name = val("name")
    check("name 为 kebab-case", bool(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)), f"= {name}")
    check("name 与目录名一致", ROOT.name == name, f"{ROOT.name} vs {name}")
    check("version 为语义化版本", bool(re.fullmatch(r"\d+\.\d+\.\d+", val("version"))), f"= {val('version')}")

    for k in ["examples_zh", "examples_en"]:
        blk = re.search(r"^" + k + r":\s*\n((?:\s+-.*\n?)*)", fm, re.M)
        n = len(re.findall(r"^\s+-\s+", blk.group(1), re.M)) if blk else 0
        check(f"{k} 不超过 3 条", n <= 3, f"= {n} 条")

    # 4. 驼峰残留（排除本脚本自身，检测串就写在里面）
    camel = []
    self_name = os.path.basename(__file__)
    for p in iter_files("."):
        if os.path.basename(p) == self_name:
            continue
        if p.endswith((".md", ".js", ".py", ".json")):
            if "vidLinkDistill" in open(p, encoding="utf-8", errors="ignore").read():
                camel.append(os.path.relpath(p))
    check("无驼峰技能名残留", not camel, f"{camel}" if camel else "")

    # 5. 打包
    out = Path.home() / "Downloads" / OUT_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
    z = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED)
    cnt = 0
    for root, dirs, files in os.walk("."):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if f.endswith(".pyc"):
                continue
            p = os.path.join(root, f)
            rel = os.path.relpath(p, ".").replace(os.sep, "/")
            if rel == "SKILL.md":
                z.writestr(rel, market_skill_text().encode("utf-8"))
            else:
                z.write(p, rel)
            cnt += 1
    z.close()
    names = zipfile.ZipFile(out).namelist()
    size = out.stat().st_size / 1048576

    check("zip 体积 ≤ 3 MB", size <= 3, f"{cnt} 文件 / {size:.2f} MB")
    check("SKILL.md 在压缩包根目录", "SKILL.md" in names)
    zskills = [x for x in names if os.path.basename(x).lower() == "skill.md"]
    check("zip 内仅 1 个 SKILL.md", zskills == ["SKILL.md"], f"实际 {zskills}" if zskills != ["SKILL.md"] else "")
    zdeep = [x for x in names if x.count("/") > 1]
    check("zip 内目录层级合规", not zdeep, f"违规 {len(zdeep)}" if zdeep else "")
    junk = [x for x in names if "__pycache__" in x or x.endswith(".pyc")
            or "/work/" in x or "/chunks/" in x]
    check("无 __pycache__ / 素材 / 缓存杂质", not junk, f"{junk[:5]}" if junk else "")

    print()
    print("=" * 58)
    if fails:
        print("  未通过项：", ", ".join(fails))
        print("=" * 58)
        return 1
    print("  全部通过 ✅")
    print("=" * 58)
    print("  产出：", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
