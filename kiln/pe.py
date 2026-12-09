"""最小的 PE 解析：只读个头，够判断架构、是不是 GUI、以及从哪儿开始是附加数据。"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

MACHINES = {
    0x014C: "x86",
    0x8664: "x64",
    0xAA64: "arm64",
    0x01C4: "arm",
}
SUBSYSTEMS = {2: "gui", 3: "console"}


@dataclass
class PE:
    machine: str = "unknown"
    subsystem: str = "unknown"
    sections: list = field(default_factory=list)
    overlay_offset: int = 0      # 节表之后的数据从哪开始，通常就是内嵌载荷
    valid: bool = False


def parse(path: Path) -> PE:
    info = PE()
    raw = path.read_bytes()
    if len(raw) < 0x40 or raw[:2] != b"MZ":
        return info
    e_lfanew = struct.unpack_from("<I", raw, 0x3C)[0]
    if raw[e_lfanew:e_lfanew + 4] != b"PE\0\0":
        return info
    info.valid = True
    coff = e_lfanew + 4
    machine, nsect = struct.unpack_from("<HH", raw, coff)
    info.machine = MACHINES.get(machine, f"0x{machine:04x}")
    size_opt = struct.unpack_from("<H", raw, coff + 16)[0]
    opt = coff + 20
    magic = struct.unpack_from("<H", raw, opt)[0]
    if magic in (0x10B, 0x20B):
        info.subsystem = SUBSYSTEMS.get(struct.unpack_from("<H", raw, opt + 68)[0], "other")

    table = opt + size_opt
    end = 0
    for i in range(min(nsect, 96)):
        base = table + i * 40
        if base + 40 > len(raw):
            break
        name = raw[base:base + 8].rstrip(b"\0").decode("latin-1", "replace")
        raw_size, raw_ptr = struct.unpack_from("<II", raw, base + 16)
        info.sections.append((name, raw_size, raw_ptr))
        end = max(end, raw_ptr + raw_size)
    info.overlay_offset = min(end, len(raw))
    return info


def fingerprints(raw: bytes) -> dict:
    """在整份文件里找能识别打包器的特征。"""
    marks = {
        "pyinstaller": [b"MEI\014\013\012\013\016", b"PyInstaller", b"_MEIPASS"],
        "electron": [b"app.asar", b"electron"],
        "go": [b"Go buildinf:", b"go1."],
        "dotnet": [b"mscoree.dll", b"BSJB"],
        "nsis": [b"NullsoftInst", b"NSIS Error"],
        "inno": [b"Inno Setup Setup Data"],
        "python": [b"python3", b"Python DLL"],
    }
    found = {}
    for name, needles in marks.items():
        hits = [n for n in needles if n in raw]
        if hits:
            found[name] = [n.decode("latin-1") for n in hits]
    return found
