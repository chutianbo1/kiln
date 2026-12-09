"""Debian 包构建器：纯标准库实现，不依赖 dpkg-deb / debhelper。

产出的 .deb 结构与 dpkg 生成的一致：
    ar 归档
      ├─ debian-binary   ("2.0\\n")
      ├─ control.tar.gz  (./control)
      └─ data.tar.gz     (./opt/... ./usr/bin/...)
"""

from __future__ import annotations

import gzip
import hashlib
import io
import os
import platform
import tarfile
import time
from pathlib import Path

from . import langs, payload, utils
from .launcher import shell_launcher
from .project import Project

ARCH_MAP = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
    "armv7l": "armhf",
    "armv6l": "armhf",
    "i686": "i386",
    "i386": "i386",
}


def detect_arch() -> str:
    return ARCH_MAP.get(platform.machine().lower(), "amd64")


def _launcher_script(project: Project) -> str:
    return shell_launcher(project, f'"/opt/{project.slug}"')


def _desktop_entry(project: Project) -> str:
    return f"""[Desktop Entry]
Type=Application
Name={project.name}
Comment={project.summary}
Exec={project.slug} %U
Icon={project.slug}
Terminal=false
Categories=Utility;
Keywords=kiln;
"""


def _control_file(project: Project, installed_kb: int, arch: str, extra_dep: str = "") -> str:
    if project.kind in ("html", "web"):
        depends = ["xdg-utils"]
    elif project.kind == "php":
        depends = ["php-cli", "xdg-utils"]
    elif project.kind in ("c", "cpp", "go"):
        depends = []          # 编进二进制了，什么都不用依赖
    elif extra_dep:
        depends = [extra_dep]
    else:
        depends = ["python3 (>= 3.9)"]
    depends += [str(d) for d in project.deb.get("depends", [])]

    lines = [
        f"Package: {project.deb_name}",
        f"Version: {project.version}",
        f"Architecture: {project.deb.get('arch', arch)}",
        f"Maintainer: {project.author}",
        f"Installed-Size: {installed_kb}",
        f"Depends: {', '.join(depends)}",
        f"Section: {project.deb.get('section', 'utils')}",
        "Priority: optional",
    ]
    if project.homepage:
        lines.append(f"Homepage: {project.homepage}")
    lines.append(f"Description: {project.summary}")
    body = project.description.strip().splitlines()[1:] if project.description.strip() else []
    for line in body:
        lines.append(f" {line.strip()}" if line.strip() else " .")
    return "\n".join(lines) + "\n"


def _tar_gz(src: Path, skip: Path | None = None) -> bytes:
    """可复现的 tar.gz：条目排序、属主归一化成 root、gzip 时间戳固定为 0。"""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for path in sorted(src.rglob("*")):
            if skip is not None and (path == skip or skip in path.parents):
                continue
            info = tar.gettarinfo(str(path), arcname="./" + str(path.relative_to(src)))
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            if info.isreg():
                with path.open("rb") as fh:
                    tar.addfile(info, fh)
            else:
                tar.addfile(info)
    return gzip.compress(buf.getvalue(), compresslevel=6, mtime=0)


def _ar_member(name: str, data: bytes, mtime: int = 0) -> bytes:
    header = (
        f"{name + '/':<16}"
        f"{mtime:<12}"
        f"{0:<6}"
        f"{0:<6}"
        f"{'100644':<8}"
        f"{len(data):<10}"
        "`\n"
    ).encode("ascii")
    pad = b"\n" if len(data) % 2 else b""
    return header + data + pad


