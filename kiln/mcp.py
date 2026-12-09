"""MCP 服务器：让任何支持 Model Context Protocol 的 AI 客户端直接调用 Kiln。

用法：
    kiln mcp            # stdio 传输，可直接写进 Claude Desktop / Cursor / Cline 配置
    kiln mcp --config   # 打印客户端配置片段

只实现了工具（tools）能力，够用且实现简单：
    initialize / tools/list / tools/call / ping
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import __version__, apk, deb, portable, single, utils, win
from . import project as project_mod

PROTOCOL_VERSION = "2024-11-05"

BUILDERS = {
    "deb": deb.build_deb,
    "portable": portable.build_portable,
    "single": single.build_single,
    "win": win.build_windows,
    "apk": apk.build_apk,
}

TOOLS = [
    {
        "name": "kiln_build",
        "description": (
            "把当前目录下的项目打成可分发的安装包。"
            "可选目标 deb（Debian/Ubuntu 安装包）、portable（解压即用的 zip）、"
            "single（Linux 单文件可执行 .run）、win（Windows exe，仅 Windows 可构建）、"
            "apk（Android 工程骨架）。返回产物绝对路径与 sha256。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "项目根目录（含 kiln.toml），默认当前目录"},
                "targets": {
                    "type": "string",
                    "description": "逗号分隔的目标，例如 deb,portable；留空按本机默认",
                },
                "out": {"type": "string", "description": "输出目录，默认 <项目>/dist"},
            },
        },
    },
    {
        "name": "kiln_new",
        "description": "按模板新建一个 Kiln 项目（html 或 python），返回创建出的文件列表。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "应用名，同时用作目录名"},
                "template": {"type": "string", "enum": ["html", "python"], "description": "项目模板"},
                "dir": {"type": "string", "description": "父目录，默认当前目录"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "kiln_info",
        "description": "读取 kiln.toml 并返回解析后的项目信息（名称、包标识、版本、入口、图标等）。",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "项目根目录，默认当前目录"}},
        },
    },
    {
        "name": "kiln_targets",
        "description": "列出所有构建目标，以及在本机是否可用。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "kiln_doctor",
        "description": "检查本机打包环境：Python 版本、dpkg-deb、PyInstaller、pywebview、buildozer。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _resolve(path: str | None) -> Path:
    return Path(path).resolve() if path else Path.cwd()


def _tool_build(args: dict) -> dict:
    p = project_mod.load(_resolve(args.get("path")))
    out_dir = Path(args["out"]).resolve() if args.get("out") else p.root / "dist"
    raw = args.get("targets") or ""
    targets = [t.strip().lower() for t in raw.split(",") if t.strip()]
    if not targets:
        targets = ["win"] if sys.platform == "win32" else ["deb"]
    unknown = [t for t in targets if t not in BUILDERS]
    if unknown:
        return {"error": f"不支持的目标：{', '.join(unknown)}", "supported": sorted(BUILDERS)}

    results = []
    for t in targets:
        try:
            r = BUILDERS[t](p, out_dir)
        except SystemExit as exc:  # builders 用 die() 退出
            return {"error": f"{t} 构建失败（退出码 {exc.code}）"}
        results.append({k: (str(v) if isinstance(v, Path) else v) for k, v in r.items()})
    return {"project": p.name, "version": p.version, "output": str(out_dir), "artifacts": results}


def _tool_new(args: dict) -> dict:
    from .cli import CONFIG_TPL, HTML_INDEX, PY_MAIN

    name = args["name"]
    template = args.get("template", "html")
    base = Path(args["dir"]).resolve() if args.get("dir") else Path.cwd()
    target = base / name
    if target.exists() and any(target.iterdir()):
        return {"error": f"{target} 已存在且非空"}

    target.mkdir(parents=True, exist_ok=True)
    slug = utils.slugify(name)
    entry_line = 'entry = "index.html"\n' if template == "html" else 'main = "main.py"\n'
    cfg = (
        CONFIG_TPL.replace("__NAME__", name)
        .replace("__SLUG__", slug)
        .replace("__KIND__", template)
        .replace("__ENTRY_LINE__", entry_line)
        .replace("__WIDTH__", "1100")
        .replace("__HEIGHT__", "720")
    )
    (target / "kiln.toml").write_text(cfg, encoding="utf-8")
    if template == "html":
        (target / "index.html").write_text(
            HTML_INDEX.replace("__NAME__", name).replace("__VERSION__", __version__), encoding="utf-8"
        )
    else:
        (target / "main.py").write_text(
            PY_MAIN.replace("__NAME__", name).replace("__WIDTH__", "900").replace("__HEIGHT__", "600"),
            encoding="utf-8",
        )
    return {"path": str(target), "files": sorted(p.name for p in target.iterdir())}


def _tool_info(args: dict) -> dict:
    p = project_mod.load(_resolve(args.get("path")))
    return {
        "name": p.name,
        "id": p.app_id,
        "version": p.version,
        "kind": p.kind,
        "entry": p.entry if p.kind == "html" else p.main,
        "icon": str(p.icon_path) if p.icon_path else None,
        "root": str(p.root),
    }


def _tool_targets(_args: dict) -> dict:
    return {
        "targets": [
            {"name": "deb", "desc": "Debian/Ubuntu 安装包", "available": sys.platform.startswith("linux")},
            {"name": "portable", "desc": "解压即用的便携 zip", "available": True},
            {"name": "single", "desc": "Linux 单文件可执行 .run", "available": sys.platform.startswith("linux")},
            {"name": "win", "desc": "Windows 单文件 exe", "available": sys.platform == "win32"},
            {"name": "apk", "desc": "Android 工程骨架（需 buildozer）", "available": bool(utils.which("buildozer"))},
        ]
    }


def _tool_doctor(_args: dict) -> dict:
    import importlib.util

    return {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "tools": {t: bool(utils.which(t)) for t in ("dpkg-deb", "ar", "buildozer")},
        "modules": {m: importlib.util.find_spec(m) is not None for m in ("PyInstaller", "webview")},
    }


HANDLERS = {
    "kiln_build": _tool_build,
    "kiln_new": _tool_new,
    "kiln_info": _tool_info,
    "kiln_targets": _tool_targets,
    "kiln_doctor": _tool_doctor,
}


def handle(message: dict) -> dict | None:
    method = message.get("method")
    msg_id = message.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "kiln", "version": __version__},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        handler = HANDLERS.get(name)
        if handler is None:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": f"未知工具 {name}"},
            }
        try:
            payload = handler(args)
        except SystemExit as exc:
            payload = {"error": f"执行失败（退出码 {exc.code}）"}
        except Exception as exc:  # 不把异常抛给客户端
            payload = {"error": f"{type(exc).__name__}: {exc}"}
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                "isError": bool(isinstance(payload, dict) and payload.get("error")),
            },
        }
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if msg_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"不支持的方法 {method}"},
    }


def serve() -> int:
    utils.set_json(True)  # 保证 stdout 只走 JSON-RPC
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": "JSON 解析失败"}}), flush=True)
            continue
        response = handle(message)
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return 0


CONFIG_SNIPPET = {
    "mcpServers": {
        "kiln": {
            "command": "kiln",
            "args": ["mcp"],
        }
    }
}


def print_config() -> int:
    print(json.dumps(CONFIG_SNIPPET, ensure_ascii=False, indent=2))
    return 0
