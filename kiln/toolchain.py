"""外部工具链管理：把「装 Android SDK / JDK」这类脏活收进一条命令。

设计取舍：
- 只下载**官方发行包**，不内嵌任何二进制，也不做静默安装；
- 断点续传 + 进度 + 解压后写 install.json，装过一次就不会再问；
- 下载失败时给出可执行的排查建议（镜像、代理、磁盘），而不是丢一个 traceback。

Google 那几个域名在国内经常连不上，说白了就是得开魔法。Kiln 不替你开，
但会告诉你卡在哪一步、下一步该干嘛，而不是甩一坨报错让你自己猜。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import utils

HOME = Path(os.environ.get("KILN_HOME", Path.home() / ".kiln")) / "toolchains"
MARKER = "install.json"


@dataclass
class Spec:
    key: str
    name: str
    url: str
    kind: str                      # zip | tar.gz | pip
    dest: str
    size: str = ""
    env: dict = field(default_factory=dict)
    notes: str = ""
    mirrors: tuple = ()
    purpose: str = ""              # 装了能干什么，list 里给人看
    optional: bool = True          # 全是可选的扩展，不装也能出 Linux 包
    checks: tuple = ()             # kind=system 时，PATH 里找这些可执行文件
    hints: dict = field(default_factory=dict)   # kind=system：平台 → 安装命令


SPECS: dict[str, Spec] = {
    "android-sdk": Spec(
        key="android-sdk",
        name="Android SDK 命令行工具（含 sdkmanager）",
        url="https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip",
        kind="zip",
        dest="android-sdk",
        size="约 130 MB",
        env={
            "ANDROID_HOME": "{dest}/cmdline-tools/latest",
            "ANDROID_SDK_ROOT": "{dest}/cmdline-tools/latest",
            "PATH_PREPEND": "{dest}/cmdline-tools/latest/bin",
        },
        notes=(
            "这一步的下载量不小，没魔法大概会卡住。装完还要接受许可并拉平台包：\n"
            "      sdkmanager --licenses\n"
            "      sdkmanager 'platform-tools' 'platforms;android-34' 'build-tools;34.0.0'"
        ),
    ),
    "jdk17": Spec(
        key="jdk17",
        name="Temurin JDK 17（Android Gradle 需要）",
        url=(
            "https://github.com/adoptium/temurin17-binaries/releases/download/"
            "jdk-17.0.13%2B11/OpenJDK17U-jdk_x64_linux_hotspot_17.0.13_11.tar.gz"
        ),
        kind="tar.gz",
        dest="jdk17",
        size="约 190 MB",
        env={"JAVA_HOME": "{dest}", "PATH_PREPEND": "{dest}/bin"},
        notes="若已有系统 JDK 17（java -version 显示 17.x），可以跳过。",
    ),
    "ndk": Spec(
        key="ndk",
        name="Android NDK r27c",
        url="https://dl.google.com/android/repository/android-ndk-r27c-linux.zip",
        kind="zip",
        dest="ndk",
        size="约 650 MB",
        purpose="要往 APK 里塞 C/C++ 原生库（.so）才用，纯网页壳用不上",
        env={"ANDROID_NDK_HOME": "{dest}", "PATH_PREPEND": "{dest}"},
        notes="很大，而且只有写原生代码的项目才需要。没这个需求别下。",
    ),
    "webview2": Spec(
        key="webview2",
        name="WebView2 SDK（微软官方，含头文件和 Loader）",
        url="https://www.nuget.org/api/v2/package/Microsoft.Web.WebView2/1.0.2903.40",
        kind="zip",
        dest="webview2",
        size="约 30 MB",
        purpose="原生 Windows exe 里内嵌 Edge 内核，页面不用 Python 也能跑",
        env={
            "WEBVIEW2_INCLUDE": "{dest}/build/native/include",
            "WEBVIEW2_DLL_DIR": "{dest}/build/native/x64",
        },
        notes=(
            "装完是 build/native/include/WebView2.h 和 build/native/x64/WebView2Loader.dll。\n"
            "      生成的 exe 旁边必须带 WebView2Loader.dll，Kiln 会自动一起打包。"
        ),
    ),
    "mingw": Spec(
        key="mingw",
        name="MinGW-w64（Windows 原生 C/C++ 编译器）",
        url="",
        kind="system",
        dest="mingw64",
        size="约 100 MB",
        purpose="把 C/C++ 编成真正的 Windows 原生 exe（不打包 Python）",
        checks=("x86_64-w64-mingw32-g++", "x86_64-w64-mingw32-c++"),
        hints={
            "linux": "sudo apt install -y mingw-w64        # Debian/Ubuntu；Fedora 用 dnf install mingw64-gcc-c++",
            "win32": "winget install -e --id MartinStorsjo.LLVM-MinGW",
            "darwin": "brew install mingw-w64",
        },
        notes=(
            "这是系统包，不是往 ~/.kiln 里塞的，Kiln 只负责告诉你一条命令。\n"
            "      Linux 上装完就有了能直接产 Windows exe 的交叉编译器，不用开 Windows 机器。"
        ),
    ),
    "dpkg": Spec(
        key="dpkg",
        name="dpkg-deb（Debian 官方打包工具）",
        url="",
        kind="system",
        dest="dpkg",
        size="几 MB",
        purpose="用官方 dpkg-deb 出 deb，而不是 Kiln 自己拼 ar 归档",
        checks=("dpkg-deb",),
        hints={
            "linux": "sudo apt install -y dpkg-dev        # Debian/Ubuntu；Fedora 用 dnf install dpkg",
        },
        notes=(
            "不装也能出 deb —— Kiln 有个纯 Python 的 ar+tar 实现兜底。\n"
            "      装了的区别：走官方工具，装到系统后 `dpkg -i` 行为完全标准，还能顺手跑 lintian。"
        ),
    ),
    "buildozer": Spec(
        key="buildozer",
        name="buildozer（Python→APK 构建工具）",
        url="",
        kind="pip",
        dest="pip",
        size="约 10 MB",
        notes="pip 安装，需要网络能访问 PyPI；国内可加 -i 换清华源。",
    ),
}


def _dest_dir(spec: Spec) -> Path:
    return HOME / spec.dest


def status(key: str) -> dict:
    spec = SPECS[key]
    if spec.kind == "system":
        checks = spec.checks
        # Windows 上本机的 g++ 本身就是原生编译器，Linux 上必须是交叉编译器才算数
        if spec.key == "mingw" and sys.platform == "win32":
            checks = checks + ("g++", "c++")
        found = next((utils.which(c) for c in checks if utils.which(c)), None)
        return {"key": key, "name": spec.name, "installed": bool(found),
                "path": found or "", "size": spec.size, "purpose": spec.purpose}
    if spec.kind == "pip":
        installed = utils.which("buildozer") is not None
        return {"key": key, "name": spec.name, "installed": installed,
                "path": utils.which("buildozer") or "", "size": spec.size,
                "purpose": spec.purpose}
    dest = _dest_dir(spec)
    marker = dest / MARKER
    meta = {}
    if marker.exists():
        try:
            meta = json.loads(marker.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            meta = {}
    return {
        "key": key,
        "name": spec.name,
        "installed": dest.exists() and bool(meta),
        "path": str(dest) if dest.exists() else "",
        "size": spec.size,
        "installed_at": meta.get("installed_at", ""),
        "source": meta.get("url", ""),
        "purpose": spec.purpose,
    }


def list_status() -> list[dict]:
    return [status(k) for k in SPECS]


def download(url: str, target: Path, timeout: int = 60) -> Path:
    """带断点续传的下载。target 是最终文件路径。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    headers = {"User-Agent": "kiln/0.2 (+https://github.com)"}
    resumed = 0
    if part.exists() and part.stat().st_size > 0:
        resumed = part.stat().st_size
        headers["Range"] = f"bytes={resumed}-"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0) + (resumed if resp.status == 206 else 0)
            mode = "ab" if resp.status == 206 else "wb"
            if mode == "wb":
                resumed = 0
            done = resumed
            with part.open(mode) as fh:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    done += len(chunk)
                    if total:
                        pct = done * 100 // total
                        print(f"\r  {pct:3d}%  {utils.human(done)} / {utils.human(total)}",
                              end="", file=sys.stderr, flush=True)
            print("", file=sys.stderr)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DownloadError(url, exc) from exc

    part.replace(target)
    return target


