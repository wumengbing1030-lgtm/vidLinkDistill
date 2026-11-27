# 贡献指南 · 万链凝识 (vidlink-distill)

欢迎提 Issue 和 PR。这个项目只有一个人长期维护，所以**把复现步骤写清楚**比什么都重要。

## 一、这个技能在做什么

把一条视频链接（本地跑，视频不上传第三方）变成一份**手机端可读的分层知识笔记**：
带时间戳的口播 + 关键帧 OCR 画面文字（PPT / 板书 / 公式 / 表格）融合，剔除广告与口水词，
知识点分级编号，每条同时给「忠于原文的提炼」和「初中生能懂的通俗解读」，最后附思维导图大纲。

## 二、不可动摇的不变量

改代码前先看这一节。**违反其中任何一条的 PR 不会被合并。**

| # | 不变量 | 为什么 |
|---|---|---|
| 1 | **时间戳只能从 `digest.md` 抄，不许推算** | 编造的时间戳会让溯源失效，比没有时间戳更糟 |
| 2 | **素材里没有的信息一个字都不写** | 缺就标 `coverage.missing`，不许用常识补 |
| 3 | **简易理解不得与原话重合度 ≥ 85%** | 换词重排等于没解释，闸门会直接拦 |
| 4 | **简易理解不得出现原话里没有的数字** | 凭空造数字＝编造 |
| 5 | **简易理解不得丢掉原话里的关键数字** | 丢了＝不全面 |
| 6 | **黑话词（赋能/抓手/闭环/颗粒度/对齐/落地）不得出现在 `plain`** | 没翻译就是没写 |
| 7 | **音画冲突不判对错，双留 + `conflict: true`** | 讲者口误和画面字幕都可能错，替用户做判断是越权 |
| 8 | **广告/带货内容只标时段，不复述** | 复述等于二次分发 |
| 9 | **覆盖不完整（`truncated`）不得声称「全片」** | 必须显式说明覆盖区间 |
| 10 | **`work/`、`chunks/`、Cookie 文件绝不进仓库** | 几十 GB 素材和凭证泄露 |

## 三、开发环境

```bash
git clone https://github.com/<你的账号>/vidlink-distill.git
cd vidlink-distill

# Python 依赖（转写 / OCR / 媒体处理）
pip install -r requirements.txt

# Node ≥ 18，脚本零依赖，不需要 npm install
node --version
```

常驻服务（转写 8766 / OCR 8767）的启动方式见 `references/runtime.md`。

## 四、改动怎么提

1. **开分支**：`git checkout -b feat/xxx` 或 `git checkout -b fix/xxx`
2. **只改一件事**：一个 PR 只解决一个 Issue
3. **自检通过再推**：

   ```bash
   # Python 语法
   python -m compileall -q scripts doc manage library

   # Node 语法
   for f in scripts/*.js; do node --check "$f"; done

   # 入库脚本 dry-run
   python doc/create_doc.py --title "自检" --space-id test --content-file examples/notes.sample.md --dry-run

   # 笔记闸门（改到 notes 相关逻辑时必跑）
   node scripts/check_notes.js work/<BV>_P<n>/notes.json --digest=work/<BV>_P<n>/digest.md
   ```

4. **PR 描述里写清三件事**：
   - 改了什么、为什么
   - 怎么验证的（贴真实的 `notes.md` 片段，不要示意图）
   - 有没有碰到上面 10 条不变量中的任何一条

## 五、目录结构

```
vidlink-distill/
├── SKILL.md              # 技能主文件，agent 靠它决定何时加载
├── api-manifest.json     # 资料库 API 清单
├── space_api.py          # 调资料库空间 API
├── _common.py            # 入库脚本通信层
├── workbuddy_ipc/        # WorkBuddy 宿主通道客户端
├── scripts/              # 采集 / 闸门 / 渲染（Node + Python）
│   ├── kb.js             # 单条视频采集
│   ├── kb-batch.js       # 多P / 合集批量
│   ├── check_notes.js    # 硬闸门，退出码非 0 不许交付
│   ├── render.js         # 渲染 notes.md / notes.html
│   └── transcribe_daemon.py / ocr_daemon.py   # 常驻服务
├── references/           # 细则文档（notes-schema / runtime / library-channel）
├── examples/             # 真实输出样例
├── references/library-channel.md  # 内置资料库通道说明（能力清单与流程）
├── doc/create_doc.py     # 入库：创建资料库文档
├── manage/create_folder.py  # 入库：创建资料库分组
└── .github/              # Issue 模板 + CI
```

> **目录层级约束**：平台上架包只允许**两层目录**（根目录 / 二级目录 / 文件）。
> 新增文件时不要建第三层子目录，否则整包会被打回。
> 根目录文件过多时可拍平进二级目录，但要在本文档同步更新路径。

## 六、版本号

遵循 [SemVer](https://semver.org/lang/zh-CN/)：

- 修 bug → patch（`1.4.0` → `1.4.1`）
- 加功能但不破坏兼容 → minor（`1.4.0` → `1.5.0`）
- 破坏兼容 → major

改动同步写进 `CHANGELOG.md`。

## 七、许可

代码以 MIT 许可开源，见 [LICENSE](LICENSE)。

`references/library-channel.md` 与 `space_api.py`、`doc/create_doc.py`、`manage/create_folder.py`、`_common.py`、`workbuddy_ipc/`
是本项目的**运行依赖**（资料库入库通道），随包分发。

## 八、报 Issue 前的自检

- [ ] 是不是每次都复现？
- [ ] 换一条视频还复现吗？
- [ ] 有没有贴出 `digest.md` 片段（删掉 Cookie / 个人信息）？
- [ ] 有没有贴完整报错，而不是「报错了」？
