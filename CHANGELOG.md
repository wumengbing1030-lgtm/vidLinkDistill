# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [SemVer](https://semver.org/).

## [2.2.0] — 完整技能提交包

- 单集打开即见讲者的判断或第一步操作，聊天正文、分集手册与步骤图使用同一份编校稿。
- 可读取内嵌文字字幕，将延迟开始的音轨对回画面；证据图缺失或单集草稿损坏会显示具体缺口。
- 包含 2.1 版的短讲字幕速览、口播与画面并行核对，以及 2.2 版的联系表复用和专家复核流程。
- 从完整 ZIP 即可安装，适用于首次安装和提交新版。

## [2.0.0] — 逐集操作说明书

- 新的 guide.py 流程分别保存口播、字幕、关键画面与附件，支持局部加密核图和逐项来源复核。
- 一个合集生成自包含的 HTML 总手册、Markdown 合订本以及每集独立的步骤图与操作指南。
- 新增有界并行、按内容和参数复用的独立缓存、原子写入、跨进程锁、失败分集保留以及断点续跑。
- 保留原有知识点笔记、资料库接口和旧版校验器。

## [Unreleased] — 上下游链路建议落地（候选，待发版）

### Added
- `SKILL.md` 输入要求：新增「上游时间戳粒度契约」——说明 diarization / `auto` 转写只保证段级时间戳，阶段 3 只抄真实锚点、不自行拆句，逐句/逐词需求先确认上游粒度。
- `SKILL.md` 阶段 5：新增入库前守卫（每次调用检查目标分组/骨架存在）、守卫失败分支（立即停止 + 明确告知，禁止换分组或谎称已入库）、入库后回写索引（合集/系列同步更新 index.md）。

### Notes
- 来源：`pipeline-vidlink-adopted.md` 的 4 条可追溯建议（上游 audio-transcriber 1 条；下游 scholar-llm-wiki / pin-llm-wiki / chubbyskills 3 条），矩阵机器校验 4/4 PASS。
- 采纳 4/13；其余 9 条是转写工具自身参数或超出本技能边界，不采纳。
- 验收：结构 8/8、闸门击穿 31/31、触发命中率 100% 持平；WorkBuddy 评分 65.5 → 67.5（安全边界 4→6）；GitHub 72 持平；7 维打分 57 持平（语义改动，启发式未捕捉，不虚报）。

## [1.4.5] — 2026-11-21

### Added
- `scripts/test_check_notes.py`：闸门击穿测试（31 项）。以 1 份干净样例 + 30 个坏用例逐条证明 `check_notes.js` 的 error 规则真会拦截；修改闸门规则后必须先跑通 31 项才写笔记。

### Changed
- `version` → `1.4.5`
- `description` / `description_zh`：主体措辞压缩（251 → 185 字），10 个触发词与「不适用于」全部保留；19 条命中率测试改前/改后均 100%，四项硬门槛通过。
- `SKILL.md` 阶段 4：新增「声称 vs 证明」说明——闸门参数是声称，击穿用例是证明。
- `SKILL.md` 使命章节：新增主创者 / 使用者双模式定位，明确本技能走主创者模式。
- 随包资源表新增 `scripts/test_check_notes.py`、`scripts/publish.py`。

## [1.4.4] — 2026-11-19

### Fixed
- **修复「资产包内检测到 2 个 SKILL.md，疑似多技能包」驳回**（v1.4.3 被平台驳回：资产包内只能有一个技能入口）：
  - 资料库通道的说明文档从 `library/` 目录迁出，改写为普通参考文档 `references/library-channel.md`，并去掉其 frontmatter（它原本带 `name` 字段，会被审核器识别为第二个技能入口）
  - 删除空的 `library/` 目录，全包现在**只有根目录一个 `SKILL.md`**
  - 同步更新 `SKILL.md`、`CHANGELOG.md`、`CONTRIBUTING.md`、`docs/PUBLISH.md`、`references/runtime.md` 共 11 处引用，历史记录里的旧文件名改为纯文字叙述，避免悬空引用

