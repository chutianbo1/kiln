"""Kiln 命令行入口。"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

from . import __version__, agents, apk, deb, exe2src, mcp, perms, portable, single, toolchain, utils, win
from . import langs, project as project_mod
from .templates import LANG_TEMPLATES

HTML_INDEX = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh; display: grid; place-items: center;
    font-family: -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    background: radial-gradient(1200px 600px at 20% 0%, #312e81 0%, #0b1020 55%, #05070d 100%);
    color: #e5e7eb;
  }
  .card {
    width: min(520px, 88vw); padding: 36px 32px; border-radius: 22px;
    background: rgba(255,255,255,.07); backdrop-filter: blur(22px) saturate(160%);
    border: 1px solid rgba(255,255,255,.14);
    box-shadow: 0 24px 80px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.18);
    text-align: center;
  }
  h1 { margin: 0 0 8px; font-size: 26px; letter-spacing: .5px; }
  p  { margin: 0 0 26px; color: #9aa4b2; font-size: 14px; line-height: 1.7; }
  .count { font-size: 64px; font-weight: 700; letter-spacing: -2px;
           background: linear-gradient(180deg,#a5b4fc,#38bdf8); -webkit-background-clip: text;
           background-clip: text; color: transparent; }
  button {
    margin-top: 18px; padding: 12px 26px; border-radius: 999px; cursor: pointer;
    font-size: 15px; color: #fff; border: 1px solid rgba(255,255,255,.2);
    background: linear-gradient(135deg,#6366f1,#0ea5e9);
    box-shadow: 0 10px 30px rgba(56,189,248,.28); transition: transform .15s ease, filter .15s ease;
  }
  button:hover { transform: translateY(-1px); filter: brightness(1.08); }
  button:active { transform: translateY(1px) scale(.99); }
  footer { margin-top: 26px; font-size: 12px; color: #64748b; }
</style>
</head>
<body>
  <main class="card">
    <h1>__NAME__</h1>
    <p>这是 Kiln 生成的示例页面。<br>改 index.html，然后 <code>kiln build</code>。</p>
    <div class="count" id="n">0</div>
    <button id="btn">点我一下</button>
    <footer>Built with Kiln __VERSION__</footer>
  </main>
<script>
  let n = 0;
  const el = document.getElementById('n');
  document.getElementById('btn').addEventListener('click', () => { el.textContent = ++n; });
</script>
</body>
</html>
"""

PY_MAIN = '''"""__NAME__ 的入口脚本。Kiln 会用它生成 deb / exe。"""

import tkinter as tk

WIDTH, HEIGHT = __WIDTH__, __HEIGHT__


def main() -> None:
    root = tk.Tk()
    root.title("__NAME__")
    root.geometry(f"{WIDTH}x{HEIGHT}")
    root.configure(bg="#0b1020")

    tk.Label(
        root, text="__NAME__", fg="#e5e7eb", bg="#0b1020",
        font=("Helvetica", 22, "bold"),
    ).pack(pady=(60, 10))
    tk.Label(
        root, text="由 Kiln 打包的示例程序", fg="#9aa4b2", bg="#0b1020",
        font=("Helvetica", 12),
    ).pack()
    tk.Button(root, text="关闭", command=root.destroy, relief="flat").pack(pady=40)

    root.mainloop()


if __name__ == "__main__":
    main()
'''

PHP_INDEX = """<?php
$visits = (int) @file_get_contents(__DIR__ . '/.visits') + 1;
file_put_contents(__DIR__ . '/.visits', (string) $visits);
?>
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__</title>
<style>
  body { margin:0; min-height:100vh; display:grid; place-items:center; color-scheme:dark;
         font-family:-apple-system,"Segoe UI","PingFang SC",sans-serif;
         background:radial-gradient(1000px 500px at 30% 0%,#4c1d95,#0b1020 60%); color:#e5e7eb; }
  .card { padding:40px 34px; border-radius:22px; text-align:center;
          background:rgba(255,255,255,.07); backdrop-filter:blur(20px);
          border:1px solid rgba(255,255,255,.14); }
  h1 { margin:0 0 10px; font-size:24px; }
  p { color:#9aa4b2; font-size:14px; }
  b { color:#a5b4fc; font-size:34px; }
</style>
</head>
<body>
  <div class="card">
    <h1>__NAME__</h1>
    <p>PHP <?= PHP_VERSION ?> · 这是第 <b><?= $visits ?></b> 次访问</p>
    <p>由 Kiln 用 php -S 起服务，改 index.php 后 <code>kiln build</code></p>
  </div>
</body>
</html>
"""

