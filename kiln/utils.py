"""通用小工具：日志、进程、字符串、文件树、图标生成。"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path


def _fix_stdio() -> None:
    """Windows 上 stdout 被重定向时，Python 默认拿系统代码页（英文系统就是 cp1252），
    中文一打印就 UnicodeEncodeError。CI 日志、`kiln build > build.log`、
    被别的程序抓输出，全是这种场景。这里把它拉回 UTF-8，并允许坏字符掉成问号。
    """
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        try:
            enc = (getattr(stream, "encoding", "") or "").lower().replace("-", "")
            if not stream.isatty() and enc not in ("utf8", "utf_8"):
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_fix_stdio()

_TTY = sys.stdout.isatty()
_VERBOSE = False
_JSON = False


def set_verbose(flag: bool) -> None:
    global _VERBOSE
    _VERBOSE = flag


def set_json(flag: bool) -> None:
    """开启后所有人类可读输出改走 stderr，stdout 只留一份 JSON。"""
    global _JSON
    _JSON = flag


def json_mode() -> bool:
    return _JSON


def emit(data: dict) -> None:
    if _JSON:
        print(json.dumps(data, ensure_ascii=False, indent=2))


def _paint(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _TTY and not _JSON else text


def _out(text: str) -> None:
    print(text, file=sys.stderr if _JSON else sys.stdout)


def step(msg: str) -> None:
    _out(f"{_paint('>', '36')} {msg}")


def ok(msg: str) -> None:
    _out(f"{_paint('[ok]', '32')} {msg}")


def warn(msg: str) -> None:
    _out(f"{_paint('[!!]', '33')} {msg}")


def fail(msg: str) -> None:
    print(f"{_paint('[xx]', '31')} {msg}", file=sys.stderr)


def debug(msg: str) -> None:
    if _VERBOSE:
        print(f"{_paint('   ..', '90')} {msg}", file=sys.stderr)


def die(msg: str, code: int = 1) -> None:
    fail(msg)
    raise SystemExit(code)


def human(num: int) -> str:
    size = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


def slugify(name: str) -> str:
    """把名字压成合法的文件名 / 命令名：小写、只留 [a-z0-9-]。"""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "app"


_SLUG_BAD = re.compile(r"[^a-z0-9.+-]")


def deb_package_name(app_id: str, fallback: str) -> str:
    """Debian 包名只允许小写字母、数字和 + - . 。"""
    name = _SLUG_BAD.sub("-", app_id.strip().lower()).strip("-")
    name = name.strip(".")
    return name or fallback


def run(cmd: list[str], cwd: Path | None = None, capture: bool = True,
        env: dict | None = None) -> subprocess.CompletedProcess:
    debug("$ " + " ".join(cmd))
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
        text=True,
        env=env,
    )
    if capture and proc.stdout:
        for line in proc.stdout.strip().splitlines():
            debug(line)
    return proc


def which(name: str) -> str | None:
    return shutil.which(name)


SKIP_NAMES = {
    ".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv",
    "build", "dist", "bin", "release", "android", ".kiln", ".idea", ".vscode",
    ".pytest_cache",
}


def copy_tree(src: Path, dst: Path, skip_dirs: set[str] | None = None) -> int:
    """拷贝项目文件，跳过构建产物与隐藏的版本库。返回文件数。"""
    skip_dirs = SKIP_NAMES if skip_dirs is None else skip_dirs
    count = 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
        rel = Path(root).relative_to(src)
        target_dir = dst / rel
        target_dir.mkdir(parents=True, exist_ok=True)
        for fname in files:
            if fname.endswith((".deb", ".rpm", ".AppImage", ".exe", ".apk")) and rel == Path("."):
                continue
            if fname.startswith("."):
                continue
            shutil.copy2(Path(root) / fname, target_dir / fname)
            count += 1
    return count


def tree_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


# ---------------------------------------------------------------- PNG 图标

def _chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def write_icon_png(path: Path, size: int = 256) -> None:
    """不依赖 Pillow，生成一张带圆角的渐变色图标。"""
    top = (99, 102, 241)
    bottom = (14, 165, 233)
    radius = size * 0.22
    rows = bytearray()
    for y in range(size):
        rows.append(0)  # filter type: none
        t = y / max(size - 1, 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        for x in range(size):
            alpha = 255
            # 圆角：四个角落里判断到圆心的距离
            cx = min(max(x, radius), size - 1 - radius)
            cy = min(max(y, radius), size - 1 - radius)
            dx, dy = x - cx, y - cy
            if dx * dx + dy * dy > radius * radius:
                alpha = 0
            rows += bytes((r, g, b, alpha))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + _chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
