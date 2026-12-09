"""Windows 目标：把 HTML / web / Python 项目打成单文件 exe。

注意：交叉编译不可行，这一步必须在 Windows 上执行。
"""

from __future__ import annotations

import hashlib
import importlib.util
import shutil
import sys
import zipfile
from pathlib import Path

from . import langs, payload, toolchain, utils, win_native
from .launcher import windows_batch
from .project import Project

LAUNCHER_TEMPLATE = '''# 由 Kiln 生成，勿手动修改
import os
import sys

import webview


def resource(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


if __name__ == "__main__":
    page = resource("app", {entry!r})
    url = "file:///" + page.replace("\\\\", "/")
    webview.create_window({name!r}, url, width={width}, height={height})
    webview.start()
'''


def _require(module: str, hint: str) -> None:
    if importlib.util.find_spec(module) is None:
        utils.die(f"缺少 {module}，先装一下：{hint}")


def build_windows(project: Project, out_dir: Path, engine: str = "auto",
                  dry_run: bool = False) -> dict:
    """engine: auto 看情况挑 | native 用 MinGW 编 C++ 宿主 | pyinstaller 老路"""
    if project.kind in ("c", "cpp", "go", "java", "node"):
        return _build_cross(project, out_dir, dry_run=dry_run)

    if engine == "auto":
        mingw = toolchain.status("mingw")["installed"]
        engine = "native" if (project.kind in ("html", "web") and mingw) else "pyinstaller"

    if engine == "native":
        if project.kind == "php":
            utils.die(
                "PHP 项目编不出原生 exe —— 得把 PHP 解释器整个塞进去，那就不是原生了。\n"
                "      要么 `-t portable` 用 run.cmd 起 php -S，要么走 pyinstaller 引擎包一层。"
            )
        if project.kind == "python":
            utils.die(
                "Python 项目走不了原生引擎（那还是得带解释器）。\n"
                "      去掉 --win-engine native，用默认的 PyInstaller 就行。"
            )
        utils.step("引擎：native（MinGW 编译 C++ 宿主 + WebView2）")
        return win_native.build_native_win(project, out_dir, dry_run=dry_run)

    if sys.platform != "win32":
        utils.die(
            "PyInstaller 那条路只能在 Windows 本机上跑（它不打交叉编译的主意）。\n"
            "      想在 Linux 上直接出 exe，用原生引擎：\n"
            "        sudo apt install -y mingw-w64          # 交叉编译器\n"
            "        kiln toolchain install webview2       # 微软的 WebView2 头文件\n"
            "        kiln build -t win --win-engine native\n"
            "      产物 1 MB 出头，不用带 Python。"
        )

    if project.kind == "php":
        utils.die(
            "PHP 项目没法直接变成单文件 exe —— 需要把 php.exe 和扩展一起嵌进去。\n"
            "      可行做法：`kiln build -t portable`（解压后 run.cmd 会调 php -S），\n"
            "      或者先用 php-windows 打包器生成可执行文件，再用 Kiln 包一层。"
        )
    _require("PyInstaller", "pip install pyinstaller")
    if project.kind in ("html", "web"):
        _require("webview", "pip install pywebview")

    work = out_dir / ".build" / f"{project.slug}-win"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    app_dir = work / "app"
    payload.prepare(project, app_dir)

    dist = out_dir / "win"
    dist.mkdir(parents=True, exist_ok=True)

    if project.kind in ("html", "web"):
        utils.step("生成 WebView 启动器")
        launcher = work / "_kiln_launcher.py"
        launcher.write_text(
            LAUNCHER_TEMPLATE.format(
                entry=project.entry, name=project.name, width=project.width, height=project.height
            ),
            encoding="utf-8",
        )
        target = launcher
    else:
        utils.step("以入口脚本构建")
        target = app_dir / project.main

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile" if project.win.get("onefile", True) else "--onedir",
        "--name", project.slug,
        "--distpath", str(dist),
        "--workpath", str(work / "obj"),
        "--specpath", str(work),
        "--add-data", f"{app_dir};app",
    ]
    if not project.win.get("console", False):
        cmd.append("--windowed")
    if project.win.get("icon"):
        cmd += ["--icon", str(project.root / str(project.win["icon"]))]
    for hidden in project.win.get("hidden_imports", []):
        cmd += ["--hidden-import", str(hidden)]
    cmd.append(str(target))

    utils.step("调用 PyInstaller（第一次会比较慢）")
    proc = utils.run(cmd, cwd=work)
    if proc.returncode != 0:
        utils.die("PyInstaller 构建失败，加上 -v 看详细日志。")

    exe = dist / f"{project.slug}.exe"
    if not exe.exists():
        candidates = list(dist.glob("*.exe"))
        if not candidates:
            utils.die("没找到生成的 exe，检查 PyInstaller 输出。")
        exe = candidates[0]

    return {
        "target": "win",
        "path": exe,
        "size": exe.stat().st_size,
        "sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
        "arch": "x64" if sys.maxsize > 2**32 else "x86",
    }

def _build_cross(project: Project, out_dir: Path, dry_run: bool = False) -> dict:
    """C / C++ / Go / Java / Node 出 Windows 包：能交叉的直接交叉编译。"""
    work = out_dir / ".build" / f"{project.slug}-win-cross"
    if work.exists() and not dry_run:
        shutil.rmtree(work)
    app = work / "app"
    app.mkdir(parents=True, exist_ok=True)

    payload.prepare(project, app)
    utils.step("编到 Windows（GOOS=windows / mingw）")
    info = langs.stage(project, app, goos="windows", goarch="amd64", dry_run=dry_run)

    (work / "run.cmd").write_text(windows_batch(project), encoding="utf-8", newline="")

    dist = out_dir / "win"
    dist.mkdir(parents=True, exist_ok=True)
    bundle = dist / f"{project.slug}-{project.version}-win-x64.zip"
    if dry_run:
        return {"target": "win", "engine": "cross", "path": bundle, "dry_run": True,
                "next": "去掉 --win-dry 真编"}

    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(work.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(work).as_posix())

    exe = app / f"{project.slug}.exe"
    return {
        "target": "win",
        "engine": "cross",
        "path": bundle,
        "size": bundle.stat().st_size,
        "sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
        "arch": "x64",
        "runtime": info.get("runtime", ""),
        "next": f"解压后双击 {exe.name}" if exe.exists() else "解压后双击 run.cmd",
    }