### Changed
- `version` → `1.4.4`
- `docs/PUBLISH.md` 的打包规范表新增「单技能包」硬约束条目

### Added
- `scripts/preflight_publish.py` 新增 2 项检查：工作区「全包仅 1 个 SKILL.md（根目录）」与「zip 内仅 1 个 SKILL.md」

### Verified
- 全包 `SKILL.md` 数量 = 1（仅根目录）
- 目录层级违规数 = 0；悬空引用数 = 0
- `scripts/preflight_publish.py` 15 项全通过（退出码 0）

## [1.4.3] — 2026-11-19

### Fixed
- **修复「Skill 标识名（name）格式不正确」驳回**（v1.4.2 被平台驳回：`name` 仅支持小写字母、数字和连字符 kebab-case）：
  - frontmatter `name` 由驼峰写法改为 kebab-case 写法（`vidlink-distill`）
  - 技能目录名同步改为 `vidlink-distill`（`name` 必须与目录名一致）
  - zip 文件名前缀改为 `vidlink-distill_v1.4.3.zip`
  - 包内全部文档与脚本注释中的技能名引用统一替换为 kebab-case
  - 展示名保持不变：`display_name` = 万链凝识，`display_name_en` = VidLink Distill（展示名不受 kebab-case 限制）

### Changed
- `version` → `1.4.3`
- `docs/PUBLISH.md` 的名称规则从「建议」改为**强制**，并补记两次踩坑经历；同时写入打包规范表

### Added
- `scripts/preflight_publish.py` —— **上架前全量自检脚本**，把平台三轮驳回暴露的 13 条硬约束固化成一条命令：
  ```bash
  python scripts/preflight_publish.py
  ```
  覆盖目录层级、引用完整性、frontmatter 必填、kebab-case、name 与目录名一致、版本号、examples 条数、驼峰残留、体积、根目录 SKILL.md、杂质文件；全部通过则退出码 0 并产出 zip。

### Verified
- `name` 匹配 kebab-case 正则 `^[a-z0-9]+(-[a-z0-9]+)*`，长度 15
- frontmatter 8 必填齐全；`examples_zh` / `examples_en` 各 3 条
- 全库无驼峰写法残留
- 目录层级违规数 = 0；悬空引用数 = 0
- `scripts/preflight_publish.py` 13 项全通过（退出码 0）

## [1.4.2] — 2026-11-19

### Fixed
- **修复「目录层级超限」驳回**（v1.4.1 被平台驳回：Skill 包仅支持两级目录结构，根目录/二级目录/文件）：
  - `.github/` 拍平：CI 配置与两份 Issue 模板从各自的子目录提到 `.github/` 根下，文件名改为 `ci.yml`、`issue_bug.md`、`issue_feature.md`
  - library 技能改为**精简内置版**：`space_api.py`、`_common.py`、`api-manifest.json` 拍到根级，`workbuddy_ipc` 保留为二级目录单文件，library 目录下只保留一份说明文件记录能力清单与入库流程
  - 删除上游 library 的多层子树（文档脚本、示例、页面美化、归档等第三层目录），不再有第三层目录
- 全包文件深度收敛为**最多两层**，零违规文件

### Changed
- `version` → `1.4.2`
- 资料库通道说明文件重写：明确「精简内置版」定位，列出 5 项入库能力与使用流程，注明不含页面发布/多维表格/附件/协作评论
- `references/runtime.md` 第 3 节改为指向根级 `space_api.py` / `doc/create_doc.py` / `manage/create_folder.py`
- `README.md`、`CONTRIBUTING.md`、`docs/PUBLISH.md` 同步新目录结构，并写入「两层目录」硬约束说明

### Verified
- 全包文件深度检查：三层及更深文件数 = 0
- `python -m compileall -q scripts doc manage library` 通过
- `doc/create_doc.py --dry-run` 返回 `KS_DOC_CREATE_DRYRUN`（content=ok）
- `space_api.py --help` 正常列出可用 API

## [1.4.1] — 2026-11-19