CONFIG_TPL = '''# Kiln 项目描述文件
[app]
name = "__NAME__"
id = "io.kiln.__SLUG__"
version = "0.1.0"
kind = "__KIND__"
__ENTRY_LINE__description = "一个由 Kiln 生成的示例应用"
author = "你的名字 <you@example.com>"
homepage = ""
license = "MIT"
width = __WIDTH__
height = __HEIGHT__
# icon = "icon.png"

[deb]
depends = []
section = "utils"

[win]
onefile = true
console = false

# APK 权限。写短名就行，Kiln 自动补 android.permission. 前缀；
# 危险权限（相机、存储、定位这些）还会在 Java 里做一次运行时申请。
[apk]
permissions = ["INTERNET"]
# 常用：CAMERA / RECORD_AUDIO / READ_EXTERNAL_STORAGE / WRITE_EXTERNAL_STORAGE /
#      READ_MEDIA_IMAGES / ACCESS_FINE_LOCATION / POST_NOTIFICATIONS / NFC
api = 34
min_api = 24
orientation = "portrait"
'''

BUILDERS = {
    "deb": deb.build_deb,
    "portable": portable.build_portable,
    "single": single.build_single,
    "win": win.build_windows,
    "apk": apk.build_apk,
}

LOCAL_TARGETS = (
    ["deb", "portable", "single"] if sys.platform.startswith("linux")
    else (["win", "portable"] if sys.platform == "win32" else ["portable"])
)


def _create_project(name: str, kind: str, base: Path, force: bool = False) -> Path:
    target = base / name
    if target.exists() and any(target.iterdir()) and not force:
        utils.die(f"{target} 已经存在且非空。加 --force 覆盖。")

    target.mkdir(parents=True, exist_ok=True)
    slug = utils.slugify(name)
    if kind in LANG_TEMPLATES:
        entry_line = 'main = "%s"\n' % LANG_TEMPLATES[kind][0]
    elif kind == "python":
        entry_line = 'main = "main.py"\n'
    elif kind == "php":
        entry_line = 'entry = "index.php"\nmain = "index.php"\n'
    else:
        entry_line = 'entry = "index.html"\n'
    cfg = (
        CONFIG_TPL.replace("__NAME__", name)
        .replace("__SLUG__", slug)
        .replace("__KIND__", kind)
        .replace("__ENTRY_LINE__", entry_line)
        .replace("__WIDTH__", "1100")
        .replace("__HEIGHT__", "720")
    )
    (target / "kiln.toml").write_text(cfg, encoding="utf-8")

    if kind == "php":
        (target / "index.php").write_text(
            PHP_INDEX.replace("__NAME__", name), encoding="utf-8")
    elif kind in ("html", "web"):
        (target / "index.html").write_text(
            HTML_INDEX.replace("__NAME__", name).replace("__VERSION__", __version__),
            encoding="utf-8",
        )
    elif kind == "python":
        (target / "main.py").write_text(
            PY_MAIN.replace("__NAME__", name).replace("__WIDTH__", "900").replace("__HEIGHT__", "600"),
            encoding="utf-8",
        )
    elif kind in LANG_TEMPLATES:
        fname, content = LANG_TEMPLATES[kind]
        (target / fname).write_text(content.replace("__NAME__", name), encoding="utf-8")
    return target


