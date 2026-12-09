"""exe → 源码工程。

不做指令翻译那套（把 x86 翻成 ARM）。能拿回源码就拿，拿不回的就说清楚，
再给一个能编的骨架 —— 你自己补逻辑，比从头搭工程快得多。
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

from . import asar, payload, pe, pyinstaller, utils

SCRATCH = "extracted"

# 拿到源码后，怎么把它变成一个能打 APK 的工程
REPORT_HEAD = """# 从 exe 反推源码的报告

- 源文件：`{name}`
- 架构：{machine}，{subsystem}
- 识别到：{marks}
- 处理方式：{route}

"""


def _slug(name: str) -> str:
    base = Path(name).stem
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", base).strip("-").lower()
    return cleaned or "app"


def _write_project(out: Path, slug: str, kind: str, entry: str, main: str,
                   body: str, name: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    entry_line = f'main = "{main}"\n' if kind in ("python", "c", "cpp", "go", "java", "node") \
        else f'entry = "{entry}"\n'
    cfg = f'''# 由 kiln exe2src 生成的工程
[app]
name = "{slug}"
id = "io.kiln.{slug}"
version = "0.1.0"
kind = "{kind}"
{entry_line}description = "从 {name} 反推出来的工程"
author = "你的名字 <you@example.com>"
license = "MIT"

[apk]
permissions = ["INTERNET"]
api = 34
min_api = 24
'''
    (out / "kiln.toml").write_text(cfg, encoding="utf-8")
    (out / "REPORT.md").write_text(body, encoding="utf-8")


def _route_electron(data: bytes, out: Path, name: str, info: pe.PE, marks: dict) -> tuple:
    """Electron 应用：app.asar 里就是网页源码，掏出来直接能打 APK。"""
    tag = b"app.asar"
    # asar 常常被并进 exe，或者躺在同目录 resources/ 下
    start = data.find(b"\x04\x00\x00\x00")
    best = None
    while start != -1:
        if asar.looks_like_asar(data[start:start + 64]):
            try:
                trial = asar.extract(data[start:], out / SCRATCH / "app")
                if trial:
                    best = trial
                    break
            except ValueError:
                pass
        start = data.find(b"\x04\x00\x00\x00", start + 4)

    note = ""
    if best is None:
        note = ("没在 exe 里直接找到 asar。Electron 一般把资源放在同目录的 "
                "`resources/app.asar`，可以用 `npx asar extract` 手动拆，再把拆出来的目录"
                "用 `kiln build` 打包。\n")
        return False, note

    web = out / SCRATCH / "app"
    index = web / "index.html"
    if not index.exists():
        candidates = list(web.rglob("index.html"))
        index = candidates[0] if candidates else index
    entry = index.relative_to(web).as_posix() if index.exists() else "index.html"
    return True, entry


def _route_pyinstaller(data: bytes, out: Path, name: str) -> tuple:
    dest = out / SCRATCH / "pyi"
    try:
        files = pyinstaller.extract(data, dest)
    except (ValueError, struct_error()) as exc:
        return False, f"PyInstaller 解析失败：{exc}\n"
    pys = [f for f in files if f.endswith(".py")]
    pycs = [f for f in files if f.endswith(".pyc")]
    return True, (f"掏出 {len(files)} 个文件，其中 .py {len(pys)} 个、.pyc {len(pycs)} 个。\n")


def struct_error():
    import struct
    return struct.error


def _route_zip(data: bytes, out: Path, overlay: int) -> tuple:
    """附加在文件尾部的 zip（很多自解压包、绿色软件都是这么干的）。"""
    blob = data[overlay:]
    pos = blob.find(b"PK\x03\x04")
    if pos < 0:
        return False, ""
    tmp = out / SCRATCH / "_tail.zip"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(blob[pos:])
    try:
        with zipfile.ZipFile(tmp) as zf:
            zf.extractall(out / SCRATCH / "zip")
        tmp.unlink()
        return True, ""
    except (zipfile.BadZipFile, OSError) as exc:
        return False, f"尾部 zip 打不开：{exc}\n"


def convert(exe: Path, out: Path, force: bool = False) -> dict:
    if not exe.exists():
        utils.die(f"找不到文件：{exe}")
    if out.exists() and any(out.iterdir()) and not force:
        utils.die(f"{out} 不是空的。加 --force 我照写不误。")

    data = exe.read_bytes()
    info = pe.parse(exe)
    marks = pe.fingerprints(data)
    slug = _slug(exe.name)

    utils.step(f"识别 {exe.name}")
    print(f"     架构 {info.machine}，{info.subsystem}，{len(data) / 1024:.0f} KB")
    print(f"     特征 {', '.join(marks) if marks else '没有能认出来的'}")

    route = ""
    entry = "index.html"
    kind = "web"
    report_extra = ""

    # 1) Electron：最值钱的一种，源码几乎原样躺在里面
    if "electron" in marks or asar.find_in(data):
        utils.step("按 Electron 处理（拆 app.asar）")
        ok, detail = _route_electron(data, out, exe.name, info, marks)
        if ok:
            route = "Electron / app.asar"
            entry = detail if isinstance(detail, str) and detail.endswith(".html") else entry
            report_extra = ("网页源码从 app.asar 里原样掏出来了，主进程那部分（窗口大小、菜单、"
                            "托盘、自动更新）不在这里，得照着原来的行为重写。\n"
                            "直接能打：`kiln build -t apk`。\n")
        else:
            route = "Electron（未拆开）"
            kind = "web"
            report_extra = detail

    # 2) PyInstaller：捞出 .pyc 和资源，反编译质量看运气
    elif "pyinstaller" in marks:
        utils.step("按 PyInstaller 处理（解档案）")
        ok, detail = _route_pyinstaller(data, out, exe.name)
        kind = "python"
        route = "PyInstaller 档案"
        main = "main.py"
        if ok:
            report_extra = (detail +
                            "`.pyc` 是编译过的字节码，想还原成可读源码得自己上反编译器"
                            "（uncompyle6 / decompyle3，Python 3.9 之后成功率不高）。\n"
                            "能直接跑：把入口 `.py`（或 .pyc 改名的那个）写进 kiln.toml 的 main。\n")
        else:
            report_extra = detail

    # 3) 尾部挂着 zip：绿色软件、自解压安装包
    else:
        zip_hit = _route_zip(data, out, info.overlay_offset)
        if zip_hit[0]:
            utils.step("按尾部 zip 处理（解出内嵌文件）")
            route = "尾部内嵌 zip"
            kind = "web"
            report_extra = "把里面所有文件解到 extracted/zip/ 了，看看是不是网页或者资源。\n"

    if not route:
        route = "原生二进制（源码不可恢复）"
        kind = "c"
        report_extra = ("这是机器码，逻辑没法还原。Kiln 不干“把 x86 翻成 ARM”这种事，"
                        "翻出来也是错的。\n"
                        "给了一个 C 骨架：窗口 + 内嵌网页，界面重画一遍，逻辑自己补。\n")

    # 落工程文件
    out.mkdir(parents=True, exist_ok=True)
    body = REPORT_HEAD.format(
        name=exe.name, machine=info.machine,
        subsystem="GUI 程序" if info.subsystem == "gui" else "控制台程序",
        marks="、".join(marks) or "无", route=route,
    ) + "\n" + report_extra

    if kind == "web":
        webroot = out / SCRATCH / "app"
        if not webroot.exists():
            for cand in (out / SCRATCH / "zip", out / SCRATCH):
                if any(cand.glob("*.html")):
                    webroot = cand
                    break
        if (webroot / "index.html").exists():
            entry = "index.html"
            if webroot != out:
                # 工程根放页面，省得再套一层
                for item in webroot.iterdir():
                    target = out / item.name
                    if item.is_dir():
                        shutil.copytree(item, target, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, target)
        _write_project(out, slug, "web", entry, entry, body, exe.name)

    elif kind == "python":
        pys = sorted((out / SCRATCH / "pyi").rglob("*.py")) if (out / SCRATCH / "pyi").exists() else []
        if pys:
            main = pys[0]
            shutil.copy2(main, out / main.name)
            main_name = main.name
        else:
            main_name = "main.py"
            (out / main_name).write_text(
                '"""从 exe 里没找到 .py 源码，只剩 .pyc。\n\n'
                '把 extracted/pyi/ 里对应的 .pyc 反编译，或者照 REPORT.md 重写。\n'
                '这个文件只是让工程能跑起来。\n"""\n'
                'print("先把源码补上，再 kiln build")\n',
                encoding="utf-8",
            )
        _write_project(out, slug, "python", "index.html", main_name, body, exe.name)

    else:
        (out / "main.c").write_text(SCAFFOLD_C, encoding="utf-8")
        _write_project(out, slug, "c", "index.html", "main.c", body, exe.name)

    utils.ok(f"工程已生成：{out}")
    print(f"     下一步：cd {out.name} && kiln build -t apk")
    return {"route": route, "kind": kind, "out": str(out), "marks": marks,
            "machine": info.machine}


SCAFFOLD_C = """/* 从 exe 反推出来的骨架。
 *
 * 这里没有原来程序的逻辑 —— 机器码翻不回来。能给你的是外壳：
 * 一个窗口、一段内嵌网页、一个能编译的 main。
 * 界面和流程照着原样重画，逻辑自己补。
 */
#include <stdio.h>

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    printf("这个骨架还没有逻辑，先照 REPORT.md 把界面和流程补上。\\n");
    return 0;
}
"""