### Fixed
- **补齐资产包缺失的 5 项必需资源**（首次提交 v1.4.0 被平台驳回「文件质量检测不通过：内置文件缺失」）：
  1. 内置资料库通道说明文档 —— 记录入库能力清单与流程，入库通道不再依赖外部安装
  2. `doc/create_doc.py` —— 入库：创建资料库文档（支持 `--dry-run`）
  3. `manage/create_folder.py` —— 入库：创建资料库分组
  4. `.github/` —— Issue 模板（Bug 报告 / 功能建议）+ GitHub Actions CI
  5. `CONTRIBUTING.md` —— 贡献指南与 10 条不可动摇的不变量清单
- 补入 `_common.py` 与 `workbuddy_ipc/`（上述入库脚本共用的通信层），使根级脚本可直接运行
- `references/runtime.md` 第 3 节改写为指向包内内置路径，消除悬空引用
- `SKILL.md` 新增「随包资源」清单表；阶段 5 交付步骤补注内置路径

### Verified
- `python -m compileall -q scripts doc manage library` 通过
- `doc/create_doc.py --dry-run` 实测返回 `KS_DOC_CREATE_DRYRUN`（content=ok）
- `manage/create_folder.py --help` 与 `space_api.py --help` 正常输出

## [1.4.0] — 2026-11-19

### Added
- 品牌更名：**万链凝识**（vidlink-distill），中文名突出「视频链接一键蒸馏」的定位
- `description` / `description_zh` / `description_en` 重写：补齐触发词（含「万链凝识」「一键蒸馏这个链接」），并明确写出**不适用范围**（一句话摘要 / 编译成可执行技能 / 下载二次分发）
- `category: productivity-tools` 字段，贴合平台分类体系
- `README_EN.md` 英文门面，GitHub 国际化读者可直接阅读
- `CHANGELOG.md`、`CONTRIBUTING.md`、GitHub Issue 模板（Bug / Feature）
- GitHub Actions CI：Python / Node 语法检查 + 打包结构自检（SKILL.md 在根、无 `__pycache__`、体积 ≤3 MB）
- 512×512 技能图标

### Changed
- `display_name` → `万链凝识`，`display_name_en` → `VidLink Distill`
- `version` → `1.4.0`
- 包名 / 目录名 / frontmatter `name` 统一为 `vidlink-distill`（另备小写包 `vidlink-distill` 供平台校验不通过时切换）
- README 顶部定位句改为「视频链接一键蒸馏」，强调输入是**链接**
- 仓库 `docs/PUBLISH.md` 补齐 WorkBuddy 市场「名称不能含空格/特殊字符」「免费资产不能转付费」两条实测规则

## [1.3.0]

### Added
- 每个知识点新增「小标题」（≤14 字，同主题内不重复），由质量闸门强制校验
- 内容地图表格追加「小标题」列；关键结论速览改为卡片
- 原话用淡粉底方框、简易理解用淡蓝底方框；思维导图大纲改为括号树（`◆` → `（1）` → `（1.1）`）

## [1.2.0]

### Added
- 批量模式 `kb-batch.js`：支持 `--url=` 自动展开分 P / 合集、`--urls=`、`--urls-file=`
- 整集总览 `out/<系列名>/index.md`：状态表 + 各集主题索引 + 跨集主线
- `--list`（只出清单与耗时预估）、`--index`（只重建总览）、`--max-minutes=`、`--force`

### Changed
- 批量模式默认 `--ocr=off`，画面识别改为按需开启

## [1.1.0]

### Added
- 站外链接通道：yt-dlp 通用解析（1,754 站点）
- 本地文件入口 `--file=` + 外挂字幕 `--sub=`
- 画面识别改为远程流式取帧，长视频不再整段下载
- 质量闸门 `check_notes.js`：数字归一化比较规则

## [1.0.0]

### Added
- 首版：B站链接采集（字幕 / 本地转写）+ 关键帧 OCR
- 阶段 0–5 流水线与断点续跑（`PIPELINE_STATE.md`）
- 三层验证（V1 跨段佐证 / V2 可迁移 / V3 非常识）+ `rejected.md` 审计
- 分层笔记输出（内容地图 / 主题 / 知识点 / 双版本表述）
