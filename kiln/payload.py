"""准备要打进包里的程序文件。

支持三种来源：
  1. 普通项目目录（html / python / php）
  2. 静态站点目录（kind=web，source 指向目录）
  3. 压缩包（kind=web，source 指向 .zip / .7z）——前端同学最常见的交付形态
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from . import utils
from .project import Project

ARCHIVE_SUFFIXES = (".zip", ".7z")


def _flatten(dest: Path) -> None:
    """压缩包如果只有一个顶层目录，把内容提上来，避免 index.html 埋在两层里。"""
    entries = list(dest.iterdir())
    if len(entries) != 1 or not entries[0].is_dir():
        return
    inner = entries[0]
    if any(p.name == "__MACOSX" for p in dest.iterdir()):
        return
    for item in list(inner.iterdir()):
        shutil.move(str(item), str(dest / item.name))
    inner.rmdir()


def _extract_zip(archive: Path, dest: Path) -> int:
    count = 0
    with zipfile.ZipFile(archive) as zf:
        for member in zf.infolist():
            name = member.filename
            if name.startswith("__MACOSX") or name.endswith("/"):
                continue
            target = (dest / name).resolve()
            if not str(target).startswith(str(dest.resolve())):  # 防目录穿越
                utils.warn(f"跳过可疑路径：{name}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
            count += 1
    return count


def _extract_7z(archive: Path, dest: Path) -> int:
    seven = utils.which("7z") or utils.which("7za") or utils.which("7zr")
    if not seven:
        utils.die(
            "解压 .7z 需要 p7zip。装一下：\n"
            "      Debian/Ubuntu: sudo apt install p7zip-full\n"
            "      macOS:         brew install p7zip\n"
            "      装完重新跑一次 kiln build 就行。"
        )
    proc = utils.run([seven, "x", "-y", f"-o{dest}", str(archive)])
    if proc.returncode != 0:
        utils.die(f"7z 解压失败：{archive}")
    return sum(1 for f in dest.rglob("*") if f.is_file())


def prepare(project: Project, dest: Path) -> int:
    """把程序文件铺到 dest，返回文件数量。"""
    dest.mkdir(parents=True, exist_ok=True)

    if project.kind == "web" and project.compiled:
        src = project.source_path
        assert src is not None
        if src.is_dir():
            count = utils.copy_tree(src, dest)
        elif src.suffix.lower() == ".zip":
            count = _extract_zip(src, dest)
            _flatten(dest)
        elif src.suffix.lower() == ".7z":
            count = _extract_7z(src, dest)
            _flatten(dest)
        else:
            utils.die(f"不认识的资源包格式：{src.suffix}（支持 .zip / .7z / 目录）")
    else:
        count = utils.copy_tree(project.root, dest)

    entry = dest / project.entry
    if project.kind in ("html", "web") and not entry.exists():
        utils.warn(
            f"包里没找到入口 {project.entry}，应用启动后可能是白屏。"
            "检查一下 entry 配置或压缩包的目录结构。"
        )
    return count