def build_deb(project: Project, out_dir: Path, engine: str = "auto") -> dict:
    arch = detect_arch()
    stage = out_dir / ".build" / f"{project.slug}-deb"
    if stage.exists():
        import shutil

        shutil.rmtree(stage)

    debian = stage / "DEBIAN"
    debian.mkdir(parents=True)
    app_root = stage / "opt" / project.slug
    bin_dir = stage / "usr" / "bin"
    apps_dir = stage / "usr" / "share" / "applications"
    icon_dir = stage / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
    for d in (app_root, bin_dir, apps_dir, icon_dir):
        d.mkdir(parents=True, exist_ok=True)

    utils.step("拷入程序文件")
    count = payload.prepare(project, app_root)
    extra_dep = ""
    if project.kind in langs.COMPILED or project.kind in langs.RUNTIME_KINDS:
        extra_dep = langs.stage(project, app_root).get("extra_dep", "")
    utils.debug(f"{count} 个文件")

    utils.step("生成启动脚本与桌面入口")
    launcher = bin_dir / project.slug
    launcher.write_text(_launcher_script(project), encoding="utf-8")
    launcher.chmod(0o755)
    (apps_dir / f"{project.slug}.desktop").write_text(_desktop_entry(project), encoding="utf-8")

    icon = project.icon_path
    if icon:
        (icon_dir / f"{project.slug}.png").write_bytes(icon.read_bytes())
    else:
        utils.write_icon_png(icon_dir / f"{project.slug}.png")

    installed_kb = max(1, utils.tree_size(stage) // 1024)
    (debian / "control").write_text(
        _control_file(project, installed_kb, arch, extra_dep), encoding="utf-8")
    (debian / "control").chmod(0o644)

    deb_path = out_dir / f"{project.slug}_{project.version}_{project.deb.get('arch', arch)}.deb"
    dpkg = utils.which("dpkg-deb")
    use_native = engine == "native" or (engine == "auto" and bool(dpkg))

    if engine == "native" and not dpkg:
        utils.die(
            "要官方工具打 deb，但这台机器没有 dpkg-deb：\n"
            "      Debian/Ubuntu: sudo apt install -y dpkg-dev\n"
            "      Fedora:        sudo dnf install -y dpkg\n"
            "      不想装就 `--deb-engine auto`，Kiln 自己拼 ar 归档，一样能装。"
        )

    if use_native:
        utils.step("dpkg-deb（官方打包工具）")
        out_dir.mkdir(parents=True, exist_ok=True)
        proc = utils.run(["dpkg-deb", "--build", "--root-owner-group", str(stage), str(deb_path)])
        if proc.returncode != 0:
            utils.die("dpkg-deb 打包失败：\n" + (proc.stdout or "")[-800:])
        sha = hashlib.sha256(deb_path.read_bytes()).hexdigest()
        return {
            "target": "deb",
            "engine": "native",
            "path": deb_path,
            "size": deb_path.stat().st_size,
            "sha256": sha,
            "package": project.deb_name,
            "arch": project.deb.get("arch", arch),
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }

    utils.step("打包 ar 归档（纯 Python 实现）")
    control_tar = _tar_gz(debian)
    # data.tar.gz 里不能带 DEBIAN 目录
    data_tar = _tar_gz(stage, skip=debian)

    out_dir.mkdir(parents=True, exist_ok=True)
    with deb_path.open("wb") as fh:
        fh.write(b"!<arch>\n")
        fh.write(_ar_member("debian-binary", b"2.0\n"))
        fh.write(_ar_member("control.tar.gz", control_tar))
        fh.write(_ar_member("data.tar.gz", data_tar))

    sha = hashlib.sha256(deb_path.read_bytes()).hexdigest()
    size = deb_path.stat().st_size

    # 有 dpkg-deb 就顺手验一遍，没有也不影响
    if utils.which("dpkg-deb"):
        proc = utils.run(["dpkg-deb", "-I", str(deb_path)])
        if proc.returncode != 0:
            utils.die("生成的 .deb 校验失败：\n" + (proc.stdout or ""))
        utils.debug("dpkg-deb 校验通过")

    return {
        "target": "deb",
        "path": deb_path,
        "size": size,
        "sha256": sha,
        "package": project.deb_name,
        "arch": project.deb.get("arch", arch),
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
