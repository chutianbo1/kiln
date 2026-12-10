#!/usr/bin/env python3
"""把 launcher.c 编成 kiln.exe。

做三件事：
  1. 把 kiln 包压成 zip（就是 exe 里带着的那份源码）
  2. 生成 kiln_zip.h（C 数组）
  3. 调编译器出 exe

编译器按顺序找：
  - zig（跨平台都能用：pip install ziglang）
  - x86_64-w64-mingw32-gcc
  - 在 Windows 上直接 gcc / clang

用法：
  python bootstrap/build.py
  python bootstrap/build.py --no-compile      # 只生成头文件
"""

import argparse
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
BUILD = HERE / "_build"


def pack_app() -> Path:
    """把 kiln/ 包压成 zip。只放必需文件，别把测试和示例塞进去。"""
    BUILD.mkdir(exist_ok=True)
    out = BUILD / "kiln_app.zip"
    keep_suffix = {".py", ".json", ".md", ".txt", ".toml"}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        pkg = ROOT / "kiln"
        for p in sorted(pkg.rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            if p.suffix not in keep_suffix:
                continue
            z.write(p, p.relative_to(ROOT).as_posix())
        for extra in ("pyproject.toml", "LICENSE"):
            f = ROOT / extra
            if f.exists():
                z.write(f, extra)
    return out


def gen_header(zip_path: Path) -> Path:
    data = zip_path.read_bytes()
    lines = [
        "/* 自动生成，别手改。来源：bootstrap/build.py */",
        "#ifndef KILN_ZIP_H",
        "#define KILN_ZIP_H",
        "",
        f"static const unsigned long KILN_ZIP_LEN = {len(data)}UL;",
        "static const unsigned char KILN_ZIP[] = {",
    ]
    for i in range(0, len(data), 20):
        chunk = ",".join(f"0x{b:02x}" for b in data[i:i + 20])
        lines.append("    " + chunk + ",")
    lines += ["};", "", "#endif", ""]
    out = BUILD / "kiln_zip.h"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def find_compiler():
    """返回 (命令行前缀 list, 说明)"""
    # zig
    try:
        import ziglang  # noqa: F401
        zig = [sys.executable, "-m", "ziglang"]
        r = subprocess.run(zig + ["version"], capture_output=True, text=True)
        if r.returncode == 0:
            return zig + ["cc", "-target", "x86_64-windows-gnu"], f"zig {r.stdout.strip()}"
    except ImportError:
        pass
    # mingw
    for name in ("x86_64-w64-mingw32-gcc", "gcc", "clang"):
        p = shutil.which(name)
        if p:
            return [p], name
    return None, ""


def compile_exe(cc, label) -> Path:
    out = HERE / "kiln.exe"
    cmd = cc + [
        "-O2", "-s",
        "-o", str(out),
        str(HERE / "launcher.c"),
        "-lole32", "-lshell32", "-luser32", "-ladvapi32",
        "-I", str(BUILD),
        "-DUNICODE", "-D_UNICODE",
    ]
    print("  编译：", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-4000:])
        print(r.stderr[-4000:])
        raise SystemExit("编译失败")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-compile", action="store_true")
    args = ap.parse_args()

    z = pack_app()
    print(f"  内嵌源码：{z.name}  {z.stat().st_size / 1024:.1f} KB")
    # 顺手放一份到 bootstrap/ 旁边：kiln.bat 单拎出去也能用
    shutil.copyfile(z, HERE / "kiln_app.zip")
    print(f"  旁边放一份：bootstrap/{z.name}")
    h = gen_header(z)
    print(f"  生成头文件：{h.name}  {h.stat().st_size / 1024:.0f} KB")

    if args.no_compile:
        return

    cc, label = find_compiler()
    if not cc:
        print("  没找到编译器。装一个：")
        print("    pip install ziglang     ← 最省事，Windows/Linux/macOS 都能用")
        print("    或 apt install mingw-w64 / winget install mingw")
        raise SystemExit(1)
    print(f"  编译器：{label}")
    exe = compile_exe(cc, label)
    print(f"\n  [ok] {exe.name}  {exe.stat().st_size / 1024:.0f} KB")
    print(f"       路径：{exe}")


if __name__ == "__main__":
    main()