def cmd_new(args) -> int:
    base = Path(args.dir).resolve() if args.dir else Path.cwd()
    target = _create_project(args.name, args.template, base, args.force)

    if utils.json_mode():
        utils.emit({"path": str(target), "files": sorted(p.name for p in target.iterdir()),
                    "template": args.template})
        return 0

    utils.ok(f"项目已创建：{target}")
    print()
    print(f"  cd {target.name}")
    print("  kiln build              # 本机默认目标")
    print("  kiln build -t deb,portable,single")
    print("  kiln mcp --config       # 让 AI 客户端直接调用")
    print()
    if args.template in ("html", "web"):
        print("  要打 APK 的话先开魔法再 kiln toolchain install android-sdk，")
        print("  不然 dl.google.com 会卡到你怀疑这工具是不是坏的。")
    return 0


def cmd_build(args) -> int:
    root = Path(args.path).resolve() if args.path else Path.cwd()
    p = project_mod.load(root)
    out_dir = Path(args.out).resolve() if args.out else p.root / "dist"

    if args.clean and out_dir.exists():
        shutil.rmtree(out_dir)
        utils.ok(f"已清理 {out_dir}")

    if args.target:
        targets = [t.strip().lower() for t in args.target.split(",") if t.strip()]
    else:
        targets = list(LOCAL_TARGETS)

    if "all" in targets:
        targets = list(LOCAL_TARGETS)

    unknown = [t for t in targets if t not in BUILDERS]
    if unknown:
        utils.die(f"不支持的目标：{', '.join(unknown)}（可选 {', '.join(BUILDERS)}）")

    wants_perms = (args.perm or args.no_perm or args.perm_only
                   or getattr(args, "perm_interactive", False))
    if wants_perms:
        if getattr(args, "perm_interactive", False):
            names = perms.interactive(p)
        else:
            only = [x.strip() for x in (args.perm_only or "").split(",") if x.strip()]
            names = perms.apply_cli(p, add=args.perm, remove=args.no_perm, only=only)
        p.apk["permissions"] = names
        if not utils.json_mode():
            perms.show(names)

    utils.step(f"项目：{p.name}  v{p.version}  [{p.kind}]")
    started = time.time()
    results = []
    for t in targets:
        utils.step(f"构建目标：{t}")
        if t == "portable":
            results.append(portable.build_portable(p, out_dir, fmt=args.format))
        elif t == "deb":
            results.append(deb.build_deb(p, out_dir, engine=getattr(args, "deb_engine", "auto")))
        elif t == "win":
            results.append(win.build_windows(
                p, out_dir,
                engine=getattr(args, "win_engine", "auto"),
                dry_run=getattr(args, "win_dry", False),
            ))
        elif t == "apk":
            results.append(apk.build_apk(
                p, out_dir,
                run_build=getattr(args, "apk_build", False),
                engine=getattr(args, "apk_engine", "auto"),
                dry_run=getattr(args, "apk_dry", False),
            ))
        else:
            results.append(BUILDERS[t](p, out_dir))

    elapsed = time.time() - started
    results_json = [
        {k: (str(v) if isinstance(v, Path) else v) for k, v in r.items()} for r in results
    ]

    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / "kiln-report.json"
    report.write_text(
        json.dumps({"project": p.name, "version": p.version, "elapsed": round(elapsed, 2),
                    "artifacts": results_json},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if utils.json_mode():
        utils.emit({"project": p.name, "version": p.version, "output": str(out_dir),
                    "elapsed": round(elapsed, 2), "artifacts": results_json})
        return 0

    for r in results:
        if r["target"] == "apk" and r.get("permissions"):
            names = r["permissions"]
            count, notes = perms.risk(names)
            detail = f"，其中 {count} 个要运行时弹窗" if count else ""
            print(f"     权限：{', '.join(names)}{detail}")
            for note in notes:
                utils.warn(note)
        if r["target"] == "apk" and r.get("dry_run"):
            utils.ok(f"apk 演练（没落盘）：{r['path']}")
            continue
        if r["target"] == "apk":
            utils.ok(f"apk 工程：{r['path']}")
            print(f"     下一步：{r['next']}")
        else:
            tag = f"[{r['engine']}] " if r.get("engine") else ""
            size = f"  ({utils.human(r['size'])})" if r.get("size") else ""
            utils.ok(f"{r['target']} {tag}：{r['path']}{size}")
            if r.get("dry_run"):
                print(f"     只是演练：{r.get('next', '')}")
            elif r.get("sha256"):
                print(f"     sha256 {r['sha256']}")
    print()
    print(f"耗时 {elapsed:.1f}s · 清单：{report}")
    return 0


def cmd_targets(_args) -> int:
    rows = [
        ("deb", "Debian/Ubuntu 安装包", sys.platform.startswith("linux")),
        ("portable", "解压即用的便携 zip", True),
        ("single", "Linux 单文件可执行 .run", sys.platform.startswith("linux")),
        ("win", "Windows 单文件 exe", sys.platform == "win32"),
        ("apk", "Android 工程（buildozer）", bool(utils.which("buildozer"))),
    ]
    if utils.json_mode():
        utils.emit({"targets": [{"name": n, "desc": d, "available": a} for n, d, a in rows]})
        return 0

    width = max(len(r[1]) for r in rows)
    for name, desc, available in rows:
        state = "本机可用" if available else "本机不可用"
        print(f"  {name:<9} {desc:<{width}}  {state}")
    return 0


def cmd_exe2src(args) -> int:
    exe = Path(args.exe).resolve()
    out = Path(args.out).resolve() if args.out else exe.parent / f"{exe.stem}-src"
    result = exe2src.convert(exe, out, force=args.force)
    if utils.json_mode():
        utils.emit(result)
    else:
        print()
        print(f"  处理方式：{result['route']}")
        print(f"  工程类型：{result['kind']}")
        print(f"  工程位置：{result['out']}")
    return 0


def cmd_perms(args) -> int:
    root = Path(args.path).resolve() if args.path else Path.cwd()
    p = project_mod.load(root)

    if args.interactive:
        names = perms.interactive(p, save=args.write)
    elif args.add or args.rm or args.only:
        only = [x.strip() for x in args.only.split(",") if x.strip()]
        names = perms.apply_cli(p, add=args.add, remove=args.rm, only=only)
        if args.write:
            perms.write_config(p, names)
            utils.ok(f"已写回 {p.root / 'kiln.toml'}")
    else:
        names = perms.current(p)

    if utils.json_mode():
        utils.emit({"permissions": names,
                    "detail": [{"name": n, "what": perms.describe(n)[0],
                                "level": perms.describe(n)[1]} for n in names]})
        return 0

    print(f"> 项目：{p.name}  [{p.kind}]")
    perms.show(names)
    if not (args.interactive or args.add or args.rm or args.only):
        print()
        print("  改：kiln perms -i                 # 挨个开关")
        print("      kiln perms --add CAMERA -w    # 开了并写回配置")
        print("      kiln perms --rm READ_SMS -w   # 关掉不需要的")
    return 0


def cmd_langs(_args) -> int:
    rows = langs.status()
    if utils.json_mode():
        utils.emit({"langs": rows})
        return 0
    print("  语言     入口文件      编译器                  状态")
    for row in rows:
        tool = row["tool"] or "找不到"
        state = "可以编" if row["ready"] else "缺编译器"
        print(f"  {row['kind']:<8} {row['main']:<13} {tool:<23} {state}")
    print()
    print("  另外还吃 html / web / php / python，走的是浏览器壳和解释器，不用编译。")
    print("  APK 那边：html/web 用原生引擎，python 用 kivy，其余语言得自己走各自的原生工程。")
    return 0


def cmd_doctor(_args) -> int:
    import importlib.util

    tools = {t: utils.which(t) for t in ("dpkg-deb", "ar", "buildozer")}
    modules = {m: importlib.util.find_spec(m) is not None for m in ("PyInstaller", "webview")}

    if utils.json_mode():
        utils.emit({
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "tools": {k: bool(v) for k, v in tools.items()},
            "modules": modules,
        })
        return 0

    print(f"Python        {sys.version.split()[0]}")
    print(f"平台          {sys.platform}")
    for name, path in tools.items():
        print(f"{name:<13} {'已安装 ' + path if path else '未安装'}")
    for name, has in modules.items():
        print(f"{name:<13} {'已安装' if has else '未安装（构建 win 需要）'}")

    free_gb = shutil.disk_usage(Path.home()).free / 1024**3
    print(f"{'磁盘可用':<12} {free_gb:.1f} GB" + ("  （APK 构建建议留 15 GB 以上）" if free_gb < 15 else ""))
    print()
    print("工具链：")
    for row in toolchain.doctor():
        state = "已安装" if row["installed"] else "未安装"
        print(f"  {row['key']:<13} {state:<6} {row.get('hint', '')}")

    ready = toolchain.engines_ready()
    print()
    print("当前可用的构建方式：")
    for label, ok, why in ready:
        print(f"  {'[ok]' if ok else '[--]'} {label:<28} {why}")
    return 0


def cmd_info(args) -> int:
    p = project_mod.load(Path(args.path).resolve() if args.path else Path.cwd())
    data = {
        "name": p.name,
        "id": p.app_id,
        "version": p.version,
        "kind": p.kind,
        "entry": p.entry if p.kind == "html" else p.main,
        "icon": str(p.icon_path) if p.icon_path else None,
        "source": p.source or None,
        "archs": list(p.archs) or None,
        "root": str(p.root),
    }
    if utils.json_mode():
        utils.emit(data)
        return 0
    for key, value in data.items():
        print(f"{key:<10} {value}")
    return 0


def cmd_toolchain(args) -> int:
    action = args.action

    if action == "list":
        rows = toolchain.list_status()
        if utils.json_mode():
            utils.emit({"toolchains": rows})
            return 0
        for row in rows:
            mark = "已安装" if row["installed"] else "未安装"
            print(f"  {row['key']:<13} {mark:<6} {row['name']}  {row['size']}")
            if row.get("purpose"):
                print(f"                {row['purpose']}")
        return 0

    if action == "install":
        if not args.key:
            utils.die(f"要装哪个？可选：{', '.join(toolchain.SPECS)}")
        result = toolchain.install(args.key, url=args.url, assume_yes=args.yes)
        if utils.json_mode():
            utils.emit(result)
        return 0

    if action == "env":
        env = toolchain.env_for([args.key] if args.key else None)
        if utils.json_mode():
            utils.emit({"env": env})
            return 0
        for key, value in env.items():
            print(f'export {key}="{value}"')
        return 0

    # doctor
    rows = toolchain.doctor()
    if utils.json_mode():
        utils.emit({"toolchains": rows})
        return 0
    missing = [r for r in rows if not r["installed"]]
    for row in rows:
        state = "已安装" if row["installed"] else "未安装"
        print(f"  {row['key']:<13} {state:<6} {row['name']}")
        if row["installed"]:
            print(f"                {row['path']}")
    if missing:
        print()
        print("  一键补齐：")
        for row in missing:
            print(f"    {row['hint']}")
    return 0


def cmd_mcp(args) -> int:
    if args.config:
        return mcp.print_config()
    return mcp.serve()


def cmd_agents(args) -> int:
    if utils.json_mode():
        written = agents.write_all(Path(args.out).resolve() if args.out else Path.cwd())
        utils.emit({"files": [str(p) for p in written]})
        return 0
    return agents.run(args.out)


def cmd_release(args) -> int:
    p = project_mod.load(Path(args.path).resolve() if args.path else Path.cwd())
    cfg_path = p.root / "kiln.toml"

    if args.bump:
        major, minor, patch = (int(x) for x in p.version.split(".")[:3])
        if args.bump == "major":
            major, minor, patch = major + 1, 0, 0
        elif args.bump == "minor":
            minor, patch = minor + 1, 0
        else:
            patch += 1
        new_version = f"{major}.{minor}.{patch}"
        text = cfg_path.read_text(encoding="utf-8")
        text = re.sub(r'(?m)^version = ".*"$', f'version = "{new_version}"', text, count=1)
        cfg_path.write_text(text, encoding="utf-8")
        utils.ok(f"版本 {p.version} → {new_version}")
        p = project_mod.load(p.root)

    out_dir = p.root / "dist"
    results = []
    for t in LOCAL_TARGETS:
        utils.step(f"构建 {t}")
        if t == "portable":
            results.append(portable.build_portable(p, out_dir, fmt=args.format))
        elif t == "deb":
            results.append(deb.build_deb(p, out_dir, engine=getattr(args, "deb_engine", "auto")))
        elif t == "win":
            results.append(win.build_windows(
                p, out_dir,
                engine=getattr(args, "win_engine", "auto"),
                dry_run=getattr(args, "win_dry", False),
            ))
        elif t == "apk":
            results.append(apk.build_apk(
                p, out_dir,
                run_build=getattr(args, "apk_build", False),
                engine=getattr(args, "apk_engine", "auto"),
                dry_run=getattr(args, "apk_dry", False),
            ))
        else:
            results.append(BUILDERS[t](p, out_dir))

    sums = []
    for r in results:
        if "sha256" in r and Path(r["path"]).exists():
            sums.append(f"{r['sha256']}  {Path(r['path']).name}")
    (out_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")

    notes = out_dir / "RELEASE_NOTES.md"
    notes.write_text(
        f"# {p.name} v{p.version}\n\n"
        + "\n".join(f"- `{Path(r['path']).name}` — {r['target']}" for r in results)
        + f"\n\n校验：`sha256sum -c SHA256SUMS`\n",
        encoding="utf-8",
    )

    if utils.json_mode():
        utils.emit({"version": p.version, "artifacts": [
            {k: (str(v) if isinstance(v, Path) else v) for k, v in r.items()} for r in results],
            "checksums": str(out_dir / "SHA256SUMS")})
        return 0

    utils.ok(f"发布就绪：v{p.version}，{len(results)} 个产物，校验和已写入 SHA256SUMS")
    print(f"     {notes}")
    print("     下一步：git tag v" + p.version + " && git push --tags（CI 会自动发 Release）")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kiln",
        description="Kiln —— 把 HTML / Python 项目烧成 deb、单文件 .run、便携包、exe、APK 工程。",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="详细日志")
    parser.add_argument("--json", action="store_true", help="机器可读输出（给 AI / CI 用）")
    parser.add_argument("--version", action="version", version=f"kiln {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # 允许 `kiln build --json` 和 `kiln --json build` 两种写法
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS,
                        help="详细日志")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="机器可读输出")

    p_new = sub.add_parser("new", parents=[common], help="新建项目")
    p_new.add_argument("name")
    p_new.add_argument("-t", "--template",
                       choices=["html", "python", "php", "web",
                                "c", "cpp", "go", "java", "node"],
                       default="html")
    p_new.add_argument("-d", "--dir", default="")
    p_new.add_argument("-f", "--force", action="store_true")
    p_new.set_defaults(func=cmd_new)

    p_build = sub.add_parser("build", parents=[common], help="构建安装包")
    p_build.add_argument("-t", "--target", default="",
                         help="deb,portable,single,win,apk，逗号分隔，或 all")
    p_build.add_argument("-o", "--out", default="")
    p_build.add_argument("-p", "--path", default="")
    p_build.add_argument("--format", choices=["zip", "tar.gz"], default="zip",
                         help="portable 的归档格式")
    p_build.add_argument("--clean", action="store_true")
    p_build.add_argument("--apk-build", action="store_true", help="apk 目标直接出包")
    p_build.add_argument("--apk-engine", choices=["auto", "native", "kivy"], default="auto",
                         help="native=用 build-tools 手工拼原生 APK；kivy=生成 buildozer 工程")
    p_build.add_argument("--apk-dry", action="store_true", help="只打印会执行的命令，不真跑")
    p_build.add_argument("--deb-engine", choices=["auto", "native", "python"], default="auto",
                         help="native=用官方 dpkg-deb；python=Kiln 自己拼 ar 归档")
    p_build.add_argument("--win-engine", choices=["auto", "native", "pyinstaller"], default="auto",
                         help="native=MinGW 编原生 exe（1 MB 级）；pyinstaller=打包 Python")
    p_build.add_argument("--win-dry", action="store_true", help="win 目标只打印命令，不真编译")
    p_build.add_argument("--perm", action="append", default=[], metavar="权限",
                         help="开一个 APK 权限，可重复：--perm CAMERA")
    p_build.add_argument("--no-perm", action="append", default=[], metavar="权限",
                         help="关一个 APK 权限：--no-perm READ_SMS")
    p_build.add_argument("--perm-only", default="", metavar="列表",
                         help="只保留这些权限，逗号分隔：--perm-only INTERNET,CAMERA")
    p_build.add_argument("-i", "--perm-interactive", action="store_true",
                         help="挨个开关权限，再开始构建")
    p_build.set_defaults(func=cmd_build)

    p_src = sub.add_parser("exe2src", parents=[common],
                           help="从 exe 反推源码工程（能拿回的拿，拿不回的给骨架）")
    p_src.add_argument("exe", help="要拆的 exe")
    p_src.add_argument("-o", "--out", default="", help="输出目录，默认 <名字>-src")
    p_src.add_argument("-f", "--force", action="store_true")
    p_src.set_defaults(func=cmd_exe2src)

    p_perms = sub.add_parser("perms", parents=[common], help="查看/开关 APK 权限")
    p_perms.add_argument("-p", "--path", default="")
    p_perms.add_argument("--add", action="append", default=[], metavar="权限")
    p_perms.add_argument("--rm", action="append", default=[], metavar="权限")
    p_perms.add_argument("--only", default="", metavar="列表")
    p_perms.add_argument("-i", "--interactive", action="store_true")
    p_perms.add_argument("-w", "--write", action="store_true", help="改完写回 kiln.toml")
    p_perms.set_defaults(func=cmd_perms)

    p_langs = sub.add_parser("langs", parents=[common],
                             help="列出支持的语言和本机编译器情况")
    p_langs.set_defaults(func=cmd_langs)

    p_targets = sub.add_parser("targets", parents=[common], help="列出构建目标")
    p_targets.set_defaults(func=cmd_targets)

    p_doctor = sub.add_parser("doctor", parents=[common], help="检查环境")
    p_doctor.set_defaults(func=cmd_doctor)

    p_info = sub.add_parser("info", parents=[common], help="项目信息")
    p_info.add_argument("-p", "--path", default="")
    p_info.set_defaults(func=cmd_info)

    p_tc = sub.add_parser("toolchain", parents=[common], help="管理 Android SDK / JDK 等外部工具链（下载要开魔法）")
    p_tc.add_argument("action", nargs="?", default="doctor",
                      choices=["list", "install", "env", "doctor"])
    p_tc.add_argument("key", nargs="?", default="")
    p_tc.add_argument("--url", default="", help="换成镜像 / 本地 file:// 地址")
    p_tc.add_argument("-y", "--yes", action="store_true", help="已安装也重新装一遍")
    p_tc.set_defaults(func=cmd_toolchain)

    p_mcp = sub.add_parser("mcp", parents=[common], help="以 MCP 服务器运行（stdio）")
    p_mcp.add_argument("--config", action="store_true", help="打印客户端配置片段")
    p_mcp.set_defaults(func=cmd_mcp)

    p_agents = sub.add_parser("agents", parents=[common], help="生成 AGENTS.md / llms.txt / SKILL.md / Schema")
    p_agents.add_argument("-o", "--out", default="")
    p_agents.set_defaults(func=cmd_agents)

    p_release = sub.add_parser("release", parents=[common], help="升版本 + 全量构建 + 校验和")
    p_release.add_argument("--bump", choices=["patch", "minor", "major"], default="")
    p_release.add_argument("--format", choices=["zip", "tar.gz"], default="zip")
    p_release.add_argument("-p", "--path", default="")
    p_release.set_defaults(func=cmd_release)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    utils.set_verbose(getattr(args, "verbose", False))
    utils.set_json(getattr(args, "json", False))
    try:
        return args.func(args)
    except KeyboardInterrupt:
        utils.fail("已中断")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
