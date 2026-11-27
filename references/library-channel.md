> 本文件是万链凝识技能包的内部参考文档，描述随包分发的资料库入库通道。
> 它不是技能入口，不需要被加载；技能入口只有包根目录的 `SKILL.md` 一个。

# 资料库通道（内置精简版说明）

本文件描述的脚本是 **万链凝识 vidlink-distill 的运行依赖**，随包分发，用户无需另行安装任何东西。
它只覆盖「把笔记存进资料库」这一件事，完整版资料库能力（页面发布、数据库、多维表格、
附件管理、协作评论等）不在本包范围内。

## 能力清单

| 能力 | 入口 |
|---|---|
| 列出个人/团队空间 | `space_api.py space.workspace.list-user-spaces` |
| 列某空间的根目录/子目录 | `space_api.py space.workspace.list-node --space-id <id>` |
| 查节点类型与标题 | `space_api.py space.workspace.node-info --node-id <id>` |
| 创建分组（文件夹） | `manage/create_folder.py --title "<名称>" --space-id <id>` |
| 创建文档 | `doc/create_doc.py --title "<标题>" --space-id <id> --parent-id <id> --content-file <md>` |

## 使用流程（入库归档）

```bash
# 1. 取个人空间 spaceId
python space_api.py space.workspace.list-user-spaces

# 2. 看根目录有没有「视频文件蒸馏」文件夹
python space_api.py space.workspace.list-node --space-id <id>

# 3. 没有就建分组
python manage/create_folder.py --title "视频文件蒸馏" --space-id <id>

# 4. 先 dry-run 校验，再正式创建
python doc/create_doc.py --title "<视频标题>" --space-id <id> --parent-id <文件夹id> \
  --content-file work/<BV>_P<n>/notes.md --dry-run
python doc/create_doc.py --title "<视频标题>" --space-id <id> --parent-id <文件夹id> \
  --content-file work/<BV>_P<n>/notes.md
```

**所有命令都在技能根目录下执行**，路径均相对技能根目录。

## 坑位

- 列子目录的参数是 `--parent-node-id`，不是 `--parent-id`
- `notes.md` 是纯 Markdown 列表，可直接创建；一旦版式里加了 GFM 表格，改成「先建骨架再逐表插入」，否则大文档容易超时
- 脚本只提交 `markdown` 字段，**不要**把正文改写成 Paragraph / Callout / Table 等组件标签，脚本会拒绝提交
- 创建成功后 stdout 会输出 `KS_USER_REPLY`，原样转给用户

## 通信层

`space_api.py`、`doc/create_doc.py`、`manage/create_folder.py` 共用技能根目录下的
`_common.py` 与 `workbuddy_ipc/`，负责与 WorkBuddy 宿主通道通信与凭证注入。
脚本进程内不持有任何凭证。
