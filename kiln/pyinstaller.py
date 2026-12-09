"""从 PyInstaller 打出来的 exe 里把东西掏出来。

PyInstaller 把文件塞在文件尾部的一段"档案"里：一个固定的 cookie，
一张目录表，然后是一堆 zlib 块。掏出源码不保证，掏出资源和 .pyc 没问题。
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

from . import utils

MAGIC = b"MEI\014\013\012\013\016"
COOKIE = struct.Struct("!8sIIII64s")
TOC = struct.Struct("<IIIIBc")   # 目录表是小端，cookie 才是网络序


def find_cookie(data: bytes) -> int:
    pos = data.rfind(MAGIC)
    if pos < 0:
        return -1
    if pos + COOKIE.size > len(data):
        return -1
    return pos


def read_entries(data: bytes) -> list[dict]:
    pos = find_cookie(data)
    if pos < 0:
        raise ValueError("找不到 PyInstaller 的 cookie，可能不是它打的包")
    _magic, pkg_len, toc, toc_len, _pyver, _pylib = COOKIE.unpack_from(data, pos)

    # 不同版本对 lengthofPackage 算不算 cookie 有差别，两种都试一下，
    # 取能读出正常目录表的那个。
    def sane(start: int) -> bool:
        if start < 0 or start + toc + toc_len > len(data):
            return False
        base = start + toc
        if base + TOC.size > len(data):
            return False
        entry_len = TOC.unpack_from(data, base)[0]
        return 18 < entry_len <= 4096

    candidates = [pos - pkg_len, pos + COOKIE.size - pkg_len]
    archive = next((c for c in candidates if sane(c)), candidates[0])

    entries = []
    offset = 0
    while offset < toc_len:
        if len(entries) > 20000:
            break
        base = archive + toc + offset
        if base + TOC.size > len(data):
            break
        entry_len, data_off, csize, usize, flag, typecode = TOC.unpack_from(data, base)
        if entry_len <= TOC.size:
            break
        name_start = base + TOC.size
        name = data[name_start:base + entry_len].rstrip(b"\0").decode("utf-8", "replace")
        entries.append({
            "name": name,
            "type": typecode.decode("latin-1"),
            "offset": data_off,
            "csize": csize,
            "usize": usize,
            "compressed": bool(flag),
            "base": archive,
        })
        offset += entry_len
    return entries


def _safe(name: str) -> str:
    parts = []
    for part in name.replace("\\", "/").split("/"):
        if part in ("", ".", "..") or ":" in part:
            continue
        parts.append(part.replace("\0", ""))
    return "/".join(parts) or "unnamed"


def extract(data: bytes, dest: Path, limit: int = 4096) -> list[str]:
    written = []
    for entry in read_entries(data)[:limit]:
        if entry["name"].startswith("PYZ-00.pyz") and entry["type"] == "z":
            continue      # 嵌套的压缩包，单独处理没意义
        start = entry["base"] + entry["offset"]
        blob = data[start:start + entry["csize"]]
        if entry["compressed"]:
            try:
                blob = zlib.decompress(blob)
            except zlib.error:
                utils.warn(f"{entry['name']} 解压失败，原样写出来")
        target = dest / _safe(entry["name"])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)
        written.append(_safe(entry["name"]))
    return written