class DownloadError(RuntimeError):
    def __init__(self, url: str, cause: Exception):
        super().__init__(f"{url}: {cause}")
        self.url = url
        self.cause = cause


def _extract(archive: Path, dest: Path, kind: str) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if kind == "zip":
        with zipfile.ZipFile(archive) as zf:
            bad = zf.testzip()
            if bad:
                raise RuntimeError(f"压缩包损坏：{bad}")
            zf.extractall(dest)
    elif kind == "tar.gz":
        with tarfile.open(archive) as tf:
            tf.extractall(dest)
    else:
        raise RuntimeError(f"不认识的包类型 {kind}")


def _normalize(spec: Spec) -> None:
    """把解压出来的单层目录摊平，避免 cmdline-tools/cmdline-tools/ 这种套娃。"""
    dest = _dest_dir(spec)
    entries = [p for p in dest.iterdir() if p.name != MARKER]
    if len(entries) == 1 and entries[0].is_dir():
        inner = entries[0]
        for item in list(inner.iterdir()):
            shutil.move(str(item), str(dest / item.name))
        inner.rmdir()

    # sdkmanager 只认 <sdk>/cmdline-tools/latest/bin 这个布局
    if spec.key == "android-sdk" and (dest / "bin").exists() and not (dest / "cmdline-tools").exists():
        latest = dest / "cmdline-tools" / "latest"
        latest.mkdir(parents=True)
        for item in list(dest.iterdir()):
            if item.name in ("cmdline-tools", MARKER):
                continue
            shutil.move(str(item), str(latest / item.name))


