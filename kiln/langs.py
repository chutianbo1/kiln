"""编译型语言：C / C++ / Go / Java / Node。

这几类的打法跟 html、python 不一样 —— 它们本来就能编成机器码，
所以 deb、便携包、exe 里放的是编译产物，不是源码加解释器。
编译在哪台机器上做，就出哪个平台的东西；交叉编译在能交叉的语言上直接开。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import utils
from .project import Project

# 这些 kind 的包体里放的是编译产物
COMPILED = ("c", "cpp", "go")
RUNTIME_KINDS = ("java", "node")

DEFAULT_MAIN = {
    "c": "main.c",
    "cpp": "main.cpp",
    "go": "main.go",
    "java": "Main.java",
    "node": "main.js",
}


def _find(names: list[str]) -> str | None:
    for name in names:
        found = utils.which(name)
        if found:
            return found
    return None


def _compiler(project: Project, goos: str | None) -> tuple[str, str]:
    """返回 (编译器路径, 说明)。goos=windows 时优先拿交叉编译器。"""
    if project.kind == "go":
        go = _find(["go"])
        if not go:
            utils.die(
                "找不到 go。装一个：\n"
                "      Linux:   sudo apt install -y golang-go\n"
                "      或者去 https://go.dev/dl/ 下官方包（下不动就开魔法）"
            )
        return go, "go"

    if project.kind == "c":
        if goos == "windows":
            cc = _find(["x86_64-w64-mingw32-gcc"])
            if not cc:
                utils.die(
                    "交叉编 Windows 的 C 需要 mingw-w64：\n"
                    "      sudo apt install -y mingw-w64\n"
                    "      装完这条命令就有了。"
                )
            return cc, "mingw"
        cc = _find(["cc", "gcc", "clang"])
        if not cc:
            utils.die("找不到 C 编译器。sudo apt install -y build-essential")
        return cc, "native"

    # cpp
    if goos == "windows":
        cxx = _find(["x86_64-w64-mingw32-g++"])
        if not cxx:
            utils.die("交叉编 Windows 的 C++ 需要 mingw-w64：sudo apt install -y mingw-w64")
        return cxx, "mingw"
    cxx = _find(["c++", "g++", "clang++"])
    if not cxx:
        utils.die("找不到 C++ 编译器。sudo apt install -y build-essential")
    return cxx, "native"


def _run(cmd: list[str], cwd: Path, env: dict | None = None) -> None:
    utils.debug(" ".join(cmd))
    proc = utils.run(cmd, cwd=cwd, env=env)
    if proc.returncode != 0:
        utils.die("编译失败：\n" + (proc.stdout or "")[-1500:])


def stage(project: Project, app_root: Path, goos: str | None = None,
          goarch: str | None = None, dry_run: bool = False) -> dict:
    """把程序编好放进 app_root。返回 {exec_cmd, runtime, extra_dep, files}。"""
    app_root.mkdir(parents=True, exist_ok=True)
    src = project.root / project.main
    if not src.exists():
        utils.die(f"找不到源码 {project.main}（在 {project.root} 下）")

    # 编完把源码和配置从包里摘掉，只留产物
    def _drop_sources():
        for name in (project.main, "kiln.toml", "kiln.json"):
            (app_root / name).unlink(missing_ok=True)

    if project.kind in ("c", "cpp"):
        cc, mode = _compiler(project, goos)
        out = app_root / (project.slug + (".exe" if goos == "windows" else ""))
        utils.step(f"编译 {project.main}（{mode}）")
        cmd = [cc, "-O2", "-s", "-o", str(out), str(src)]
        if project.kind == "cpp":
            cmd.insert(1, "-std=c++17")
        for extra in project.cfg.get("c", {}).get("flags", []) if hasattr(project, "cfg") else []:
            cmd.insert(1, str(extra))
        if not dry_run:
            _run(cmd, project.root)
            out.chmod(0o755)
            _drop_sources()
        return {"exec_cmd": f'"$APP_DIR/{out.name}" "$@"', "binary": out.name,
                "runtime": "", "extra_dep": "", "dry_run": dry_run}

    if project.kind == "go":
        go, _ = _compiler(project, goos)
        out = app_root / (project.slug + (".exe" if goos == "windows" else ""))
        utils.step("编译 Go（静态链接，单文件）")
        env = dict(__import__("os").environ)
        env["CGO_ENABLED"] = "0"
        if goos:
            env["GOOS"] = goos
        if goarch:
            env["GOARCH"] = goarch
        # 有 go.mod 就按包编，没有就把根目录的 .go 文件一起传进去（file 模式）
        if (project.root / "go.mod").exists():
            target = ["."]
        else:
            target = sorted(p.name for p in project.root.glob("*.go")) or [project.main]
        if not dry_run:
            _run([go, "build", "-trimpath", "-ldflags=-s -w", "-o", str(out), *target],
                 project.root, env=env)
            out.chmod(0o755)
            _drop_sources()
        return {"exec_cmd": f'"$APP_DIR/{out.name}" "$@"', "binary": out.name,
                "runtime": "", "extra_dep": "", "dry_run": dry_run}

    if project.kind == "java":
        javac = _find(["javac"])
        jar = _find(["jar"])
        if not javac or not jar:
            utils.die(
                "要找 javac 和 jar。装 JDK：\n"
                "      sudo apt install -y openjdk-17-jdk\n"
                "      或者 kiln toolchain install jdk17"
            )
        utils.step("编译 Java 并打成 jar")
        classes = app_root / "classes"
        classes.mkdir(exist_ok=True)
        if not dry_run:
            _run([javac, "-encoding", "UTF-8", "-d", str(classes), str(src)], project.root)
            out = app_root / "app.jar"
            _run([jar, "--create", "--file", str(out),
                  "--main-class", project.main_class, "-C", str(classes), "."], project.root)
            shutil.rmtree(classes, ignore_errors=True)
            _drop_sources()
        return {"exec_cmd": f'exec java -jar "$APP_DIR/app.jar" "$@"', "binary": "",
                "runtime": "java", "extra_dep": "default-jre-headless | java-runtime",
                "dry_run": dry_run}

    # node
    node = _find(["node", "nodejs"])
    if not node:
        utils.die("找不到 node。sudo apt install -y nodejs")
    return {"exec_cmd": f'exec node "$APP_DIR/{project.main}" "$@"', "binary": "",
            "runtime": "node", "extra_dep": "nodejs", "dry_run": dry_run}


def status() -> list[dict]:
    """kiln langs 用：每种语言能不能编，用的哪个编译器。"""
    rows = []
    for kind, src in DEFAULT_MAIN.items():
        if kind == "c":
            tool = _find(["cc", "gcc", "clang"])
        elif kind == "cpp":
            tool = _find(["c++", "g++", "clang++"])
        elif kind == "go":
            tool = _find(["go"])
        elif kind == "java":
            tool = _find(["javac"])
        else:
            tool = _find(["node", "nodejs"])
        rows.append({"kind": kind, "main": src, "tool": tool or "",
                     "ready": bool(tool)})
    return rows
