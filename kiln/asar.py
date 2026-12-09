"""拆 Electron 的 app.asar。

格式简单得有点可爱：一堆小端整数打头，然后一整块 JSON 描述目录树，
后面紧跟所有文件内容。没有压缩，没有加密。
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

from . import utils


def looks_like_asar(data: bytes) -> bool:
    if len(data) < 16:
        return False
    first = struct.unpack_from("<I", data, 0)[0]
    return first == 4


def extract(data: bytes, dest: Path) -> list[str]:
    if not looks_like_asar(data):
        raise ValueError("不是 asar：开头的整数不是 4")

    header_size = struct.unpack_from("<I", data, 4)[0]
    json_size = struct.unpack_from("<I", data, 8)[0]
    if json_size <= 0 or 12 + json_size > len(data):
        raise ValueError("asar 头坏了：JSON 长度不合理")

    try:
        tree = json.loads(data[12:12 + json_size].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"asar 的 JSON 读不出来：{exc}") from exc

    base = 8 + header_size
    written = []

    def walk(node: dict, rel: Path) -> None:
        for name, item in (node.get("files") or {}).items():
            if "files" in item:
                walk(item, rel / name)
                continue
            if item.get("unpacked"):
                continue
            offset = int(item.get("offset", 0))
            size = int(item.get("size", 0))
            start = base + offset
            if start + size > len(data):
                utils.warn(f"{rel / name} 的位置越界，跳过")
                continue
            target = dest / rel / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data[start:start + size])
            written.append((rel / name).as_posix())

    walk(tree, Path("."))
    return written


def find_in(data: bytes) -> bool:
    return b"app.asar" in data