def install(key: str, url: str = "", assume_yes: bool = False) -> dict:
    if key not in SPECS:
        utils.die(f"没有这个工具链：{key}（可选 {', '.join(SPECS)}）")
    spec = SPECS[key]

    if spec.kind == "system":
        st = status(key)
        if st["installed"]:
            utils.ok(f"{spec.name} 系统里已经有了：{st['path']}")
            return st
        hint = spec.hints.get(sys.platform) or spec.hints.get("linux") or ""
        utils.fail(f"{spec.name} 是系统包，Kiln 不往自己的目录里塞，得用系统包管理器装。")
        print()
        if hint:
            print("    " + hint)
            print()
        print("  装完再跑 kiln doctor 确认一下。这一步要开魔法的话，是包管理器那边的事。")
        raise SystemExit(1)

    if spec.kind == "pip":
        utils.step(f"pip 安装 {spec.name}")
        proc = utils.run([sys.executable, "-m", "pip", "install", "--user", "buildozer"])
        if proc.returncode != 0:
            utils.die("pip 安装失败，可以试试国内源：pip install -i https://pypi.tuna.tsinghua.edu.cn/simple buildozer")
        return status(key)

    current = status(key)
    if current["installed"] and not assume_yes:
        utils.ok(f"{spec.name} 已经装过了：{current['path']}")
        return current

    HOME.mkdir(parents=True, exist_ok=True)
    download_url = url or spec.url
    archive = HOME / "_downloads" / Path(download_url.split("?")[0]).name

    utils.step(f"下载 {spec.name}（{spec.size}）")
    utils.debug(download_url)
    try:
        download(download_url, archive)
    except DownloadError as exc:
        print(file=sys.stderr)
        utils.fail(f"下载失败：{exc.cause}")
        print()
        print("  八成是没开魔法，或者开了但终端没走它。按顺序试：")
        print()
        print("    1) 先确认魔法是好的，然后让终端也走：")
        print("         export https_proxy=http://127.0.0.1:7890   # 端口看你自己的")
        print("         kiln toolchain install " + key)
        print()
        print("    2) 魔法不稳、或者公司网有代理，就换镜像：")
        print("         kiln toolchain install " + key + " --url <镜像地址>")
        print()
        print("    3) 实在不行，浏览器手动下，再本地装：")
        print(f"         kiln toolchain install {key} --url file://{archive}")
        print()
        print("  顺嘴提一句：下载慢不等于魔法坏了，dl.google.com 本身抽风也常见，重试两次试试。")
        raise SystemExit(1)

    utils.step("校验并解压")
    dest = _dest_dir(spec)
    if dest.exists():
        shutil.rmtree(dest)
    try:
        _extract(archive, dest, spec.kind)
    except (RuntimeError, zipfile.BadZipFile, tarfile.TarError) as exc:
        utils.die(f"解压失败：{exc}（文件可能不完整，删掉 {archive} 重试）")

    _normalize(spec)
    (dest / MARKER).write_text(json.dumps({
        "key": key,
        "url": download_url,
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "size": sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    if archive.exists() and not os.environ.get("KILN_KEEP_DOWNLOAD"):
        archive.unlink(missing_ok=True)

    utils.ok(f"{spec.name} 装好了：{dest}")
    if spec.notes:
        print(f"  {spec.notes}")
    return status(key)


def env_for(keys: list[str] | None = None) -> dict:
    """把已安装工具链的环境变量拼出来，可以直接 export 或喂给子进程。"""
    result = {}
    for key in keys or list(SPECS):
        spec = SPECS[key]
        if not status(key)["installed"]:
            continue
        dest = str(_dest_dir(spec))
        for var, value in spec.env.items():
            value = value.replace("{dest}", dest)
            if var == "PATH_PREPEND":
                result["PATH"] = value + os.pathsep + result.get("PATH", os.environ.get("PATH", ""))
            else:
                result[var] = value
    return result


def engines_ready() -> list[tuple]:
    """doctor 用：告诉用户现在这台机器能用哪几条构建路线。"""
    sdk = status("android-sdk")["installed"]
    jdk = bool(utils.which("javac")) or status("jdk17")["installed"]
    rows = [
        ("deb（纯 Python 引擎）", True, "任何机器都能出"),
        ("deb（dpkg-deb 官方引擎）", status("dpkg")["installed"],
         "有 dpkg-deb" if status("dpkg")["installed"] else "apt install dpkg-dev"),
        ("portable / single", True, "不依赖外部工具"),
        ("APK 原生（aapt2+d8）", sdk and jdk,
         "SDK 和 JDK 齐了" if (sdk and jdk) else "kiln toolchain install android-sdk，再 install jdk17"),
        ("APK kivy（Python 项目）", status("buildozer")["installed"], "buildozer"),
        ("Windows exe 原生（MinGW）", status("mingw")["installed"] and status("webview2")["installed"],
         "MinGW + WebView2 齐了" if status("mingw")["installed"] and status("webview2")["installed"]
         else "kiln toolchain install mingw（系统包）+ webview2"),
        ("Windows exe（PyInstaller）", sys.platform == "win32", "只在 Windows 上能跑"),
    ]
    return rows


def doctor() -> list[dict]:
    rows = []
    for spec in SPECS.values():
        st = status(spec.key)
        hint = ""
        if not st["installed"]:
            hint = f"kiln toolchain install {spec.key}"
        rows.append({**st, "hint": hint})
    return rows
