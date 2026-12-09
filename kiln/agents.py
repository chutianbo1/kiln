"""给 AI 看的说明书：AGENTS.md / llms.txt / SKILL.md / JSON Schema。

设计原则：短、结构化、命令可直接复制、失败信息可自解释。
再聪明的模型也不该为了打包去读三千行文档。
"""

from __future__ import annotations

import json
from pathlib import Path

from . import __version__, utils

SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://github.com/your-name/kiln/kiln.schema.json",
    "title": "kiln.toml",
    "type": "object",
    "required": ["app"],
    "properties": {
        "app": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"type": "string", "description": "应用显示名"},
                "id": {"type": "string", "pattern": "^[a-zA-Z0-9._-]+$", "description": "反向域名标识，决定 deb 包名"},
                "version": {"type": "string", "pattern": "^[0-9]+\\.[0-9]+\\.[0-9]+"},
                "kind": {"enum": ["html", "python", "php", "web"]},
                "entry": {"type": "string", "description": "kind=html 时的入口页面"},
                "main": {"type": "string", "description": "kind=python 时的入口脚本"},
                "source": {"type": "string", "description": "kind=web 时的资源包（.zip/.7z/目录）"},
                "archs": {"type": "array", "items": {"type": "string"},
                          "description": "APK 的 ABI 列表，如 arm64-v8a / armeabi-v7a / x86_64"},
                "description": {"type": "string"},
                "author": {"type": "string", "description": "名字 <邮箱>"},
                "homepage": {"type": "string"},
                "license": {"type": "string"},
                "icon": {"type": "string"},
                "width": {"type": "integer", "minimum": 200},
                "height": {"type": "integer", "minimum": 200},
            },
        },
        "deb": {
            "type": "object",
            "properties": {
                "depends": {"type": "array", "items": {"type": "string"}},
                "section": {"type": "string"},
                "arch": {"type": "string"},
            },
        },
        "win": {
            "type": "object",
            "properties": {
                "onefile": {"type": "boolean"},
                "console": {"type": "boolean"},
                "icon": {"type": "string"},
                "hidden_imports": {"type": "array", "items": {"type": "string"}},
            },
        },
        "apk": {
            "type": "object",
            "properties": {"requirements": {"type": "array", "items": {"type": "string"}}},
        },
    },
}

AGENTS_MD = f"""# AGENTS.md — Kiln

你（AI 助手）可以用 **kiln** 把当前项目打成可分发的安装包。不用读源码，照下面的命令做。

## 用户没装 Python 怎么办

Windows 用户可以直接拿 `bootstrap/kiln.exe` 或 `bootstrap/kiln.bat`（release 里也有）：双击会自己下嵌入版 Python、解开内嵌的 Kiln、弹出菜单。命令行用法不变，`kiln.exe build -t apk` 一个意思。别让用户自己装 Python 再配 PATH，那是把人劝退的第一步。

## 一次性检查

```bash
kiln doctor --json   # 看本机支持哪些目标
kiln targets         # deb / portable / single / win / apk
```

## 三步流程

1. 没有项目就建一个：`kiln new my-app --template html`（或 `python`）
2. 改 `kiln.toml`（字段见 `kiln agents` 生成的 `kiln.schema.json`）
3. `kiln build --json -t deb,portable`

## 关键约定

- `kiln --json` 时 **stdout 只有一份 JSON**，日志全在 stderr。解析 stdout 即可，别去 grep 人类输出。
- 构建结果结构：`{{"artifacts": [{{"target", "path", "size", "sha256"}}]}}`，`path` 是绝对路径。
- 失败会以非 0 退出码 + `{{"error": "..."}}` 返回。
- 目标可用性：`deb`/`single` 需要 Linux，`win` 需要 Windows，`apk` 需要 buildozer。
- 用户在国内做 APK，提醒他先开魔法再下 SDK，不然会干等半小时然后以为工具坏了。

## 支持的输入

| kind | 入口字段 | 说明 |
|---|---|---|
| `html` | `entry` | 单页/多页静态站 |
| `web` | `source` + `entry` | 前端压缩包（.zip/.7z）或目录，自动解压压平 |
| `php` | `main` | PHP 站，运行时用 `php -S` 起服务 |
| `python` | `main` | 桌面脚本（tkinter 等） |

## 什么时候用哪个目标

| 用户想要 | 用 |
|---|---|
| Ubuntu/Debian 上 `.deb` 安装 | `-t deb` |
| 拷给别人解压就能用 | `-t portable` |
| 一个文件双击运行（Linux） | `-t single` |
| Windows `.exe` | `-t win`（仅 Windows） |
| 安卓 APK | `-t apk`，加 `--apk-build` 直接出包 |

## 缺工具链时

```bash
kiln toolchain doctor                 # 看缺什么
kiln toolchain install android-sdk    # 下 Google 官方 cmdline-tools
kiln toolchain install jdk17          # 下 Temurin JDK 17
kiln toolchain install buildozer      # pip 装 buildozer
kiln toolchain env                    # 打印 export 语句
```

下不动基本就是没开魔法。让终端也走魔法再试：`export https_proxy=http://127.0.0.1:7890`。
还不行就 `--url` 换镜像，或者浏览器手动下完用 `--url file:///绝对路径` 装。
别连着重试十次，先检查魔法是不是只代理了浏览器。

MCP 客户端可以直接挂载：`kiln mcp`（stdio）。
"""

