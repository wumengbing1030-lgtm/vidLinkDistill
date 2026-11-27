#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键发布通道：自检 + 打包 + Git 提交（可选打 tag / push）。

用法（任意目录执行均可，脚本自动定位到 skill 根目录）：
    python scripts/publish.py
    python scripts/publish.py -m "新增闸门击穿测试"
    python scripts/publish.py -m "..." --tag
    python scripts/publish.py -m "..." --tag --push
    python scripts/publish.py --no-preflight        # 跳过自检（不推荐）

默认行为：跑完自检与本地 commit 就停，**不打 tag、不 push、不上架**。
前置条件：skill 根目录已 git init 且已设置 origin。

产出：
  - ~/Downloads/vidlink-distill_v<version>.zip   （WorkBuddy 上架包）
  - 本地 git commit（必要时 v<version> tag）
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_MD = ROOT / "SKILL.md"
PREFLIGHT = ROOT / "scripts" / "preflight_publish.py"


def run(cmd, check=True, capture=False):
    print(f"$ {' '.join(str(x) for x in cmd)}")
    r = subprocess.run(
        [str(x) for x in cmd], cwd=ROOT,
        text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if check and r.returncode != 0:
        sys.exit(r.returncode)
    return r


def read_version():
    text = SKILL_MD.read_text(encoding="utf-8")
    m = re.search(r"^ *version:\s*(.+)$", text, re.M)
    if not m:
        sys.exit("SKILL.md 缺少 version 字段")
    return m.group(1).strip().strip('"')


def main():
    ap = argparse.ArgumentParser(description="一键发布万链凝识")
    ap.add_argument("-m", "--message", default="", help="提交说明（可选）")
    ap.add_argument("--tag", action="store_true", help="打 v<version> tag")
    ap.add_argument("--push", action="store_true", help="push 到 origin（建议同时加 --tag）")
    ap.add_argument("--no-preflight", action="store_true", help="跳过上架自检（不推荐）")
    args = ap.parse_args()

    version = read_version()
    print("=" * 58)
    print(f"  发布通道 · vidlink-distill v{version}")
    print("=" * 58)

    if not (ROOT / ".git").exists():
        sys.exit("未初始化 Git 仓库，请先在 skill 根目录执行 git init")

    if not args.no_preflight:
        print("\n[1/3] 上架自检 + 打包")
        r = run([sys.executable, str(PREFLIGHT)], check=False)
        if r.returncode != 0:
            sys.exit("自检未通过，已中止。修完再发布。")
    else:
        print("\n[1/3] 跳过自检（--no-preflight）")

    print("\n[2/3] Git 提交")
    run(["git", "add", "-A"])
    staged = run(["git", "diff", "--cached", "--name-only"], check=False, capture=True).stdout.strip()
    if not staged:
        print("没有待提交的变更，跳过 commit。")
    else:
        if args.message.strip():
            msg = f"chore: release v{version} - {args.message.strip()}"
        else:
            msg = f"chore: release v{version}"
        run(["git", "commit", "-m", msg])

    print("\n[3/3] 可选：tag / push")
    if args.tag:
        tag = f"v{version}"
        exists = run(["git", "tag", "-l", tag], check=False, capture=True).stdout.strip()
        if exists:
            print(f"tag {tag} 已存在，跳过。")
        else:
            run(["git", "tag", "-a", tag, "-m", f"v{version} 发布"])
    else:
        print("未指定 --tag，跳过打 tag。")

    if args.push:
        run(["git", "push", "-u", "origin", "HEAD"])
        if args.tag:
            run(["git", "push", "origin", f"v{version}"])
    else:
        print("未指定 --push，未推送到 GitHub。")

    print("\n" + "=" * 58)
    print("  下一步：")
    print(f"  1) GitHub：确认无误后加 --tag --push 重跑本脚本")
    print(f"  2) WorkBuddy：上传 ~/Downloads/vidlink-distill_v{version}.zip 上架")
    print("=" * 58)


if __name__ == "__main__":
    main()