LLMS_TXT = f"""# kiln

> 命令行打包工具：HTML / Python → deb、单文件 .run、便携 zip、Windows exe、Android 工程。纯标准库核心，无 GUI，`--json` 输出，内置 MCP 服务器。

版本 {__version__} · MIT · Python 3.11+

## 命令行

- `kiln new <名字> [-t html|python]` — 建项目
- `kiln build [-t deb,portable,single,win,apk|all] [--json]` — 打包
- `kiln info|targets|doctor [--json]` — 查询
- `kiln mcp` — 以 MCP 服务器模式运行（AI 客户端可直连）
- `kiln toolchain install android-sdk|jdk17|buildozer` — 装安卓构建工具链，国内要先开魔法
- `kiln agents` — 生成 AGENTS.md / SKILL.md / JSON Schema

## 给模型的提示

运行任何命令时追加 `--json`，直接解析 stdout。
配置文件 `kiln.toml`：`[app] name/id/version/kind/entry|main/description/author`。
"""

SKILL_MD = f"""---
name: kiln-packaging
description: 把 HTML 或 Python 项目打包成 deb / 单文件 .run / 便携 zip / Windows exe / Android 工程。当用户要求“打包成安装包”“生成 exe”“做个 deb”“发布应用”时使用。
---

# 打包（kiln）

## 先判断目标

- 用户在 Linux 上要安装包 → `deb`
- 用户要“发给别人直接能跑” → `portable`（跟平台 zip）
- 用户要“单个文件、双击就跑” → `single`
- 用户要 Windows exe → `win`（只能在 Windows 构建）
- 用户要安卓 → `apk`（生成 buildozer 工程）

## 执行

```bash
kiln new {{名字}} --template html   # 没有项目时
kiln build -t {{目标}} --json        # 拿产物路径
```

## 读结果

只解析 stdout 的 JSON：

```json
{{"artifacts": [{{"target": "deb", "path": "/abs/x.deb", "size": 4096, "sha256": "..."}}]}}
```

`path` 直接交给用户，不要自己拼路径。
"""


def write_all(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "AGENTS.md": AGENTS_MD,
        "llms.txt": LLMS_TXT,
        "SKILL.md": SKILL_MD,
        "kiln.schema.json": json.dumps(SCHEMA, ensure_ascii=False, indent=2) + "\n",
    }
    written = []
    for name, content in files.items():
        path = out / name
        path.write_text(content, encoding="utf-8")
        written.append(path)
    return written


def run(out_dir: str = "") -> int:
    out = Path(out_dir).resolve() if out_dir else Path.cwd()
    written = write_all(out)
    utils.ok(f"已生成 {len(written)} 个文件：")
    for p in written:
        print(f"    {p}")
    print()
    print("把这些提交到仓库根目录，AI 客户端（Claude / Cursor / Codex / Cline）就能直接读到用法。")
    return 0
